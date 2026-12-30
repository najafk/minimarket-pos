"""Script pengujian CLI Fase 5: Format Struk Thermal (58mm/80mm), Simulasi Cetak & Backup DB.

Dijalankan dengan Python murni tanpa PySide6 maupun printer USB fisik.
"""

from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import tempfile

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src import database
from src.services import printer_service


def main() -> None:
    store_info = {
        "nama": "MINIMARKET SEJAHTERA",
        "alamat": "Jl. Merdeka No. 45, Bandung",
        "telepon": "Telp: 0812-3456-7890",
        "footer": "Terima kasih sudah berbelanja!\nSelamat datang kembali.",
    }

    trx_tunai = {
        "nomor_struk": "TRX-20261225-9001",
        "created_at": "2026-12-25 14:30:00",
        "user_id": 2,
        "kasir_nama": "Kasir 1",
        "subtotal": 49500.0,
        "diskon": 500.0,
        "total_harga": 49000.0,
        "bayar": 50000.0,
        "kembalian": 1000.0,
        "sisa_utang": 0.0,
        "metode_bayar": "tunai",
        "status_bayar": "lunas",
    }
    items_tunai = [
        {
            "product_id": 1,
            "nama": "Mie Instan Goreng",
            "qty": 10.0,
            "satuan": "pcs",
            "harga_jual_saat_itu": 2700.0,
            "subtotal": 27000.0,
            "is_grosir": True,
        },
        {
            "product_id": 4,
            "nama": "Beras Premium Curah",
            "qty": 1.5,
            "satuan": "kg",
            "harga_jual_saat_itu": 15000.0,
            "subtotal": 22500.0,
            "is_grosir": False,
        },
    ]

    print("=== 1. Uji format_receipt_text() 58mm (32 char) & 80mm (48 char) ===")
    text_58 = printer_service.format_receipt_text(
        trx_tunai, items_tunai, store_info, paper_width=58
    )
    text_80 = printer_service.format_receipt_text(
        trx_tunai, items_tunai, store_info, paper_width=80
    )

    for line in text_58.splitlines():
        assert len(line) <= 32, f"Baris 58mm melebihi 32 karakter ({len(line)}): {line!r}"
    for line in text_80.splitlines():
        assert len(line) <= 48, f"Baris 80mm melebihi 48 karakter ({len(line)}): {line!r}"

    for expected_token in (
        "MINIMARKET SEJAHTERA",
        "TRX-20261225-9001",
        "Kasir 1",
        "[GROSIR]",
        "1.5 kg x 15.000",
        "Subtotal",
        "Diskon",
        "TOTAL",
        "Tunai",
        "Kembalian",
        "Terima kasih",
    ):
        assert expected_token in text_58, f"Token hilang di struk 58mm: {expected_token}"
        assert expected_token in text_80, f"Token hilang di struk 80mm: {expected_token}"

    # Cek format struk Bon (menampilkan Pelanggan, Bayar / DP, dan Sisa Utang)
    trx_bon = {
        "nomor_struk": "TRX-20261225-9002",
        "created_at": "2026-12-25 14:45:00",
        "user_id": 2,
        "kasir_nama": "Kasir 1",
        "customer_nama": "Warung Bu Siti",
        "subtotal": 100000.0,
        "diskon": 0.0,
        "total_harga": 100000.0,
        "bayar": 20000.0,
        "kembalian": 0.0,
        "sisa_utang": 80000.0,
        "metode_bayar": "bon",
        "status_bayar": "sebagian",
    }
    text_bon = printer_service.format_receipt_text(
        trx_bon, [items_tunai[0]], store_info, paper_width=58
    )
    assert "Warung Bu Siti" in text_bon
    assert "Bon" in text_bon
    assert "Bayar / DP" in text_bon
    assert "Sisa Utang" in text_bon
    assert "80.000" in text_bon
    print("OK - Format struk 58mm, 80mm, Tunai (grosir + curah), dan Bon sesuai.")

    print("=== 2. Uji print_receipt(mode='simulate') & Cetak Ulang ===")
    result_sim = printer_service.print_receipt(
        trx_tunai,
        items_tunai,
        store_info=store_info,
        mode="simulate",
        paper_width=58,
    )
    assert result_sim["success"] is True
    receipt_path = Path(result_sim["file_path"])
    assert receipt_path.exists()
    assert receipt_path.name == "TRX-20261225-9001.txt"
    assert receipt_path.parent.name == "receipts"
    assert receipt_path.read_text(encoding="utf-8") == text_58

    reprint_res = printer_service.reprint_last_receipt()
    assert reprint_res["success"] is True
    assert Path(reprint_res["file_path"]) == receipt_path
    print(f"OK - Struk simulasi tersimpan di: {receipt_path}")

    print("=== 3. Uji print_receipt(mode='usb') Aman Tanpa Crash ===")
    usb_no_id = printer_service.print_receipt(
        trx_tunai, items_tunai, store_info=store_info, mode="usb", paper_width=58
    )
    assert usb_no_id["success"] is False
    usb_missing_lib = printer_service.print_receipt(
        trx_tunai,
        items_tunai,
        store_info=store_info,
        mode="usb",
        paper_width=58,
        usb_vendor_id=0x0416,
        usb_product_id=0x5011,
    )
    assert usb_missing_lib["success"] is False
    assert usb_missing_lib["message"]
    print(f"OK - Mode USB tertangani rapi tanpa crash ({usb_missing_lib['message']}).")

    print("=== 4. Uji database.backup_database() ===")
    with tempfile.TemporaryDirectory() as tmp:
        src_db = Path(tmp) / "source.db"
        bak_db = Path(tmp) / "backups" / "backup_supermarket_20261225_1430.db"
        database.init_db(src_db)
        database.seed_data(src_db)

        saved_path = database.backup_database(bak_db, source_path=src_db)
        assert saved_path.exists() and saved_path.stat().st_size > 0

        with closing(sqlite3.connect(saved_path)) as conn:
            tables = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';"
                ).fetchall()
            }
            user_count = conn.execute("SELECT COUNT(*) FROM users;").fetchone()[0]
        assert len(tables) >= 12
        assert {"users", "products", "transactions", "held_carts", "returns", "return_items"}.issubset(tables)
        assert user_count == 2

        try:
            database.backup_database(src_db, source_path=src_db)
            raise AssertionError("Backup ke file sumber yang sama harus ditolak.")
        except ValueError:
            pass
    print(f"OK - Backup SQLite valid ({len(tables)} tabel + data utuh) dan proteksi path sama aktif.")

    print("\n--- Pratinjau Struk 58mm ---")
    print(text_58.rstrip())
    print("----------------------------")
    print("\nSEMUA PENGUJIAN FASE 5 LULUS TANPA ERROR.")


if __name__ == "__main__":
    main()
