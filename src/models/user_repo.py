"""Repository pengguna dan autentikasi login (PBKDF2-HMAC-SHA256)."""

from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Optional, Union

from src import database

DbPath = Optional[Union[str, Path]]

_ALLOWED_ROLES = frozenset({"admin", "kasir"})


def _now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def authenticate_user(
    username: str,
    plain_password: str,
    db_path: DbPath = None,
) -> Optional[dict]:
    """Memverifikasi kredensial login dan mengembalikan profil user tanpa password_hash."""
    if not isinstance(username, str) or not isinstance(plain_password, str):
        return None
    cleaned_username = username.strip()
    if not cleaned_username or not plain_password:
        return None

    with closing(database.get_connection(db_path)) as conn:
        row = conn.execute(
            """
            SELECT id, nama, username, password_hash, role, created_at
            FROM users
            WHERE username = ?;
            """,
            (cleaned_username,),
        ).fetchone()

    if row is None:
        return None
    if not database.verify_password(plain_password, row["password_hash"]):
        return None

    return {
        "id": int(row["id"]),
        "nama": row["nama"],
        "username": row["username"],
        "role": row["role"],
        "created_at": row["created_at"],
    }


def list_users(db_path: DbPath = None) -> list[dict]:
    """Mengambil seluruh daftar pengguna tanpa kolom password_hash."""
    with closing(database.get_connection(db_path)) as conn:
        rows = conn.execute(
            """
            SELECT id, nama, username, role, created_at
            FROM users
            ORDER BY role ASC, nama ASC;
            """
        ).fetchall()
        return [dict(row) for row in rows]


def create_user(
    nama: str,
    username: str,
    plain_password: str,
    role: str = "kasir",
    db_path: DbPath = None,
) -> dict:
    """Menambahkan pengguna baru dengan password ter-hash PBKDF2."""
    if not isinstance(nama, str) or not nama.strip():
        raise ValueError("nama pengguna tidak boleh kosong.")
    if not isinstance(username, str) or not username.strip():
        raise ValueError("username tidak boleh kosong.")
    if role not in _ALLOWED_ROLES:
        raise ValueError("role harus 'admin' atau 'kasir'.")

    password_hash = database.hash_password(plain_password)
    now_str = _now_str()

    with closing(database.get_connection(db_path)) as conn:
        with conn:
            cursor = conn.execute(
                """
                INSERT INTO users (nama, username, password_hash, role, created_at)
                VALUES (?, ?, ?, ?, ?);
                """,
                (nama.strip(), username.strip(), password_hash, role, now_str),
            )
            row = conn.execute(
                """
                SELECT id, nama, username, role, created_at
                FROM users
                WHERE id = ?;
                """,
                (cursor.lastrowid,),
            ).fetchone()
            return dict(row)


def update_user_password(
    user_id: int,
    new_plain_password: str,
    db_path: DbPath = None,
) -> None:
    """Mengubah password pengguna dengan hash PBKDF2-HMAC-SHA256 baru."""
    if not isinstance(new_plain_password, str) or len(new_plain_password) < 4:
        raise ValueError("Password baru minimal 4 karakter.")

    password_hash = database.hash_password(new_plain_password)
    with closing(database.get_connection(db_path)) as conn:
        with conn:
            cursor = conn.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?;",
                (password_hash, user_id),
            )
            if cursor.rowcount == 0:
                raise ValueError(f"Pengguna dengan id={user_id} tidak ditemukan.")


def delete_user(
    user_id: int,
    current_user_id: Optional[int] = None,
    db_path: DbPath = None,
) -> None:
    """Menghapus akun pengguna jika bukan akun aktif, bukan admin terakhir, dan belum bertransaksi."""
    if current_user_id is not None and int(user_id) == int(current_user_id):
        raise ValueError("Tidak dapat menghapus akun yang sedang digunakan untuk login.")

    with closing(database.get_connection(db_path)) as conn:
        with conn:
            user = conn.execute(
                "SELECT id, role FROM users WHERE id = ?;",
                (user_id,),
            ).fetchone()
            if user is None:
                raise ValueError(f"Pengguna dengan id={user_id} tidak ditemukan.")

            if user["role"] == "admin":
                admin_count = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM users WHERE role = 'admin';"
                ).fetchone()["cnt"]
                if int(admin_count) <= 1:
                    raise ValueError("Tidak dapat menghapus satu-satunya akun Admin.")

            for table_name, label in (
                ("transactions", "transaksi penjualan"),
                ("stock_movements", "riwayat mutasi stok"),
                ("debt_payments", "riwayat pembayaran piutang"),
            ):
                ref_count = conn.execute(
                    f"SELECT COUNT(*) AS cnt FROM {table_name} WHERE user_id = ?;",
                    (user_id,),
                ).fetchone()["cnt"]
                if int(ref_count) > 0:
                    raise ValueError(
                        f"Akun ini tidak dapat dihapus karena sudah tercatat pada {label}."
                    )

            conn.execute("DELETE FROM users WHERE id = ?;", (user_id,))

