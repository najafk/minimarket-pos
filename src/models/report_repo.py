"""Repository laporan penjualan, laba kotor (snapshot HPP), kas masuk, dan produk terlaris."""

from contextlib import closing
from datetime import date, datetime
from pathlib import Path
from typing import Optional, Union

from src import database

DbPath = Optional[Union[str, Path]]
DateInput = Union[str, date, datetime]


def _normalize_date_bounds(
    start_date: DateInput,
    end_date: DateInput,
) -> tuple[str, str, str, str]:
    def _parse(value: DateInput, is_end: bool) -> tuple[str, str]:
        if isinstance(value, datetime):
            ts = value.strftime("%Y-%m-%d %H:%M:%S")
            return value.strftime("%Y-%m-%d"), ts
        if isinstance(value, date):
            d_str = value.strftime("%Y-%m-%d")
            return d_str, f"{d_str} 23:59:59" if is_end else f"{d_str} 00:00:00"
        if isinstance(value, str):
            cleaned = value.strip()
            if len(cleaned) == 10:
                date.fromisoformat(cleaned)
                return cleaned, f"{cleaned} 23:59:59" if is_end else f"{cleaned} 00:00:00"
            parsed_dt = datetime.strptime(cleaned, "%Y-%m-%d %H:%M:%S")
            return parsed_dt.strftime("%Y-%m-%d"), cleaned
        raise ValueError(f"Format tanggal tidak valid: {value!r}")

    start_label, start_ts = _parse(start_date, is_end=False)
    end_label, end_ts = _parse(end_date, is_end=True)
    if start_ts > end_ts:
        raise ValueError("start_date tidak boleh lebih besar dari end_date.")
    return start_label, end_label, start_ts, end_ts


def get_sales_summary(
    start_date: DateInput,
    end_date: DateInput,
    db_path: DbPath = None,
) -> dict:
    """Menghitung ringkasan penjualan pada rentang tanggal inklusif.

    Menjalankan tiga query terpisah (level transaksi, level item, dan pembayaran
    piutang) agar kolom level transaksi tidak terduplikasi oleh jumlah item.
    """
    start_label, end_label, start_ts, end_ts = _normalize_date_bounds(
        start_date, end_date
    )

    with closing(database.get_connection(db_path)) as conn:
        trx_stats = conn.execute(
            """
            SELECT
                COUNT(*) AS total_transaksi,
                COALESCE(SUM(total_harga), 0.0) AS total_omzet,
                COALESCE(SUM(diskon), 0.0) AS total_diskon,
                COALESCE(SUM(bayar - kembalian), 0.0) AS kas_masuk_penjualan,
                COALESCE(
                    SUM(
                        CASE
                            WHEN total_harga > (bayar - kembalian)
                            THEN total_harga - (bayar - kembalian)
                            ELSE 0.0
                        END
                    ),
                    0.0
                ) AS piutang_baru,
                COALESCE(SUM(sisa_utang), 0.0) AS sisa_piutang_periode
            FROM transactions
            WHERE created_at BETWEEN ? AND ?;
            """,
            (start_ts, end_ts),
        ).fetchone()

        item_stats = conn.execute(
            """
            SELECT
                COALESCE(SUM((ti.harga_jual_saat_itu - ti.harga_beli_saat_itu) * ti.qty), 0.0)
                    AS gross_margin_before_discount,
                COALESCE(SUM(ti.harga_beli_saat_itu * ti.qty), 0.0) AS total_hpp
            FROM transaction_items ti
            JOIN transactions t ON t.id = ti.transaction_id
            WHERE t.created_at BETWEEN ? AND ?;
            """,
            (start_ts, end_ts),
        ).fetchone()

        debt_stats = conn.execute(
            """
            SELECT COALESCE(SUM(jumlah_bayar), 0.0) AS kas_masuk_piutang
            FROM debt_payments
            WHERE created_at BETWEEN ? AND ?;
            """,
            (start_ts, end_ts),
        ).fetchone()

    total_transaksi = int(trx_stats["total_transaksi"])
    total_omzet = round(float(trx_stats["total_omzet"]), 2)
    total_diskon = round(float(trx_stats["total_diskon"]), 2)
    kas_masuk_penjualan = round(float(trx_stats["kas_masuk_penjualan"]), 2)
    piutang_baru = round(float(trx_stats["piutang_baru"]), 2)
    sisa_piutang_periode = round(float(trx_stats["sisa_piutang_periode"]), 2)

    gross_margin_before_discount = float(item_stats["gross_margin_before_discount"])
    total_hpp = round(float(item_stats["total_hpp"]), 2)
    estimasi_laba_kotor = round(gross_margin_before_discount - total_diskon, 2)

    kas_masuk_piutang = round(float(debt_stats["kas_masuk_piutang"]), 2)
    kas_masuk = round(kas_masuk_penjualan + kas_masuk_piutang, 2)

    return {
        "start_date": start_label,
        "end_date": end_label,
        "total_transaksi": total_transaksi,
        "total_omzet": total_omzet,
        "total_diskon": total_diskon,
        "total_hpp": total_hpp,
        "estimasi_laba_kotor": estimasi_laba_kotor,
        "kas_masuk": kas_masuk,
        "kas_masuk_penjualan": kas_masuk_penjualan,
        "kas_masuk_piutang": kas_masuk_piutang,
        "piutang_baru": piutang_baru,
        "sisa_piutang_periode": sisa_piutang_periode,
    }


def get_top_products(
    start_date: DateInput,
    end_date: DateInput,
    limit: int = 10,
    db_path: DbPath = None,
) -> list[dict]:
    """Mengambil daftar produk terlaris berdasarkan total qty dan omzet."""
    if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
        raise ValueError("limit harus berupa bilangan bulat lebih besar dari 0.")

    _, _, start_ts, end_ts = _normalize_date_bounds(start_date, end_date)

    with closing(database.get_connection(db_path)) as conn:
        rows = conn.execute(
            """
            SELECT
                p.id AS product_id,
                p.barcode,
                p.nama,
                p.satuan,
                ROUND(SUM(ti.qty), 4) AS total_qty,
                ROUND(SUM(ti.subtotal), 2) AS total_omzet,
                ROUND(SUM((ti.harga_jual_saat_itu - ti.harga_beli_saat_itu) * ti.qty), 2)
                    AS estimasi_laba_kotor
            FROM transaction_items ti
            JOIN transactions t ON t.id = ti.transaction_id
            JOIN products p ON p.id = ti.product_id
            WHERE t.created_at BETWEEN ? AND ?
            GROUP BY p.id, p.barcode, p.nama, p.satuan
            ORDER BY total_qty DESC, total_omzet DESC
            LIMIT ?;
            """,
            (start_ts, end_ts, limit),
        ).fetchall()
        return [dict(row) for row in rows]


def list_transactions(
    start_date: DateInput,
    end_date: DateInput,
    limit: int = 200,
    db_path: DbPath = None,
) -> list[dict]:
    """Mengambil daftar transaksi pada rentang tanggal untuk riwayat & cetak ulang struk."""
    if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
        raise ValueError("limit harus berupa bilangan bulat lebih besar dari 0.")

    _, _, start_ts, end_ts = _normalize_date_bounds(start_date, end_date)
    with closing(database.get_connection(db_path)) as conn:
        rows = conn.execute(
            """
            SELECT
                t.*,
                u.nama AS kasir_nama,
                c.nama AS customer_nama
            FROM transactions t
            JOIN users u ON u.id = t.user_id
            LEFT JOIN customers c ON c.id = t.customer_id
            WHERE t.created_at BETWEEN ? AND ?
            ORDER BY t.created_at DESC, t.id DESC
            LIMIT ?;
            """,
            (start_ts, end_ts, limit),
        ).fetchall()
        return [dict(row) for row in rows]

