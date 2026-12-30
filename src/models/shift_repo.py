"""Repository manajemen Shift Kasir, Kas Masuk/Keluar/Setor, & Rekonsiliasi Laci (v1.5.2)."""

from contextlib import closing
from datetime import datetime
import math
from pathlib import Path
from typing import Any, Optional, Union

from src import database

DbPath = Optional[Union[str, Path]]

_ALLOWED_CASH_TYPES = frozenset({"masuk", "keluar", "setor"})


def _validate_amount(value: Any, field_name: str, allow_zero: bool = True) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field_name} harus berupa angka yang valid.")
    num = float(value)
    if not math.isfinite(num):
        raise ValueError(f"{field_name} harus berupa angka yang valid.")
    rounded = round(num, 2)
    if allow_zero and rounded < 0:
        raise ValueError(f"{field_name} tidak boleh negatif.")
    if not allow_zero and rounded <= 0:
        raise ValueError(f"{field_name} harus lebih besar dari 0.")
    return rounded


def _generate_kode_shift(conn, now: datetime) -> str:
    date_str = now.strftime("%Y%m%d")
    prefix = f"SHF-{date_str}-"
    row = conn.execute(
        """
        SELECT kode_shift FROM cashier_shifts
        WHERE kode_shift LIKE ?
        ORDER BY kode_shift DESC
        LIMIT 1;
        """,
        (f"{prefix}%",),
    ).fetchone()
    next_seq = 1
    if row is not None:
        try:
            next_seq = int(str(row["kode_shift"]).rsplit("-", 1)[-1]) + 1
        except ValueError:
            next_seq = 1
    return f"{prefix}{next_seq:02d}"


def get_active_shift(
    user_id: Optional[int] = None,
    db_path: DbPath = None,
) -> Optional[dict]:
    """Mengembalikan shift kasir yang sedang aktif (``status='open'``) jika ada."""
    with closing(database.get_connection(db_path)) as conn:
        if user_id is not None:
            row = conn.execute(
                """
                SELECT s.*, u.nama AS kasir_nama, u.username AS kasir_username
                FROM cashier_shifts s
                JOIN users u ON u.id = s.user_id
                WHERE s.status = 'open' AND s.user_id = ?
                ORDER BY s.opened_at DESC, s.id DESC
                LIMIT 1;
                """,
                (int(user_id),),
            ).fetchone()
        else:
            row = conn.execute(
                """
                SELECT s.*, u.nama AS kasir_nama, u.username AS kasir_username
                FROM cashier_shifts s
                JOIN users u ON u.id = s.user_id
                WHERE s.status = 'open'
                ORDER BY s.opened_at DESC, s.id DESC
                LIMIT 1;
                """
            ).fetchone()
        return dict(row) if row is not None else None


def get_shift(shift_id: int, db_path: DbPath = None) -> Optional[dict]:
    """Mengambil satu data shift berdasarkan ID."""
    with closing(database.get_connection(db_path)) as conn:
        row = conn.execute(
            """
            SELECT s.*, u.nama AS kasir_nama, u.username AS kasir_username
            FROM cashier_shifts s
            JOIN users u ON u.id = s.user_id
            WHERE s.id = ?;
            """,
            (int(shift_id),),
        ).fetchone()
        return dict(row) if row is not None else None


def open_shift(
    user_id: int,
    modal_awal: float,
    catatan: str = "",
    db_path: DbPath = None,
) -> dict:
    """Membuka shift kasir baru dengan modal awal uang receh/laci."""
    modal_val = _validate_amount(modal_awal, "modal_awal", allow_zero=True)
    now = datetime.now()
    now_str = now.strftime("%Y-%m-%d %H:%M:%S")
    cleaned_note = catatan.strip() if isinstance(catatan, str) else ""

    with closing(database.get_connection(db_path)) as conn:
        with conn:
            existing = conn.execute(
                "SELECT kode_shift FROM cashier_shifts WHERE status = 'open' LIMIT 1;"
            ).fetchone()
            if existing is not None:
                raise ValueError(
                    f"Shift '{existing['kode_shift']}' masih aktif. "
                    "Tutup shift sebelumnya terlebih dahulu sebelum membuka shift baru."
                )

            user_row = conn.execute(
                "SELECT id FROM users WHERE id = ?;", (int(user_id),)
            ).fetchone()
            if user_row is None:
                raise ValueError(f"User dengan id={user_id} tidak ditemukan.")

            kode_shift = _generate_kode_shift(conn, now)
            start_trx_id = int(
                conn.execute("SELECT COALESCE(MAX(id), 0) FROM transactions;").fetchone()[0]
            )
            start_debt_id = int(
                conn.execute("SELECT COALESCE(MAX(id), 0) FROM debt_payments;").fetchone()[0]
            )
            start_ret_id = int(
                conn.execute("SELECT COALESCE(MAX(id), 0) FROM returns;").fetchone()[0]
            )
            cursor = conn.execute(
                """
                INSERT INTO cashier_shifts (
                    kode_shift, user_id, opened_at,
                    start_trx_id, start_debt_payment_id, start_return_id,
                    modal_awal, ekspektasi_tunai, status, catatan
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'open', ?);
                """,
                (
                    kode_shift,
                    int(user_id),
                    now_str,
                    start_trx_id,
                    start_debt_id,
                    start_ret_id,
                    modal_val,
                    modal_val,
                    cleaned_note or None,
                ),
            )
            shift_id = int(cursor.lastrowid)

    return calculate_shift_summary(shift_id, db_path=db_path)


def add_cash_movement(
    shift_id: int,
    tipe: str,
    jumlah: float,
    keterangan: str,
    user_id: int,
    db_path: DbPath = None,
) -> dict:
    """Mencatat kas masuk tambahan, kas keluar operasional, atau setor brankas pada shift aktif."""
    if tipe not in _ALLOWED_CASH_TYPES:
        raise ValueError("tipe kas harus salah satu dari: 'masuk', 'keluar', atau 'setor'.")
    amount_val = _validate_amount(jumlah, "jumlah", allow_zero=False)
    cleaned_desc = keterangan.strip() if isinstance(keterangan, str) else ""
    if not cleaned_desc:
        raise ValueError("Keterangan mutasi kas wajib diisi.")

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with closing(database.get_connection(db_path)) as conn:
        with conn:
            shift = conn.execute(
                "SELECT id, status FROM cashier_shifts WHERE id = ?;",
                (int(shift_id),),
            ).fetchone()
            if shift is None:
                raise ValueError(f"Shift dengan id={shift_id} tidak ditemukan.")
            if str(shift["status"]) != "open":
                raise ValueError("Shift sudah ditutup; tidak dapat menambah mutasi kas.")

            cursor = conn.execute(
                """
                INSERT INTO cash_drawer_movements (
                    shift_id, tipe, jumlah, keterangan, user_id, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?);
                """,
                (int(shift_id), tipe, amount_val, cleaned_desc, int(user_id), now_str),
            )
            move_id = int(cursor.lastrowid)
            row = conn.execute(
                """
                SELECT m.*, u.nama AS operator_nama
                FROM cash_drawer_movements m
                JOIN users u ON u.id = m.user_id
                WHERE m.id = ?;
                """,
                (move_id,),
            ).fetchone()
            return dict(row)


def list_cash_movements(shift_id: int, db_path: DbPath = None) -> list[dict]:
    """Mengambil daftar kas masuk/keluar/setor pada sebuah shift."""
    with closing(database.get_connection(db_path)) as conn:
        rows = conn.execute(
            """
            SELECT m.*, u.nama AS operator_nama
            FROM cash_drawer_movements m
            JOIN users u ON u.id = m.user_id
            WHERE m.shift_id = ?
            ORDER BY m.created_at DESC, m.id DESC;
            """,
            (int(shift_id),),
        ).fetchall()
        return [dict(row) for row in rows]


def _compute_shift_metrics(
    conn,
    shift_row,
    end_trx_id: Optional[int] = None,
    end_debt_id: Optional[int] = None,
    end_ret_id: Optional[int] = None,
) -> dict:
    shift_id = int(shift_row["id"])
    modal_awal = round(float(shift_row["modal_awal"]), 2)
    start_trx = int(shift_row["start_trx_id"] or 0)
    start_debt = int(shift_row["start_debt_payment_id"] or 0)
    start_ret = int(shift_row["start_return_id"] or 0)

    eff_end_trx = (
        int(end_trx_id)
        if end_trx_id is not None
        else (int(shift_row["end_trx_id"]) if shift_row["end_trx_id"] is not None else None)
    )
    eff_end_debt = (
        int(end_debt_id)
        if end_debt_id is not None
        else (
            int(shift_row["end_debt_payment_id"])
            if shift_row["end_debt_payment_id"] is not None
            else None
        )
    )
    eff_end_ret = (
        int(end_ret_id)
        if end_ret_id is not None
        else (int(shift_row["end_return_id"]) if shift_row["end_return_id"] is not None else None)
    )

    trx_bound_sql = "t.id > ? AND t.id <= ?" if eff_end_trx is not None else "t.id > ?"
    trx_bound_params = (start_trx, eff_end_trx) if eff_end_trx is not None else (start_trx,)

    trx_stats = conn.execute(
        f"""
        SELECT
            COUNT(*) AS jumlah_transaksi,
            COALESCE(SUM(t.total_harga), 0.0) AS gross_omzet,
            COALESCE(
                SUM(
                    CASE
                        WHEN EXISTS (SELECT 1 FROM transaction_payments tp WHERE tp.transaction_id = t.id)
                        THEN COALESCE((SELECT SUM(tp.jumlah) FROM transaction_payments tp WHERE tp.transaction_id = t.id AND tp.metode = 'tunai'), 0.0)
                        WHEN t.metode_bayar = 'tunai' THEN (t.bayar - t.kembalian)
                        ELSE 0.0
                    END
                ),
                0.0
            ) AS tunai_penjualan,
            COALESCE(
                SUM(
                    CASE
                        WHEN EXISTS (SELECT 1 FROM transaction_payments tp WHERE tp.transaction_id = t.id)
                        THEN COALESCE((SELECT SUM(tp.jumlah) FROM transaction_payments tp WHERE tp.transaction_id = t.id AND tp.metode = 'qris'), 0.0)
                        WHEN t.metode_bayar = 'qris' THEN t.total_harga
                        ELSE 0.0
                    END
                ),
                0.0
            ) AS qris_penjualan,
            COALESCE(
                SUM(
                    CASE
                        WHEN EXISTS (SELECT 1 FROM transaction_payments tp WHERE tp.transaction_id = t.id)
                        THEN 0.0
                        WHEN t.metode_bayar = 'bon' THEN (t.bayar - t.kembalian)
                        ELSE 0.0
                    END
                ),
                0.0
            ) AS dp_bon_tunai,
            COALESCE(
                SUM(
                    CASE
                        WHEN EXISTS (SELECT 1 FROM transaction_payments tp WHERE tp.transaction_id = t.id)
                        THEN COALESCE((SELECT SUM(tp.jumlah) FROM transaction_payments tp WHERE tp.transaction_id = t.id AND tp.metode = 'bon'), 0.0)
                        WHEN t.metode_bayar = 'bon' AND t.total_harga > (t.bayar - t.kembalian)
                        THEN t.total_harga - (t.bayar - t.kembalian)
                        ELSE 0.0
                    END
                ),
                0.0
            ) AS total_bon_baru
        FROM transactions t
        WHERE COALESCE(t.is_void, 0) = 0 AND {trx_bound_sql};
        """,
        trx_bound_params,
    ).fetchone()

    void_count = int(
        conn.execute(
            f"""
            SELECT COUNT(*) AS cnt FROM transactions t
            WHERE COALESCE(t.is_void, 0) = 1 AND {trx_bound_sql};
            """,
            trx_bound_params,
        ).fetchone()["cnt"]
    )

    debt_bound_sql = "id > ? AND id <= ?" if eff_end_debt is not None else "id > ?"
    debt_bound_params = (start_debt, eff_end_debt) if eff_end_debt is not None else (start_debt,)
    debt_paid = round(
        float(
            conn.execute(
                f"""
                SELECT COALESCE(SUM(jumlah_bayar), 0.0) AS s
                FROM debt_payments
                WHERE {debt_bound_sql};
                """,
                debt_bound_params,
            ).fetchone()["s"]
        ),
        2,
    )

    ret_bound_sql = "id > ? AND id <= ?" if eff_end_ret is not None else "id > ?"
    ret_bound_params = (start_ret, eff_end_ret) if eff_end_ret is not None else (start_ret,)
    ret_stats = conn.execute(
        f"""
        SELECT
            COALESCE(SUM(CASE WHEN tipe = 'retur' THEN total_refund ELSE 0.0 END), 0.0) AS total_retur,
            COALESCE(SUM(refund_tunai), 0.0) AS total_refund_tunai
        FROM returns
        WHERE {ret_bound_sql};
        """,
        ret_bound_params,
    ).fetchone()

    cash_moves = conn.execute(
        """
        SELECT
            COALESCE(SUM(CASE WHEN tipe = 'masuk' THEN jumlah ELSE 0.0 END), 0.0) AS kas_masuk,
            COALESCE(SUM(CASE WHEN tipe IN ('keluar', 'setor') THEN jumlah ELSE 0.0 END), 0.0) AS kas_keluar
        FROM cash_drawer_movements
        WHERE shift_id = ?;
        """,
        (shift_id,),
    ).fetchone()

    tunai_penjualan = round(float(trx_stats["tunai_penjualan"]), 2)
    dp_bon_tunai = round(float(trx_stats["dp_bon_tunai"]), 2)
    total_tunai_sistem = round(tunai_penjualan + dp_bon_tunai, 2)
    total_qris_sistem = round(float(trx_stats["qris_penjualan"]), 2)
    total_bon_sistem = round(float(trx_stats["total_bon_baru"]), 2)
    total_retur = round(float(ret_stats["total_retur"]), 2)
    total_refund_tunai = round(float(ret_stats["total_refund_tunai"]), 2)
    total_kas_masuk = round(float(cash_moves["kas_masuk"]), 2)
    total_kas_keluar = round(float(cash_moves["kas_keluar"]), 2)
    total_omzet_bersih = round(float(trx_stats["gross_omzet"]) - total_retur, 2)

    ekspektasi_tunai = round(
        modal_awal
        + total_tunai_sistem
        + debt_paid
        + total_kas_masuk
        - total_kas_keluar
        - total_refund_tunai,
        2,
    )

    result = dict(shift_row)
    result.update(
        {
            "jumlah_transaksi": int(trx_stats["jumlah_transaksi"]),
            "jumlah_void": void_count,
            "total_omzet_bersih": total_omzet_bersih,
            "total_tunai_sistem": total_tunai_sistem,
            "total_qris_sistem": total_qris_sistem,
            "total_bon_sistem": total_bon_sistem,
            "total_bayar_bon_tunai": debt_paid,
            "total_retur": total_retur,
            "total_refund_tunai": total_refund_tunai,
            "total_kas_masuk": total_kas_masuk,
            "total_kas_keluar": total_kas_keluar,
            "ekspektasi_tunai": ekspektasi_tunai,
        }
    )
    return result


def calculate_shift_summary(shift_id: int, db_path: DbPath = None) -> dict:
    """Menghitung ringkasan live (X-Report) atau final (Z-Report) untuk satu shift."""
    with closing(database.get_connection(db_path)) as conn:
        row = conn.execute(
            """
            SELECT s.*, u.nama AS kasir_nama, u.username AS kasir_username
            FROM cashier_shifts s
            JOIN users u ON u.id = s.user_id
            WHERE s.id = ?;
            """,
            (int(shift_id),),
        ).fetchone()
        if row is None:
            raise ValueError(f"Shift dengan id={shift_id} tidak ditemukan.")

        return _compute_shift_metrics(conn, row)


def close_shift(
    shift_id: int,
    uang_fisik_akhir: float,
    catatan: str = "",
    db_path: DbPath = None,
) -> dict:
    """Menutup shift kasir secara atomik, menyimpan snapshot Z-Report & selisih laci."""
    fisik_val = _validate_amount(uang_fisik_akhir, "uang_fisik_akhir", allow_zero=True)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cleaned_note = catatan.strip() if isinstance(catatan, str) else ""

    with closing(database.get_connection(db_path)) as conn:
        with conn:
            row = conn.execute(
                """
                SELECT s.*, u.nama AS kasir_nama, u.username AS kasir_username
                FROM cashier_shifts s
                JOIN users u ON u.id = s.user_id
                WHERE s.id = ?;
                """,
                (int(shift_id),),
            ).fetchone()
            if row is None:
                raise ValueError(f"Shift dengan id={shift_id} tidak ditemukan.")
            if str(row["status"]) != "open":
                raise ValueError(f"Shift '{row['kode_shift']}' sudah ditutup sebelumnya.")

            end_trx_id = int(
                conn.execute("SELECT COALESCE(MAX(id), 0) FROM transactions;").fetchone()[0]
            )
            end_debt_id = int(
                conn.execute("SELECT COALESCE(MAX(id), 0) FROM debt_payments;").fetchone()[0]
            )
            end_ret_id = int(
                conn.execute("SELECT COALESCE(MAX(id), 0) FROM returns;").fetchone()[0]
            )

            metrics = _compute_shift_metrics(
                conn,
                row,
                end_trx_id=end_trx_id,
                end_debt_id=end_debt_id,
                end_ret_id=end_ret_id,
            )
            selisih = round(fisik_val - float(metrics["ekspektasi_tunai"]), 2)
            merged_note = cleaned_note or (row["catatan"] or "")

            conn.execute(
                """
                UPDATE cashier_shifts
                SET closed_at = ?,
                    end_trx_id = ?,
                    end_debt_payment_id = ?,
                    end_return_id = ?,
                    total_tunai_sistem = ?,
                    total_qris_sistem = ?,
                    total_bon_sistem = ?,
                    total_bayar_bon_tunai = ?,
                    total_refund_tunai = ?,
                    total_kas_masuk = ?,
                    total_kas_keluar = ?,
                    ekspektasi_tunai = ?,
                    uang_fisik_akhir = ?,
                    selisih = ?,
                    jumlah_transaksi = ?,
                    status = 'closed',
                    catatan = ?
                WHERE id = ?;
                """,
                (
                    now_str,
                    end_trx_id,
                    end_debt_id,
                    end_ret_id,
                    metrics["total_tunai_sistem"],
                    metrics["total_qris_sistem"],
                    metrics["total_bon_sistem"],
                    metrics["total_bayar_bon_tunai"],
                    metrics["total_refund_tunai"],
                    metrics["total_kas_masuk"],
                    metrics["total_kas_keluar"],
                    metrics["ekspektasi_tunai"],
                    fisik_val,
                    selisih,
                    metrics["jumlah_transaksi"],
                    merged_note or None,
                    int(shift_id),
                ),
            )

            metrics["closed_at"] = now_str
            metrics["end_trx_id"] = end_trx_id
            metrics["end_debt_payment_id"] = end_debt_id
            metrics["end_return_id"] = end_ret_id
            metrics["uang_fisik_akhir"] = fisik_val
            metrics["selisih"] = selisih
            metrics["status"] = "closed"
            metrics["catatan"] = merged_note or None
            return metrics


def list_shifts(limit: int = 100, db_path: DbPath = None) -> list[dict]:
    """Mengambil riwayat shift kasir terbaru."""
    with closing(database.get_connection(db_path)) as conn:
        rows = conn.execute(
            """
            SELECT s.*, u.nama AS kasir_nama, u.username AS kasir_username
            FROM cashier_shifts s
            JOIN users u ON u.id = s.user_id
            ORDER BY s.opened_at DESC, s.id DESC
            LIMIT ?;
            """,
            (max(1, int(limit)),),
        ).fetchall()
        return [dict(row) for row in rows]
