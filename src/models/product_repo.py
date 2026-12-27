"""Repository manajemen produk, kategori, harga grosir bertingkat, dan mutasi stok."""

from contextlib import closing
from datetime import datetime
import math
from pathlib import Path
from typing import Any, Optional, Sequence, Union

from src import database

DbPath = Optional[Union[str, Path]]

_ALLOWED_UPDATE_FIELDS = frozenset(
    {
        "barcode",
        "nama",
        "category_id",
        "satuan",
        "is_curah",
        "harga_beli",
        "harga_jual",
        "stok",
        "stok_minimum",
        "is_active",
    }
)
_ALLOWED_MOVEMENT_TYPES = frozenset({"masuk", "keluar", "opname", "rusak"})


def _now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _validate_number(value: Any, field_name: str, allow_zero: bool = True) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field_name} harus berupa angka yang valid.")
    num = float(value)
    if not math.isfinite(num):
        raise ValueError(f"{field_name} harus berupa angka yang valid.")
    if allow_zero and num < 0:
        raise ValueError(f"{field_name} tidak boleh negatif.")
    if not allow_zero and num <= 0:
        raise ValueError(f"{field_name} harus lebih besar dari 0.")
    return num


def _validate_flag(value: Any, field_name: str) -> int:
    if isinstance(value, bool) or value not in (0, 1):
        raise ValueError(f"{field_name} harus bernilai 0 atau 1.")
    return int(value)


def _normalize_barcode(barcode: Optional[str]) -> Optional[str]:
    if barcode is None:
        return None
    cleaned = barcode.strip()
    return cleaned if cleaned else None


def list_categories(db_path: DbPath = None) -> list[dict]:
    """Mengambil seluruh kategori diurutkan berdasarkan nama."""
    with closing(database.get_connection(db_path)) as conn:
        rows = conn.execute(
            "SELECT * FROM categories ORDER BY nama_kategori ASC;"
        ).fetchall()
        return [dict(row) for row in rows]


def create_category(nama_kategori: str, db_path: DbPath = None) -> dict:
    """Menambahkan kategori baru dan mengembalikan data kategori tersebut."""
    if not isinstance(nama_kategori, str) or not nama_kategori.strip():
        raise ValueError("nama_kategori tidak boleh kosong.")
    cleaned = nama_kategori.strip()
    with closing(database.get_connection(db_path)) as conn:
        with conn:
            cursor = conn.execute(
                "INSERT INTO categories (nama_kategori) VALUES (?);",
                (cleaned,),
            )
            row = conn.execute(
                "SELECT * FROM categories WHERE id = ?;",
                (cursor.lastrowid,),
            ).fetchone()
            return dict(row)


def get_product(product_id: int, db_path: DbPath = None) -> Optional[dict]:
    """Mengambil satu produk beserta nama kategori berdasarkan ID."""
    with closing(database.get_connection(db_path)) as conn:
        row = conn.execute(
            """
            SELECT p.*, c.nama_kategori
            FROM products p
            LEFT JOIN categories c ON p.category_id = c.id
            WHERE p.id = ?;
            """,
            (product_id,),
        ).fetchone()
        return dict(row) if row is not None else None


def get_by_barcode(
    barcode: str,
    active_only: bool = True,
    db_path: DbPath = None,
) -> Optional[dict]:
    """Mencari produk berdasarkan barcode/SKU."""
    cleaned = _normalize_barcode(barcode)
    if cleaned is None:
        return None

    sql = """
        SELECT p.*, c.nama_kategori
        FROM products p
        LEFT JOIN categories c ON p.category_id = c.id
        WHERE p.barcode = ?
    """
    params: list[Any] = [cleaned]
    if active_only:
        sql += " AND p.is_active = 1"
    sql += ";"

    with closing(database.get_connection(db_path)) as conn:
        row = conn.execute(sql, params).fetchone()
        return dict(row) if row is not None else None


def search_products(
    keyword: str,
    active_only: bool = True,
    limit: int = 50,
    db_path: DbPath = None,
) -> list[dict]:
    """Mencari produk berdasarkan potongan nama atau barcode."""
    if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
        raise ValueError("limit harus berupa bilangan bulat lebih besar dari 0.")

    pattern = f"%{keyword.strip()}%" if isinstance(keyword, str) else "%%"
    sql = """
        SELECT p.*, c.nama_kategori
        FROM products p
        LEFT JOIN categories c ON p.category_id = c.id
        WHERE (p.nama LIKE ? OR p.barcode LIKE ?)
    """
    params: list[Any] = [pattern, pattern]
    if active_only:
        sql += " AND p.is_active = 1"
    sql += " ORDER BY p.nama ASC LIMIT ?;"
    params.append(limit)

    with closing(database.get_connection(db_path)) as conn:
        rows = conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]


def list_products(
    category_id: Optional[int] = None,
    active_only: bool = True,
    db_path: DbPath = None,
) -> list[dict]:
    """Mengambil daftar produk dengan filter opsional kategori dan status aktif."""
    conditions: list[str] = []
    params: list[Any] = []
    if active_only:
        conditions.append("p.is_active = 1")
    if category_id is not None:
        conditions.append("p.category_id = ?")
        params.append(category_id)

    sql = """
        SELECT p.*, c.nama_kategori
        FROM products p
        LEFT JOIN categories c ON p.category_id = c.id
    """
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)
    sql += " ORDER BY p.nama ASC;"

    with closing(database.get_connection(db_path)) as conn:
        rows = conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]


def create_product(
    nama: str,
    barcode: Optional[str] = None,
    category_id: Optional[int] = None,
    satuan: str = "pcs",
    is_curah: int = 0,
    harga_beli: float = 0.0,
    harga_jual: float = 0.0,
    stok: float = 0.0,
    stok_minimum: float = 5.0,
    is_active: int = 1,
    initial_stock_user_id: Optional[int] = None,
    db_path: DbPath = None,
) -> dict:
    """Membuat produk baru di tabel ``products``."""
    if not isinstance(nama, str) or not nama.strip():
        raise ValueError("nama produk tidak boleh kosong.")
    if not isinstance(satuan, str) or not satuan.strip():
        raise ValueError("satuan produk tidak boleh kosong.")

    cleaned_barcode = _normalize_barcode(barcode)
    is_curah_val = _validate_flag(is_curah, "is_curah")
    is_active_val = _validate_flag(is_active, "is_active")
    harga_beli_val = _validate_number(harga_beli, "harga_beli", allow_zero=True)
    harga_jual_val = _validate_number(harga_jual, "harga_jual", allow_zero=True)
    stok_val = _validate_number(stok, "stok", allow_zero=True)
    stok_min_val = _validate_number(stok_minimum, "stok_minimum", allow_zero=True)

    if is_curah_val == 0 and not stok_val.is_integer():
        raise ValueError("Produk non-curah hanya menerima stok bilangan bulat.")

    now_str = _now_str()
    with closing(database.get_connection(db_path)) as conn:
        with conn:
            cursor = conn.execute(
                """
                INSERT INTO products (
                    barcode, nama, category_id, satuan, is_curah,
                    harga_beli, harga_jual, stok, stok_minimum, is_active, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    cleaned_barcode,
                    nama.strip(),
                    category_id,
                    satuan.strip(),
                    is_curah_val,
                    harga_beli_val,
                    harga_jual_val,
                    stok_val,
                    stok_min_val,
                    is_active_val,
                    now_str,
                ),
            )
            product_id = int(cursor.lastrowid)
            if initial_stock_user_id is not None and stok_val > 0:
                conn.execute(
                    """
                    INSERT INTO stock_movements (product_id, tipe, qty, keterangan, user_id, created_at)
                    VALUES (?, 'masuk', ?, 'Stok awal produk baru', ?, ?);
                    """,
                    (product_id, stok_val, int(initial_stock_user_id), now_str),
                )
            row = conn.execute(
                """
                SELECT p.*, c.nama_kategori
                FROM products p
                LEFT JOIN categories c ON p.category_id = c.id
                WHERE p.id = ?;
                """,
                (product_id,),
            ).fetchone()
            return dict(row)


def update_product(product_id: int, db_path: DbPath = None, **fields: Any) -> dict:
    """Memperbarui atribut produk yang diizinkan dan mengembalikan data terbaru."""
    if not fields:
        raise ValueError("Tidak ada field yang diberikan untuk diperbarui.")

    unknown_fields = set(fields.keys()) - _ALLOWED_UPDATE_FIELDS
    if unknown_fields:
        raise ValueError(
            f"Field produk tidak dikenal: {', '.join(sorted(unknown_fields))}."
        )

    validated: dict[str, Any] = {}
    for key, value in fields.items():
        if key == "barcode":
            if value is not None and not isinstance(value, str):
                raise ValueError("barcode harus berupa string atau None.")
            validated[key] = _normalize_barcode(value)
        elif key in ("nama", "satuan"):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{key} tidak boleh kosong.")
            validated[key] = value.strip()
        elif key in ("is_curah", "is_active"):
            validated[key] = _validate_flag(value, key)
        elif key in ("harga_beli", "harga_jual", "stok", "stok_minimum"):
            validated[key] = _validate_number(value, key, allow_zero=True)
        else:
            validated[key] = value

    with closing(database.get_connection(db_path)) as conn:
        with conn:
            current = conn.execute(
                "SELECT id, is_curah, stok FROM products WHERE id = ?;",
                (product_id,),
            ).fetchone()
            if current is None:
                raise ValueError(f"Produk dengan id={product_id} tidak ditemukan.")

            effective_is_curah = validated.get("is_curah", int(current["is_curah"]))
            effective_stok = validated.get("stok", float(current["stok"]))
            if effective_is_curah == 0 and not float(effective_stok).is_integer():
                raise ValueError("Produk non-curah hanya menerima stok bilangan bulat.")

            validated["updated_at"] = _now_str()
            assignments = ", ".join(f"{col} = ?" for col in validated)
            params = list(validated.values()) + [product_id]
            conn.execute(
                f"UPDATE products SET {assignments} WHERE id = ?;",
                params,
            )

            row = conn.execute(
                """
                SELECT p.*, c.nama_kategori
                FROM products p
                LEFT JOIN categories c ON p.category_id = c.id
                WHERE p.id = ?;
                """,
                (product_id,),
            ).fetchone()
            return dict(row)


def set_product_tiers(
    product_id: int,
    tiers: Sequence[Union[dict, tuple[float, float], list[float]]],
    db_path: DbPath = None,
) -> list[dict]:
    """Mengganti seluruh harga grosir bertingkat produk dalam satu transaksi atomik."""
    parsed_tiers: list[tuple[float, float]] = []
    seen_min_qty: set[float] = set()

    for entry in tiers:
        if isinstance(entry, dict):
            if "min_qty" not in entry or "harga_satuan" not in entry:
                raise ValueError("Setiap tier dict wajib memiliki 'min_qty' dan 'harga_satuan'.")
            raw_min_qty = entry["min_qty"]
            raw_harga = entry["harga_satuan"]
        elif isinstance(entry, (tuple, list)) and len(entry) == 2:
            raw_min_qty, raw_harga = entry
        else:
            raise ValueError(
                "Format tier tidak valid; gunakan dict atau tuple (min_qty, harga_satuan)."
            )

        min_qty = _validate_number(raw_min_qty, "min_qty", allow_zero=False)
        harga_satuan = _validate_number(raw_harga, "harga_satuan", allow_zero=True)
        if min_qty in seen_min_qty:
            raise ValueError(f"Duplikat min_qty pada tiers: {min_qty}.")
        seen_min_qty.add(min_qty)
        parsed_tiers.append((min_qty, harga_satuan))

    with closing(database.get_connection(db_path)) as conn:
        with conn:
            product = conn.execute(
                "SELECT id FROM products WHERE id = ?;",
                (product_id,),
            ).fetchone()
            if product is None:
                raise ValueError(f"Produk dengan id={product_id} tidak ditemukan.")

            conn.execute(
                "DELETE FROM product_tiers WHERE product_id = ?;",
                (product_id,),
            )
            for min_qty, harga_satuan in parsed_tiers:
                conn.execute(
                    """
                    INSERT INTO product_tiers (product_id, min_qty, harga_satuan)
                    VALUES (?, ?, ?);
                    """,
                    (product_id, min_qty, harga_satuan),
                )

            rows = conn.execute(
                """
                SELECT * FROM product_tiers
                WHERE product_id = ?
                ORDER BY min_qty ASC;
                """,
                (product_id,),
            ).fetchall()
            return [dict(row) for row in rows]


def get_product_tiers(product_id: int, db_path: DbPath = None) -> list[dict]:
    """Mengambil seluruh tingkatan harga grosir untuk satu produk."""
    with closing(database.get_connection(db_path)) as conn:
        rows = conn.execute(
            """
            SELECT * FROM product_tiers
            WHERE product_id = ?
            ORDER BY min_qty ASC;
            """,
            (product_id,),
        ).fetchall()
        return [dict(row) for row in rows]


def adjust_stock(
    product_id: int,
    tipe: str,
    qty: float,
    keterangan: str,
    user_id: int,
    new_harga_beli: Optional[float] = None,
    db_path: DbPath = None,
) -> dict:
    """Menyesuaikan stok produk (dan opsional HPP) serta mencatat ``stock_movements`` atomik."""
    if tipe not in _ALLOWED_MOVEMENT_TYPES:
        raise ValueError(
            f"tipe mutasi stok tidak valid: {tipe}. "
            "Pilih salah satu dari: masuk, keluar, opname, rusak."
        )

    validated_hpp: Optional[float] = None
    if new_harga_beli is not None:
        validated_hpp = _validate_number(new_harga_beli, "new_harga_beli", allow_zero=True)

    now_str = _now_str()
    with closing(database.get_connection(db_path)) as conn:
        with conn:
            product = conn.execute(
                "SELECT id, nama, is_curah, stok, harga_beli FROM products WHERE id = ?;",
                (product_id,),
            ).fetchone()
            if product is None:
                raise ValueError(f"Produk dengan id={product_id} tidak ditemukan.")

            allow_zero = tipe == "opname"
            qty_val = _validate_number(qty, "qty", allow_zero=allow_zero)
            if int(product["is_curah"]) == 0 and not qty_val.is_integer():
                raise ValueError("Produk non-curah hanya menerima qty bilangan bulat.")

            old_stok = float(product["stok"])
            if tipe == "masuk":
                new_stok = round(old_stok + qty_val, 4)
                movement_qty = round(qty_val, 4)
            elif tipe in ("keluar", "rusak"):
                new_stok = round(old_stok - qty_val, 4)
                if new_stok < 0:
                    raise ValueError(
                        f"Stok '{product['nama']}' tidak cukup "
                        f"(tersedia {old_stok}, pengurangan {qty_val})."
                    )
                movement_qty = round(qty_val, 4)
            else:  # opname
                new_stok = round(qty_val, 4)
                movement_qty = round(new_stok - old_stok, 4)

            final_hpp = float(product["harga_beli"]) if validated_hpp is None else validated_hpp
            if validated_hpp is not None:
                conn.execute(
                    """
                    UPDATE products
                    SET stok = ?, harga_beli = ?, updated_at = ?
                    WHERE id = ?;
                    """,
                    (new_stok, final_hpp, now_str, product_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE products
                    SET stok = ?, updated_at = ?
                    WHERE id = ?;
                    """,
                    (new_stok, now_str, product_id),
                )

            cursor = conn.execute(
                """
                INSERT INTO stock_movements (product_id, tipe, qty, keterangan, user_id, created_at)
                VALUES (?, ?, ?, ?, ?, ?);
                """,
                (product_id, tipe, movement_qty, keterangan, user_id, now_str),
            )
            movement_id = int(cursor.lastrowid)

            return {
                "product_id": int(product_id),
                "tipe": tipe,
                "stok_sebelum": old_stok,
                "stok_sesudah": new_stok,
                "movement_qty": movement_qty,
                "harga_beli": final_hpp,
                "movement_id": movement_id,
            }


def get_low_stock_products(db_path: DbPath = None) -> list[dict]:
    """Mengambil produk aktif dengan ``stok <= stok_minimum``."""
    with closing(database.get_connection(db_path)) as conn:
        rows = conn.execute(
            """
            SELECT p.*, c.nama_kategori
            FROM products p
            LEFT JOIN categories c ON p.category_id = c.id
            WHERE p.is_active = 1 AND p.stok <= p.stok_minimum
            ORDER BY (p.stok - p.stok_minimum) ASC, p.nama ASC;
            """
        ).fetchall()
        return [dict(row) for row in rows]


def list_stock_movements(
    product_id: Optional[int] = None,
    tipe: Optional[str] = None,
    limit: int = 100,
    db_path: DbPath = None,
) -> list[dict]:
    """Mengambil riwayat mutasi stok terbaru beserta nama produk dan operator."""
    if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
        raise ValueError("limit harus berupa bilangan bulat lebih besar dari 0.")
    if tipe is not None and tipe not in _ALLOWED_MOVEMENT_TYPES:
        raise ValueError(f"tipe mutasi stok tidak valid: {tipe}.")

    conditions: list[str] = []
    params: list[Any] = []
    if product_id is not None:
        conditions.append("sm.product_id = ?")
        params.append(product_id)
    if tipe is not None:
        conditions.append("sm.tipe = ?")
        params.append(tipe)

    sql = """
        SELECT
            sm.id,
            sm.product_id,
            p.barcode,
            p.nama AS nama_produk,
            p.satuan,
            p.is_curah,
            sm.tipe,
            sm.qty,
            sm.keterangan,
            sm.user_id,
            u.nama AS nama_user,
            sm.created_at
        FROM stock_movements sm
        JOIN products p ON p.id = sm.product_id
        JOIN users u ON u.id = sm.user_id
    """
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)
    sql += " ORDER BY sm.created_at DESC, sm.id DESC LIMIT ?;"
    params.append(limit)

    with closing(database.get_connection(db_path)) as conn:
        rows = conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]


def delete_or_deactivate_product(
    product_id: int,
    db_path: DbPath = None,
) -> dict:
    """Menghapus produk bila belum pernah terjual, atau menonaktifkannya jika sudah ada transaksi."""
    now_str = _now_str()
    with closing(database.get_connection(db_path)) as conn:
        with conn:
            product = conn.execute(
                "SELECT id, nama FROM products WHERE id = ?;",
                (product_id,),
            ).fetchone()
            if product is None:
                raise ValueError(f"Produk dengan id={product_id} tidak ditemukan.")

            trx_count = conn.execute(
                "SELECT COUNT(*) AS cnt FROM transaction_items WHERE product_id = ?;",
                (product_id,),
            ).fetchone()["cnt"]

            if int(trx_count) > 0:
                conn.execute(
                    "UPDATE products SET is_active = 0, updated_at = ? WHERE id = ?;",
                    (now_str, product_id),
                )
                return {
                    "action": "deactivated",
                    "nama": product["nama"],
                    "message": (
                        f"Produk '{product['nama']}' sudah pernah tercatat dalam transaksi "
                        "sehingga dinonaktifkan (disembunyikan dari kasir) agar riwayat laporan tetap aman."
                    ),
                }

            conn.execute("DELETE FROM stock_movements WHERE product_id = ?;", (product_id,))
            conn.execute("DELETE FROM products WHERE id = ?;", (product_id,))
            return {
                "action": "deleted",
                "nama": product["nama"],
                "message": f"Produk '{product['nama']}' berhasil dihapus permanen.",
            }


