"""Repository transaksi penjualan (POS) atomik dengan dukungan grosir, curah, dan bon."""

from collections import defaultdict
from contextlib import closing
from datetime import datetime
import math
from pathlib import Path
import sqlite3
from typing import Any, Optional, Sequence, Union

from src import database
from src.services.pricing_service import calculate_item_price

DbPath = Optional[Union[str, Path]]

_ALLOWED_PAYMENT_METHODS = frozenset({"tunai", "qris", "bon"})


def _validate_non_negative_amount(value: Any, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field_name} harus berupa angka yang valid.")
    num = float(value)
    if not math.isfinite(num) or num < 0:
        raise ValueError(f"{field_name} tidak boleh negatif.")
    return round(num, 2)


def _generate_nomor_struk(conn: sqlite3.Connection, now: datetime) -> str:
    date_str = now.strftime("%Y%m%d")
    prefix = f"TRX-{date_str}-"
    row = conn.execute(
        """
        SELECT nomor_struk FROM transactions
        WHERE nomor_struk LIKE ?
        ORDER BY nomor_struk DESC
        LIMIT 1;
        """,
        (f"{prefix}%",),
    ).fetchone()

    next_seq = 1
    if row is not None:
        last_nomor: str = row["nomor_struk"]
        try:
            next_seq = int(last_nomor.rsplit("-", 1)[-1]) + 1
        except ValueError:
            next_seq = 1

    return f"{prefix}{next_seq:04d}"


def create_transaction(
    user_id: int,
    items: Sequence[dict],
    metode_bayar: str,
    bayar: float = 0.0,
    diskon: float = 0.0,
    customer_id: Optional[int] = None,
    split_payments: Optional[Sequence[dict]] = None,
    poin_redeemed: int = 0,
    poin_rupiah_per_poin: float = 10000.0,
    poin_nilai_per_poin: float = 100.0,
    poin_enabled: bool = True,
    db_path: DbPath = None,
) -> dict:
    """Membuat transaksi penjualan lengkap dalam satu transaksi database atomik.

    Mendukung multi-satuan (v1.5.3), poin member earn/redeem (v1.5.7), dan
    Split Payment / bayar gabungan (v1.5.8) via ``split_payments``.
    """
    if not items:
        raise ValueError("Daftar item transaksi tidak boleh kosong.")
    if not split_payments and metode_bayar not in _ALLOWED_PAYMENT_METHODS:
        raise ValueError(
            f"metode_bayar tidak valid: {metode_bayar}. Pilih tunai, qris, atau bon."
        )

    bayar_val = _validate_non_negative_amount(bayar, "bayar")
    diskon_val = _validate_non_negative_amount(diskon, "diskon")
    redeem_poin = max(0, int(poin_redeemed or 0))

    normalized_items: list[tuple[int, float, Optional[int]]] = []
    for item in items:
        if not isinstance(item, dict) or "product_id" not in item or "qty" not in item:
            raise ValueError("Setiap item wajib berupa dict dengan 'product_id' dan 'qty'.")
        raw_uid = item.get("unit_id")
        uid_val = int(raw_uid) if raw_uid is not None else None
        normalized_items.append((int(item["product_id"]), item["qty"], uid_val))

    with closing(database.get_connection(db_path)) as conn:
        with conn:
            user = conn.execute(
                "SELECT id FROM users WHERE id = ?;",
                (user_id,),
            ).fetchone()
            if user is None:
                raise ValueError(f"User dengan id={user_id} tidak ditemukan.")

            priced_items: list[dict] = []
            requested_qty_by_product: dict[int, float] = defaultdict(float)
            product_meta: dict[int, sqlite3.Row] = {}

            for product_id, qty, unit_id in normalized_items:
                product = conn.execute(
                    "SELECT id, nama, satuan, stok, is_active FROM products WHERE id = ?;",
                    (product_id,),
                ).fetchone()
                if product is None:
                    raise ValueError(f"Produk dengan id={product_id} tidak ditemukan.")
                if int(product["is_active"]) == 0:
                    raise ValueError(f"Produk '{product['nama']}' sedang nonaktif.")

                priced = calculate_item_price(conn, product_id, qty, unit_id=unit_id)
                priced_items.append(priced)
                requested_qty_by_product[int(product_id)] += float(priced["base_qty"])
                product_meta[int(product_id)] = product

            for pid, total_qty in requested_qty_by_product.items():
                available = round(float(product_meta[pid]["stok"]), 4)
                needed = round(total_qty, 4)
                if available < needed:
                    raise ValueError(
                        f"Stok '{product_meta[pid]['nama']}' tidak mencukupi "
                        f"(tersedia {available} {product_meta[pid]['satuan']}, "
                        f"diminta {needed} {product_meta[pid]['satuan']})."
                    )

            subtotal = round(sum(item["subtotal"] for item in priced_items), 2)

            customer: Optional[sqlite3.Row] = None
            if customer_id is not None:
                customer = conn.execute(
                    "SELECT id, nama, limit_utang, total_utang, COALESCE(poin, 0) AS poin FROM customers WHERE id = ?;",
                    (customer_id,),
                ).fetchone()
                if customer is None:
                    raise ValueError(f"Pelanggan dengan id={customer_id} tidak ditemukan.")

            # Penukaran poin member (jika digunakan)
            poin_discount = 0.0
            if redeem_poin > 0:
                if customer is None:
                    raise ValueError("Penukaran poin member wajib memilih pelanggan terdaftar.")
                avail_poin = int(customer["poin"])
                if redeem_poin > avail_poin:
                    raise ValueError(
                        f"Poin pelanggan '{customer['nama']}' tidak cukup (tersedia {avail_poin}, diminta {redeem_poin})."
                    )
                poin_discount = round(
                    min(max(0.0, subtotal - diskon_val), redeem_poin * float(poin_nilai_per_poin)),
                    2,
                )

            effective_diskon = round(diskon_val + poin_discount, 2)
            if effective_diskon > subtotal:
                raise ValueError("Diskon tidak boleh melebihi subtotal.")
            total_harga = round(subtotal - effective_diskon, 2)

            # Hitung pembayaran (tunggal vs Split Payment)
            normalized_splits: list[tuple[str, float]] = []
            is_split = 0
            if split_payments:
                tunai_paid = 0.0
                qris_paid = 0.0
                bon_part = 0.0
                for sp in split_payments:
                    m = str(sp.get("metode") or "").lower().strip()
                    amt = _validate_non_negative_amount(sp.get("jumlah", 0.0), f"split.{m}")
                    if m not in _ALLOWED_PAYMENT_METHODS:
                        raise ValueError(f"Metode split tidak valid: {m}")
                    if amt <= 0:
                        continue
                    if m == "tunai":
                        tunai_paid = round(tunai_paid + amt, 2)
                    elif m == "qris":
                        qris_paid = round(qris_paid + amt, 2)
                    else:
                        bon_part = round(bon_part + amt, 2)

                non_bon_paid = round(tunai_paid + qris_paid, 2)
                if non_bon_paid + bon_part < total_harga - 0.01:
                    raise ValueError(
                        f"Total pembayaran gabungan ({non_bon_paid + bon_part:,.0f}) kurang dari tagihan ({total_harga:,.0f})."
                    )

                if non_bon_paid >= total_harga:
                    bayar_val = non_bon_paid
                    kembalian = round(non_bon_paid - total_harga, 2)
                    sisa_utang = 0.0
                    status_bayar = "lunas"
                    # Porsi bersih yang masuk ke kas/QRIS (kembalian diambil dari porsi tunai)
                    tunai_net = round(max(0.0, tunai_paid - kembalian), 2)
                    if tunai_net > 0:
                        normalized_splits.append(("tunai", tunai_net))
                    if qris_paid > 0:
                        normalized_splits.append(("qris", qris_paid))
                else:
                    bayar_val = non_bon_paid
                    kembalian = 0.0
                    sisa_utang = round(total_harga - non_bon_paid, 2)
                    status_bayar = "sebagian" if non_bon_paid > 0 else "bon"
                    if tunai_paid > 0:
                        normalized_splits.append(("tunai", tunai_paid))
                    if qris_paid > 0:
                        normalized_splits.append(("qris", qris_paid))
                    if sisa_utang > 0:
                        normalized_splits.append(("bon", sisa_utang))

                is_split = 1 if len(normalized_splits) > 1 else 0
                if sisa_utang > 0:
                    metode_final = "bon"
                elif qris_paid >= tunai_paid and qris_paid > 0:
                    metode_final = "qris"
                else:
                    metode_final = "tunai"
            else:
                metode_final = metode_bayar
                if bayar_val >= total_harga:
                    kembalian = round(bayar_val - total_harga, 2)
                    sisa_utang = 0.0
                    status_bayar = "lunas"
                else:
                    kembalian = 0.0
                    sisa_utang = round(total_harga - bayar_val, 2)
                    status_bayar = "sebagian" if bayar_val > 0 else "bon"

                paid_net = round(max(0.0, bayar_val - kembalian), 2)
                if metode_final == "qris":
                    if paid_net > 0:
                        normalized_splits.append(("qris", paid_net))
                elif metode_final == "tunai":
                    if paid_net > 0:
                        normalized_splits.append(("tunai", paid_net))
                else:
                    if paid_net > 0:
                        normalized_splits.append(("tunai", paid_net))
                if sisa_utang > 0:
                    normalized_splits.append(("bon", sisa_utang))

            if metode_final == "bon" or sisa_utang > 0:
                if customer is None:
                    raise ValueError(
                        "Transaksi bon atau kurang bayar wajib menyertakan customer_id."
                    )
                projected_debt = round(float(customer["total_utang"]) + sisa_utang, 2)
                limit_utang = round(float(customer["limit_utang"]), 2)
                if projected_debt > limit_utang:
                    raise ValueError(
                        f"Total utang pelanggan '{customer['nama']}' ({projected_debt}) "
                        f"melebihi limit utang ({limit_utang})."
                    )

            poin_earned = 0
            if (
                poin_enabled
                and customer is not None
                and float(poin_rupiah_per_poin) > 0
                and total_harga > 0
            ):
                poin_earned = int(math.floor(total_harga / float(poin_rupiah_per_poin)))

            now = datetime.now()
            now_str = now.strftime("%Y-%m-%d %H:%M:%S")
            nomor_struk = _generate_nomor_struk(conn, now)

            cursor = conn.execute(
                """
                INSERT INTO transactions (
                    nomor_struk, user_id, customer_id, subtotal, diskon,
                    total_harga, bayar, kembalian, sisa_utang,
                    metode_bayar, status_bayar,
                    poin_earned, poin_redeemed, poin_discount, is_split,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    nomor_struk,
                    user_id,
                    customer_id,
                    subtotal,
                    effective_diskon,
                    total_harga,
                    bayar_val,
                    kembalian,
                    sisa_utang,
                    metode_final,
                    status_bayar,
                    poin_earned,
                    redeem_poin,
                    poin_discount,
                    is_split,
                    now_str,
                ),
            )
            transaction_id = int(cursor.lastrowid)

            for pay_method, pay_amount in normalized_splits:
                conn.execute(
                    """
                    INSERT INTO transaction_payments (transaction_id, metode, jumlah, created_at)
                    VALUES (?, ?, ?, ?);
                    """,
                    (transaction_id, pay_method, round(float(pay_amount), 2), now_str),
                )

            for priced in priced_items:
                pid = priced["product_id"]
                base_qty = float(priced["base_qty"])
                unit_conv = float(priced["unit_conversion"])
                unit_name = priced["unit_name"]
                unit_qty = float(priced["unit_qty"])
                eff_jual = float(priced["effective_base_price"])

                conn.execute(
                    """
                    INSERT INTO transaction_items (
                        transaction_id, product_id, qty,
                        harga_beli_saat_itu, harga_jual_saat_itu, subtotal,
                        unit_name, unit_qty, unit_conversion
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        transaction_id,
                        pid,
                        base_qty,
                        priced["harga_beli"],
                        eff_jual,
                        priced["subtotal"],
                        unit_name,
                        unit_qty,
                        unit_conv,
                    ),
                )
                conn.execute(
                    """
                    UPDATE products
                    SET stok = ROUND(stok - ?, 4), updated_at = ?
                    WHERE id = ?;
                    """,
                    (base_qty, now_str, pid),
                )
                ket_move = (
                    f"Penjualan {nomor_struk} ({unit_qty:g} {unit_name} = {base_qty:g} {product_meta[pid]['satuan']})"
                    if unit_conv != 1.0
                    else f"Penjualan {nomor_struk}"
                )
                conn.execute(
                    """
                    INSERT INTO stock_movements (product_id, tipe, qty, keterangan, user_id, created_at)
                    VALUES (?, 'keluar', ?, ?, ?, ?);
                    """,
                    (pid, base_qty, ket_move, user_id, now_str),
                )

            if customer_id is not None:
                poin_delta = poin_earned - redeem_poin
                if sisa_utang > 0 or poin_delta != 0:
                    conn.execute(
                        """
                        UPDATE customers
                        SET
                            total_utang = ROUND(total_utang + ?, 2),
                            poin = MAX(0, COALESCE(poin, 0) + ?)
                        WHERE id = ?;
                        """,
                        (sisa_utang, poin_delta, customer_id),
                    )

            trx_row = conn.execute(
                "SELECT * FROM transactions WHERE id = ?;",
                (transaction_id,),
            ).fetchone()
            item_rows = conn.execute(
                """
                SELECT ti.*, p.nama, p.barcode, p.satuan, p.is_curah
                FROM transaction_items ti
                JOIN products p ON p.id = ti.product_id
                WHERE ti.transaction_id = ?
                ORDER BY ti.id ASC;
                """,
                (transaction_id,),
            ).fetchall()
            pay_rows = conn.execute(
                "SELECT * FROM transaction_payments WHERE transaction_id = ? ORDER BY id ASC;",
                (transaction_id,),
            ).fetchall()

            result = dict(trx_row)
            result["items"] = [dict(row) for row in item_rows]
            result["payments"] = [dict(row) for row in pay_rows]
            return result


def get_transaction(transaction_id: int, db_path: DbPath = None) -> Optional[dict]:
    """Mengambil satu transaksi beserta daftar item dan rincian pembayaran berdasarkan ID."""
    with closing(database.get_connection(db_path)) as conn:
        trx_row = conn.execute(
            """
            SELECT t.*, u.nama AS kasir_nama, c.nama AS customer_nama
            FROM transactions t
            JOIN users u ON u.id = t.user_id
            LEFT JOIN customers c ON c.id = t.customer_id
            WHERE t.id = ?;
            """,
            (transaction_id,),
        ).fetchone()
        if trx_row is None:
            return None

        item_rows = conn.execute(
            """
            SELECT ti.*, p.nama, p.barcode, p.satuan, p.is_curah
            FROM transaction_items ti
            JOIN products p ON p.id = ti.product_id
            WHERE ti.transaction_id = ?
            ORDER BY ti.id ASC;
            """,
            (transaction_id,),
        ).fetchall()
        pay_rows = conn.execute(
            "SELECT * FROM transaction_payments WHERE transaction_id = ? ORDER BY id ASC;",
            (transaction_id,),
        ).fetchall()

        result = dict(trx_row)
        result["items"] = [dict(row) for row in item_rows]
        result["payments"] = [dict(row) for row in pay_rows]
        return result


def get_transaction_by_nomor(nomor_struk: str, db_path: DbPath = None) -> Optional[dict]:
    """Mencari transaksi berdasarkan nomor struk (pencarian tepat/case-insensitive)."""
    cleaned = nomor_struk.strip() if isinstance(nomor_struk, str) else ""
    if not cleaned:
        return None
    with closing(database.get_connection(db_path)) as conn:
        row = conn.execute(
            "SELECT id FROM transactions WHERE LOWER(nomor_struk) = LOWER(?);",
            (cleaned,),
        ).fetchone()
        if row is None:
            return None
        trx_id = int(row["id"])
    return get_transaction(trx_id, db_path=db_path)


def _generate_nomor_retur(conn: sqlite3.Connection, prefix_code: str, now: datetime) -> str:
    date_str = now.strftime("%Y%m%d")
    prefix = f"{prefix_code}-{date_str}-"
    row = conn.execute(
        """
        SELECT nomor_retur FROM returns
        WHERE nomor_retur LIKE ?
        ORDER BY nomor_retur DESC
        LIMIT 1;
        """,
        (f"{prefix}%",),
    ).fetchone()
    next_seq = 1
    if row is not None:
        try:
            next_seq = int(str(row["nomor_retur"]).rsplit("-", 1)[-1]) + 1
        except ValueError:
            next_seq = 1
    return f"{prefix}{next_seq:04d}"


def get_transaction_returnable_items(
    transaction_id: int,
    db_path: DbPath = None,
) -> Optional[dict]:
    """Mengambil detail transaksi beserta sisa qty tiap item yang masih dapat diretur."""
    with closing(database.get_connection(db_path)) as conn:
        trx_row = conn.execute(
            """
            SELECT t.*, u.nama AS kasir_nama, c.nama AS customer_nama
            FROM transactions t
            JOIN users u ON u.id = t.user_id
            LEFT JOIN customers c ON c.id = t.customer_id
            WHERE t.id = ?;
            """,
            (int(transaction_id),),
        ).fetchone()
        if trx_row is None:
            return None

        item_rows = conn.execute(
            """
            SELECT
                ti.*,
                p.nama,
                p.barcode,
                p.satuan,
                p.is_curah,
                COALESCE(
                    (
                        SELECT SUM(ri.qty)
                        FROM return_items ri
                        JOIN returns r ON r.id = ri.return_id
                        WHERE ri.transaction_item_id = ti.id
                    ),
                    0.0
                ) AS qty_returned
            FROM transaction_items ti
            JOIN products p ON p.id = ti.product_id
            WHERE ti.transaction_id = ?
            ORDER BY ti.id ASC;
            """,
            (int(transaction_id),),
        ).fetchall()

        prev_refund_row = conn.execute(
            """
            SELECT COALESCE(SUM(total_refund), 0.0) AS prev_refund
            FROM returns
            WHERE transaction_id = ? AND tipe = 'retur';
            """,
            (int(transaction_id),),
        ).fetchone()
        prev_refund = round(float(prev_refund_row["prev_refund"]), 2)

    items: list[dict] = []
    for row in item_rows:
        d = dict(row)
        qty_beli = round(float(d["qty"]), 4)
        qty_ret = round(float(d["qty_returned"]), 4)
        d["qty_returned"] = qty_ret
        d["qty_remaining"] = max(0.0, round(qty_beli - qty_ret, 4))
        items.append(d)

    result = dict(trx_row)
    result["items"] = items
    result["total_returned_amount"] = prev_refund
    result["max_refundable_amount"] = max(
        0.0, round(float(result["total_harga"]) - prev_refund, 2)
    )
    return result


def void_transaction(
    transaction_id: int,
    alasan: str,
    user_id: int,
    authorized_by: Optional[int] = None,
    db_path: DbPath = None,
) -> dict:
    """Membatalkan seluruh nota (Void) secara atomik: stok kembali, utang/kas dikoreksi."""
    cleaned_reason = alasan.strip() if isinstance(alasan, str) else ""
    if not cleaned_reason:
        raise ValueError("Alasan pembatalan (void) wajib diisi.")

    auth_uid = int(authorized_by) if authorized_by is not None else int(user_id)
    now = datetime.now()
    now_str = now.strftime("%Y-%m-%d %H:%M:%S")

    with closing(database.get_connection(db_path)) as conn:
        with conn:
            trx = conn.execute(
                "SELECT * FROM transactions WHERE id = ?;",
                (int(transaction_id),),
            ).fetchone()
            if trx is None:
                raise ValueError(f"Transaksi dengan id={transaction_id} tidak ditemukan.")
            if int(trx["is_void"]) == 1:
                raise ValueError(f"Nota {trx['nomor_struk']} sudah pernah dibatalkan (VOID).")

            prior_ret = conn.execute(
                "SELECT COUNT(*) AS cnt FROM returns WHERE transaction_id = ?;",
                (int(transaction_id),),
            ).fetchone()["cnt"]
            if int(prior_ret) > 0:
                raise ValueError(
                    f"Nota {trx['nomor_struk']} sudah pernah memiliki retur sebagian. "
                    "Gunakan menu Retur Barang untuk mengembalikan sisa item."
                )

            item_rows = conn.execute(
                "SELECT * FROM transaction_items WHERE transaction_id = ? ORDER BY id ASC;",
                (int(transaction_id),),
            ).fetchall()

            nomor_struk = str(trx["nomor_struk"])
            total_harga = round(float(trx["total_harga"]), 2)
            old_sisa_utang = round(float(trx["sisa_utang"]), 2)
            customer_id = trx["customer_id"]

            potong_utang = old_sisa_utang if (customer_id is not None and old_sisa_utang > 0) else 0.0
            refund_tunai = round(max(0.0, total_harga - potong_utang), 2)

            conn.execute(
                """
                UPDATE transactions
                SET is_void = 1, void_reason = ?, voided_at = ?, voided_by = ?, sisa_utang = 0.0
                WHERE id = ?;
                """,
                (cleaned_reason, now_str, auth_uid, int(transaction_id)),
            )

            if potong_utang > 0 and customer_id is not None:
                conn.execute(
                    """
                    UPDATE customers
                    SET total_utang = MAX(0.0, ROUND(total_utang - ?, 2))
                    WHERE id = ?;
                    """,
                    (potong_utang, int(customer_id)),
                )

            nomor_retur = _generate_nomor_retur(conn, "VOID", now)
            ret_cursor = conn.execute(
                """
                INSERT INTO returns (
                    nomor_retur, transaction_id, tipe, alasan,
                    total_refund, potong_utang, refund_tunai,
                    user_id, authorized_by, created_at
                )
                VALUES (?, ?, 'void', ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    nomor_retur,
                    int(transaction_id),
                    cleaned_reason,
                    total_harga,
                    potong_utang,
                    refund_tunai,
                    int(user_id),
                    auth_uid,
                    now_str,
                ),
            )
            return_id = int(ret_cursor.lastrowid)

            for item in item_rows:
                pid = int(item["product_id"])
                qty = round(float(item["qty"]), 4)
                conn.execute(
                    """
                    INSERT INTO return_items (
                        return_id, transaction_item_id, product_id, qty,
                        harga_beli_saat_itu, harga_jual_saat_itu, subtotal
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        return_id,
                        int(item["id"]),
                        pid,
                        qty,
                        float(item["harga_beli_saat_itu"]),
                        float(item["harga_jual_saat_itu"]),
                        round(float(item["subtotal"]), 2),
                    ),
                )
                conn.execute(
                    """
                    UPDATE products
                    SET stok = ROUND(stok + ?, 4), updated_at = ?
                    WHERE id = ?;
                    """,
                    (qty, now_str, pid),
                )
                conn.execute(
                    """
                    INSERT INTO stock_movements (product_id, tipe, qty, keterangan, user_id, created_at)
                    VALUES (?, 'masuk', ?, ?, ?, ?);
                    """,
                    (
                        pid,
                        qty,
                        f"Void nota {nomor_struk}: {cleaned_reason}",
                        int(user_id),
                        now_str,
                    ),
                )

    return {
        "return_id": return_id,
        "nomor_retur": nomor_retur,
        "transaction_id": int(transaction_id),
        "nomor_struk": nomor_struk,
        "tipe": "void",
        "alasan": cleaned_reason,
        "total_refund": total_harga,
        "potong_utang": potong_utang,
        "refund_tunai": refund_tunai,
        "items_restored": len(item_rows),
    }


def create_return(
    transaction_id: int,
    items_to_return: Sequence[dict],
    alasan: str,
    user_id: int,
    authorized_by: Optional[int] = None,
    db_path: DbPath = None,
) -> dict:
    """Memproses retur barang sebagian/penuh secara atomik: stok kembali & refund/utang disesuaikan."""
    cleaned_reason = alasan.strip() if isinstance(alasan, str) else ""
    if not cleaned_reason:
        raise ValueError("Alasan retur wajib diisi.")
    if not items_to_return:
        raise ValueError("Pilih minimal satu barang dengan qty > 0 untuk diretur.")

    auth_uid = int(authorized_by) if authorized_by is not None else int(user_id)
    now = datetime.now()
    now_str = now.strftime("%Y-%m-%d %H:%M:%S")

    with closing(database.get_connection(db_path)) as conn:
        with conn:
            trx = conn.execute(
                "SELECT * FROM transactions WHERE id = ?;",
                (int(transaction_id),),
            ).fetchone()
            if trx is None:
                raise ValueError(f"Transaksi dengan id={transaction_id} tidak ditemukan.")
            if int(trx["is_void"]) == 1:
                raise ValueError(f"Nota {trx['nomor_struk']} sudah dibatalkan (VOID).")

            trx_items_rows = conn.execute(
                """
                SELECT
                    ti.*,
                    p.nama,
                    p.is_curah,
                    COALESCE(
                        (SELECT SUM(ri.qty) FROM return_items ri WHERE ri.transaction_item_id = ti.id),
                        0.0
                    ) AS qty_returned
                FROM transaction_items ti
                JOIN products p ON p.id = ti.product_id
                WHERE ti.transaction_id = ?;
                """,
                (int(transaction_id),),
            ).fetchall()
            trx_item_map = {int(r["id"]): dict(r) for r in trx_items_rows}

            prev_refund = round(
                float(
                    conn.execute(
                        "SELECT COALESCE(SUM(total_refund), 0.0) AS s FROM returns WHERE transaction_id = ? AND tipe = 'retur';",
                        (int(transaction_id),),
                    ).fetchone()["s"]
                ),
                2,
            )
            max_refundable = max(0.0, round(float(trx["total_harga"]) - prev_refund, 2))

            validated_entries: list[dict] = []
            seen_ti_ids: set[int] = set()
            raw_refund_sum = 0.0

            for entry in items_to_return:
                ti_id = int(entry["transaction_item_id"])
                if ti_id in seen_ti_ids:
                    raise ValueError("Item retur duplikat tidak diperbolehkan.")
                seen_ti_ids.add(ti_id)

                if ti_id not in trx_item_map:
                    raise ValueError(f"Item transaksi id={ti_id} tidak ditemukan pada nota ini.")
                ti = trx_item_map[ti_id]

                qty_val = round(float(entry["qty"]), 4)
                if not math.isfinite(qty_val) or qty_val <= 0:
                    raise ValueError(f"Qty retur untuk '{ti['nama']}' harus lebih besar dari 0.")
                if int(ti["is_curah"]) == 0 and not float(qty_val).is_integer():
                    raise ValueError(
                        f"Barang satuan '{ti['nama']}' hanya menerima qty retur bilangan bulat."
                    )

                qty_remaining = max(
                    0.0, round(float(ti["qty"]) - float(ti["qty_returned"]), 4)
                )
                if qty_val > qty_remaining + 1e-6:
                    raise ValueError(
                        f"Qty retur '{ti['nama']}' ({qty_val}) melebihi sisa yang bisa diretur ({qty_remaining})."
                    )

                sub_ret = round(qty_val * float(ti["harga_jual_saat_itu"]), 2)
                raw_refund_sum = round(raw_refund_sum + sub_ret, 2)
                validated_entries.append(
                    {
                        "transaction_item_id": ti_id,
                        "product_id": int(ti["product_id"]),
                        "nama": str(ti["nama"]),
                        "qty": qty_val,
                        "harga_beli_saat_itu": float(ti["harga_beli_saat_itu"]),
                        "harga_jual_saat_itu": float(ti["harga_jual_saat_itu"]),
                        "subtotal": sub_ret,
                    }
                )

            if not validated_entries:
                raise ValueError("Tidak ada item valid yang dipilih untuk diretur.")

            # Pastikan total akumulasi refund tidak pernah melampaui total bayar nota setelah diskon
            total_refund = round(min(raw_refund_sum, max_refundable), 2)
            old_sisa_utang = round(float(trx["sisa_utang"]), 2)
            customer_id = trx["customer_id"]

            if customer_id is not None and old_sisa_utang > 0:
                potong_utang = round(min(old_sisa_utang, total_refund), 2)
            else:
                potong_utang = 0.0
            refund_tunai = round(max(0.0, total_refund - potong_utang), 2)

            nomor_struk = str(trx["nomor_struk"])
            nomor_retur = _generate_nomor_retur(conn, "RET", now)

            ret_cursor = conn.execute(
                """
                INSERT INTO returns (
                    nomor_retur, transaction_id, tipe, alasan,
                    total_refund, potong_utang, refund_tunai,
                    user_id, authorized_by, created_at
                )
                VALUES (?, ?, 'retur', ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    nomor_retur,
                    int(transaction_id),
                    cleaned_reason,
                    total_refund,
                    potong_utang,
                    refund_tunai,
                    int(user_id),
                    auth_uid,
                    now_str,
                ),
            )
            return_id = int(ret_cursor.lastrowid)

            for item in validated_entries:
                conn.execute(
                    """
                    INSERT INTO return_items (
                        return_id, transaction_item_id, product_id, qty,
                        harga_beli_saat_itu, harga_jual_saat_itu, subtotal
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        return_id,
                        item["transaction_item_id"],
                        item["product_id"],
                        item["qty"],
                        item["harga_beli_saat_itu"],
                        item["harga_jual_saat_itu"],
                        item["subtotal"],
                    ),
                )
                conn.execute(
                    """
                    UPDATE products
                    SET stok = ROUND(stok + ?, 4), updated_at = ?
                    WHERE id = ?;
                    """,
                    (item["qty"], now_str, item["product_id"]),
                )
                conn.execute(
                    """
                    INSERT INTO stock_movements (product_id, tipe, qty, keterangan, user_id, created_at)
                    VALUES (?, 'masuk', ?, ?, ?, ?);
                    """,
                    (
                        item["product_id"],
                        item["qty"],
                        f"Retur {nomor_retur} ({nomor_struk}): {cleaned_reason}",
                        int(user_id),
                        now_str,
                    ),
                )

            if potong_utang > 0 and customer_id is not None:
                new_sisa = max(0.0, round(old_sisa_utang - potong_utang, 2))
                new_status = "lunas" if new_sisa == 0.0 else str(trx["status_bayar"])
                conn.execute(
                    """
                    UPDATE transactions
                    SET sisa_utang = ?, status_bayar = ?
                    WHERE id = ?;
                    """,
                    (new_sisa, new_status, int(transaction_id)),
                )
                conn.execute(
                    """
                    UPDATE customers
                    SET total_utang = MAX(0.0, ROUND(total_utang - ?, 2))
                    WHERE id = ?;
                    """,
                    (potong_utang, int(customer_id)),
                )

    return {
        "return_id": return_id,
        "nomor_retur": nomor_retur,
        "transaction_id": int(transaction_id),
        "nomor_struk": nomor_struk,
        "tipe": "retur",
        "alasan": cleaned_reason,
        "total_refund": total_refund,
        "potong_utang": potong_utang,
        "refund_tunai": refund_tunai,
        "items": validated_entries,
    }


def list_returns(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 200,
    db_path: DbPath = None,
) -> list[dict]:
    """Mengambil riwayat retur barang dan pembatalan nota (void)."""
    conditions: list[str] = []
    params: list[Any] = []
    if start_date:
        s_ts = f"{start_date} 00:00:00" if len(start_date.strip()) == 10 else start_date.strip()
        conditions.append("r.created_at >= ?")
        params.append(s_ts)
    if end_date:
        e_ts = f"{end_date} 23:59:59" if len(end_date.strip()) == 10 else end_date.strip()
        conditions.append("r.created_at <= ?")
        params.append(e_ts)

    where_sql = (" WHERE " + " AND ".join(conditions)) if conditions else ""
    sql = f"""
        SELECT
            r.*,
            t.nomor_struk,
            t.metode_bayar,
            u.nama AS operator_nama,
            ua.nama AS approver_nama
        FROM returns r
        JOIN transactions t ON t.id = r.transaction_id
        JOIN users u ON u.id = r.user_id
        LEFT JOIN users ua ON ua.id = r.authorized_by
        {where_sql}
        ORDER BY r.created_at DESC, r.id DESC
        LIMIT ?;
    """
    params.append(max(1, int(limit)))

    with closing(database.get_connection(db_path)) as conn:
        rows = conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

