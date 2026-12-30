"""Repository Master Supplier, Faktur Pembelian (Kulakan), HPP Cerdas, & Utang Dagang (v1.5.5)."""

from contextlib import closing
from datetime import date, datetime
import math
from pathlib import Path
from typing import Any, Optional, Sequence, Union

from src import database

DbPath = Optional[Union[str, Path]]


def _now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _today_str() -> str:
    return date.today().isoformat()


def _validate_num(value: Any, name: str, allow_zero: bool = True) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} harus berupa angka yang valid.")
    v = float(value)
    if not math.isfinite(v):
        raise ValueError(f"{name} harus berupa angka yang valid.")
    if allow_zero and v < 0:
        raise ValueError(f"{name} tidak boleh negatif.")
    if not allow_zero and v <= 0:
        raise ValueError(f"{name} harus lebih besar dari 0.")
    return v


# =============================================================================
# 1. Master Supplier
# =============================================================================

def list_suppliers(keyword: str = "", db_path: DbPath = None) -> list[dict]:
    """Mengambil daftar seluruh supplier beserta total utang dagang."""
    kw = keyword.strip() if isinstance(keyword, str) else ""
    with closing(database.get_connection(db_path)) as conn:
        if kw:
            pat = f"%{kw}%"
            rows = conn.execute(
                """
                SELECT * FROM suppliers
                WHERE nama LIKE ? OR sales_nama LIKE ? OR no_hp LIKE ?
                ORDER BY nama ASC;
                """,
                (pat, pat, pat),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM suppliers ORDER BY nama ASC;").fetchall()
        return [dict(r) for r in rows]


def get_supplier(supplier_id: int, db_path: DbPath = None) -> Optional[dict]:
    with closing(database.get_connection(db_path)) as conn:
        row = conn.execute("SELECT * FROM suppliers WHERE id = ?;", (int(supplier_id),)).fetchone()
        return dict(row) if row is not None else None


def create_supplier(
    nama: str,
    sales_nama: Optional[str] = None,
    no_hp: Optional[str] = None,
    alamat: Optional[str] = None,
    catatan: Optional[str] = None,
    db_path: DbPath = None,
) -> dict:
    if not isinstance(nama, str) or not nama.strip():
        raise ValueError("Nama supplier wajib diisi.")
    with closing(database.get_connection(db_path)) as conn:
        with conn:
            cur = conn.execute(
                """
                INSERT INTO suppliers (nama, sales_nama, no_hp, alamat, catatan, created_at)
                VALUES (?, ?, ?, ?, ?, ?);
                """,
                (
                    nama.strip(),
                    (sales_nama or "").strip() or None,
                    (no_hp or "").strip() or None,
                    (alamat or "").strip() or None,
                    (catatan or "").strip() or None,
                    _now_str(),
                ),
            )
            row = conn.execute("SELECT * FROM suppliers WHERE id = ?;", (cur.lastrowid,)).fetchone()
            return dict(row)


def update_supplier(
    supplier_id: int,
    nama: str,
    sales_nama: Optional[str] = None,
    no_hp: Optional[str] = None,
    alamat: Optional[str] = None,
    catatan: Optional[str] = None,
    db_path: DbPath = None,
) -> dict:
    if not isinstance(nama, str) or not nama.strip():
        raise ValueError("Nama supplier wajib diisi.")
    with closing(database.get_connection(db_path)) as conn:
        with conn:
            exists = conn.execute(
                "SELECT id FROM suppliers WHERE id = ?;", (int(supplier_id),)
            ).fetchone()
            if exists is None:
                raise ValueError(f"Supplier id={supplier_id} tidak ditemukan.")
            conn.execute(
                """
                UPDATE suppliers
                SET nama = ?, sales_nama = ?, no_hp = ?, alamat = ?, catatan = ?
                WHERE id = ?;
                """,
                (
                    nama.strip(),
                    (sales_nama or "").strip() or None,
                    (no_hp or "").strip() or None,
                    (alamat or "").strip() or None,
                    (catatan or "").strip() or None,
                    int(supplier_id),
                ),
            )
            row = conn.execute("SELECT * FROM suppliers WHERE id = ?;", (int(supplier_id),)).fetchone()
            return dict(row)


def delete_supplier(supplier_id: int, db_path: DbPath = None) -> bool:
    """Menghapus supplier jika belum memiliki riwayat faktur pembelian."""
    with closing(database.get_connection(db_path)) as conn:
        with conn:
            used = conn.execute(
                "SELECT COUNT(*) AS cnt FROM purchases WHERE supplier_id = ?;",
                (int(supplier_id),),
            ).fetchone()["cnt"]
            if int(used) > 0:
                raise ValueError(
                    "Supplier sudah memiliki riwayat faktur pembelian sehingga tidak dapat dihapus."
                )
            cur = conn.execute("DELETE FROM suppliers WHERE id = ?;", (int(supplier_id),))
            return cur.rowcount > 0


# =============================================================================
# 2. Faktur Pembelian (Kulakan Multi-Item + Multi-Satuan + HPP Cerdas)
# =============================================================================

def _generate_nomor_faktur(conn, now: datetime) -> str:
    prefix = f"PO-{now.strftime('%Y%m%d')}-"
    row = conn.execute(
        """
        SELECT nomor_faktur FROM purchases
        WHERE nomor_faktur LIKE ?
        ORDER BY nomor_faktur DESC LIMIT 1;
        """,
        (f"{prefix}%",),
    ).fetchone()
    seq = 1
    if row is not None:
        try:
            seq = int(str(row["nomor_faktur"]).rsplit("-", 1)[-1]) + 1
        except ValueError:
            seq = 1
    return f"{prefix}{seq:04d}"


def create_purchase(
    supplier_id: int,
    user_id: int,
    items: Sequence[dict],
    metode_bayar: str = "lunas",
    bayar: float = 0.0,
    diskon: float = 0.0,
    ongkir: float = 0.0,
    tanggal: Optional[str] = None,
    jatuh_tempo: Optional[str] = None,
    hpp_mode: str = "moving_average",
    nomor_faktur: Optional[str] = None,
    catatan: str = "",
    db_path: DbPath = None,
) -> dict:
    """Menyimpan faktur kulakan multi-item, menambah stok, update HPP (last/moving_average), & catat utang supplier.

    Setiap elemen ``items`` berisi:
      - ``product_id`` (int)
      - ``qty`` (float, dalam satuan yang dipilih)
      - ``harga_beli`` (float, harga beli per satuan yang dipilih)
      - ``unit_id`` (Optional[int], jika kulakan dalam dus/pack)
    """
    if not items:
        raise ValueError("Daftar barang pembelian tidak boleh kosong.")
    if metode_bayar not in ("lunas", "tempo"):
        raise ValueError("metode_bayar pembelian harus 'lunas' atau 'tempo'.")
    if hpp_mode not in ("moving_average", "last_cost", "keep"):
        raise ValueError("hpp_mode harus 'moving_average', 'last_cost', atau 'keep'.")

    diskon_val = round(_validate_num(diskon, "diskon", allow_zero=True), 2)
    ongkir_val = round(_validate_num(ongkir, "ongkir", allow_zero=True), 2)
    bayar_val = round(_validate_num(bayar, "bayar", allow_zero=True), 2)
    now = datetime.now()
    now_str = now.strftime("%Y-%m-%d %H:%M:%S")
    tgl_str = (tanggal or "").strip() or _today_str()
    tempo_str = (jatuh_tempo or "").strip() or None

    with closing(database.get_connection(db_path)) as conn:
        with conn:
            supplier = conn.execute(
                "SELECT * FROM suppliers WHERE id = ?;", (int(supplier_id),)
            ).fetchone()
            if supplier is None:
                raise ValueError(f"Supplier id={supplier_id} tidak ditemukan.")

            prepared: list[dict] = []
            subtotal = 0.0
            for raw in items:
                pid = int(raw["product_id"])
                unit_qty = _validate_num(raw["qty"], "qty", allow_zero=False)
                unit_price = _validate_num(raw["harga_beli"], "harga_beli", allow_zero=True)
                unit_id = raw.get("unit_id")

                prod = conn.execute(
                    "SELECT id, nama, satuan, is_curah, stok, harga_beli FROM products WHERE id = ?;",
                    (pid,),
                ).fetchone()
                if prod is None:
                    raise ValueError(f"Produk id={pid} tidak ditemukan.")

                unit_name = str(prod["satuan"])
                unit_conv = 1.0
                if unit_id is not None:
                    u_row = conn.execute(
                        "SELECT * FROM product_units WHERE id = ? AND product_id = ?;",
                        (int(unit_id), pid),
                    ).fetchone()
                    if u_row is None:
                        raise ValueError(f"Satuan id={unit_id} tidak valid untuk produk '{prod['nama']}'.")
                    unit_name = str(u_row["nama_satuan"])
                    unit_conv = float(u_row["konversi"])

                base_qty = round(unit_qty * unit_conv, 4)
                if int(prod["is_curah"]) == 0 and not float(base_qty).is_integer():
                    raise ValueError(f"Produk '{prod['nama']}' non-curah memerlukan qty bilangan bulat.")

                line_sub = round(unit_qty * unit_price, 2)
                base_hpp_incoming = round(unit_price / unit_conv, 2) if unit_conv > 0 else unit_price
                subtotal = round(subtotal + line_sub, 2)
                prepared.append(
                    {
                        "product_id": pid,
                        "nama": str(prod["nama"]),
                        "base_satuan": str(prod["satuan"]),
                        "unit_name": unit_name,
                        "unit_qty": unit_qty,
                        "unit_conversion": unit_conv,
                        "base_qty": base_qty,
                        "unit_price": unit_price,
                        "base_hpp_incoming": base_hpp_incoming,
                        "subtotal": line_sub,
                    }
                )

            if diskon_val > subtotal:
                raise ValueError("Diskon faktur tidak boleh melebihi subtotal pembelian.")

            total_harga = round(max(0.0, subtotal - diskon_val + ongkir_val), 2)
            if metode_bayar == "lunas":
                bayar_final = total_harga if bayar_val <= 0 else min(total_harga, bayar_val)
                if bayar_val > 0 and bayar_val < total_harga:
                    # Jika bayar < total tapi pilih lunas -> tolak agar tidak salah catat
                    raise ValueError(
                        "Pembayaran kurang dari total faktur. Gunakan metode 'Tempo' untuk pembayaran sebagian."
                    )
                bayar_final = total_harga
                sisa_utang = 0.0
                status_bayar = "lunas"
            else:
                bayar_final = min(total_harga, bayar_val)
                sisa_utang = round(max(0.0, total_harga - bayar_final), 2)
                if sisa_utang <= 0:
                    status_bayar = "lunas"
                elif bayar_final > 0:
                    status_bayar = "sebagian"
                else:
                    status_bayar = "tempo"

            no_faktur_final = (nomor_faktur or "").strip() or _generate_nomor_faktur(conn, now)
            cur = conn.execute(
                """
                INSERT INTO purchases (
                    nomor_faktur, supplier_id, user_id, tanggal, jatuh_tempo,
                    subtotal, diskon, ongkir, total_harga, bayar, sisa_utang,
                    metode_bayar, status_bayar, hpp_mode, catatan, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    no_faktur_final,
                    int(supplier_id),
                    int(user_id),
                    tgl_str,
                    tempo_str,
                    subtotal,
                    diskon_val,
                    ongkir_val,
                    total_harga,
                    bayar_final,
                    sisa_utang,
                    metode_bayar,
                    status_bayar,
                    hpp_mode,
                    (catatan or "").strip() or None,
                    now_str,
                ),
            )
            purchase_id = int(cur.lastrowid)

            # Terapkan item: simpan purchase_items, update stok + HPP, catat stock_movements
            for it in prepared:
                pid = it["product_id"]
                fresh = conn.execute(
                    "SELECT stok, harga_beli FROM products WHERE id = ?;", (pid,)
                ).fetchone()
                old_stok = max(0.0, float(fresh["stok"]))
                old_hpp = float(fresh["harga_beli"])
                in_qty = float(it["base_qty"])
                in_hpp = float(it["base_hpp_incoming"])
                new_stok = round(float(fresh["stok"]) + in_qty, 4)

                if hpp_mode == "moving_average":
                    denom = old_stok + in_qty
                    if denom > 0 and old_stok > 0 and old_hpp > 0:
                        new_hpp = round(((old_stok * old_hpp) + (in_qty * in_hpp)) / denom, 2)
                    else:
                        new_hpp = round(in_hpp, 2)
                elif hpp_mode == "last_cost":
                    new_hpp = round(in_hpp, 2)
                else:
                    new_hpp = old_hpp

                conn.execute(
                    """
                    INSERT INTO purchase_items (
                        purchase_id, product_id, qty, unit_name, unit_qty,
                        unit_conversion, harga_beli_satuan, subtotal
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        purchase_id,
                        pid,
                        in_qty,
                        it["unit_name"],
                        it["unit_qty"],
                        it["unit_conversion"],
                        in_hpp,
                        it["subtotal"],
                    ),
                )
                conn.execute(
                    "UPDATE products SET stok = ?, harga_beli = ?, updated_at = ? WHERE id = ?;",
                    (new_stok, new_hpp, now_str, pid),
                )
                unit_note = (
                    f" ({it['unit_qty']:g} {it['unit_name']} × {it['unit_conversion']:g} {it['base_satuan']})"
                    if it["unit_conversion"] != 1.0
                    else ""
                )
                conn.execute(
                    """
                    INSERT INTO stock_movements (product_id, tipe, qty, keterangan, user_id, created_at)
                    VALUES (?, 'masuk', ?, ?, ?, ?);
                    """,
                    (
                        pid,
                        in_qty,
                        f"Kulakan {no_faktur_final} — {supplier['nama']}{unit_note}",
                        int(user_id),
                        now_str,
                    ),
                )

            if sisa_utang > 0:
                conn.execute(
                    "UPDATE suppliers SET total_utang = ROUND(total_utang + ?, 2) WHERE id = ?;",
                    (sisa_utang, int(supplier_id)),
                )

    return get_purchase_detail(purchase_id, db_path=db_path) or {}


def list_purchases(
    supplier_id: Optional[int] = None,
    unpaid_only: bool = False,
    limit: int = 100,
    db_path: DbPath = None,
) -> list[dict]:
    conditions: list[str] = []
    params: list[Any] = []
    if supplier_id is not None:
        conditions.append("p.supplier_id = ?")
        params.append(int(supplier_id))
    if unpaid_only:
        conditions.append("p.sisa_utang > 0")
    where_sql = (" WHERE " + " AND ".join(conditions)) if conditions else ""
    params.append(int(limit))
    with closing(database.get_connection(db_path)) as conn:
        rows = conn.execute(
            f"""
            SELECT p.*, s.nama AS supplier_nama, u.nama AS operator_nama
            FROM purchases p
            JOIN suppliers s ON s.id = p.supplier_id
            JOIN users u ON u.id = p.user_id
            {where_sql}
            ORDER BY p.tanggal DESC, p.id DESC
            LIMIT ?;
            """,
            params,
        ).fetchall()
        return [dict(r) for r in rows]


def get_purchase_detail(purchase_id: int, db_path: DbPath = None) -> Optional[dict]:
    with closing(database.get_connection(db_path)) as conn:
        row = conn.execute(
            """
            SELECT p.*, s.nama AS supplier_nama, u.nama AS operator_nama
            FROM purchases p
            JOIN suppliers s ON s.id = p.supplier_id
            JOIN users u ON u.id = p.user_id
            WHERE p.id = ?;
            """,
            (int(purchase_id),),
        ).fetchone()
        if row is None:
            return None
        data = dict(row)
        item_rows = conn.execute(
            """
            SELECT pi.*, pr.nama, pr.barcode, pr.satuan
            FROM purchase_items pi
            JOIN products pr ON pr.id = pi.product_id
            WHERE pi.purchase_id = ?
            ORDER BY pi.id ASC;
            """,
            (int(purchase_id),),
        ).fetchall()
        data["items"] = [dict(ir) for ir in item_rows]
        return data


def record_supplier_payment(
    supplier_id: int,
    purchase_id: Optional[int],
    jumlah_bayar: float,
    user_id: int,
    catatan: str = "",
    db_path: DbPath = None,
) -> dict:
    """Mencatat pembayaran / pelunasan utang dagang ke supplier secara atomik."""
    amount = round(_validate_num(jumlah_bayar, "jumlah_bayar", allow_zero=False), 2)
    now_str = _now_str()

    with closing(database.get_connection(db_path)) as conn:
        with conn:
            supplier = conn.execute(
                "SELECT * FROM suppliers WHERE id = ?;", (int(supplier_id),)
            ).fetchone()
            if supplier is None:
                raise ValueError(f"Supplier id={supplier_id} tidak ditemukan.")
            cur_total_utang = round(float(supplier["total_utang"]), 2)
            if cur_total_utang <= 0:
                raise ValueError(f"Supplier '{supplier['nama']}' tidak memiliki utang dagang.")
            if amount > cur_total_utang + 0.01:
                raise ValueError(
                    f"Jumlah bayar ({amount:,.0f}) melebihi total utang supplier ({cur_total_utang:,.0f})."
                )

            if purchase_id is not None:
                po = conn.execute(
                    "SELECT * FROM purchases WHERE id = ? AND supplier_id = ?;",
                    (int(purchase_id), int(supplier_id)),
                ).fetchone()
                if po is None:
                    raise ValueError("Faktur pembelian tidak ditemukan untuk supplier ini.")
                po_sisa = round(float(po["sisa_utang"]), 2)
                if amount > po_sisa + 0.01:
                    raise ValueError(
                        f"Jumlah bayar ({amount:,.0f}) melebihi sisa utang faktur ({po_sisa:,.0f})."
                    )
                new_po_sisa = round(max(0.0, po_sisa - amount), 2)
                new_po_bayar = round(float(po["bayar"]) + amount, 2)
                new_status = "lunas" if new_po_sisa <= 0 else "sebagian"
                conn.execute(
                    """
                    UPDATE purchases
                    SET bayar = ?, sisa_utang = ?, status_bayar = ?
                    WHERE id = ?;
                    """,
                    (new_po_bayar, new_po_sisa, new_status, int(purchase_id)),
                )

            new_sup_utang = round(max(0.0, cur_total_utang - amount), 2)
            conn.execute(
                "UPDATE suppliers SET total_utang = ? WHERE id = ?;",
                (new_sup_utang, int(supplier_id)),
            )
            cur = conn.execute(
                """
                INSERT INTO supplier_payments (
                    supplier_id, purchase_id, jumlah_bayar, catatan, user_id, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?);
                """,
                (
                    int(supplier_id),
                    int(purchase_id) if purchase_id is not None else None,
                    amount,
                    (catatan or "").strip() or None,
                    int(user_id),
                    now_str,
                ),
            )
            return {
                "payment_id": int(cur.lastrowid),
                "supplier_id": int(supplier_id),
                "purchase_id": purchase_id,
                "jumlah_bayar": amount,
                "sisa_utang_supplier": new_sup_utang,
            }
