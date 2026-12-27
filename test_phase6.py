"""Script pengujian fitur tambahan: Import Excel/CSV & Notifikasi Suara QRIS."""

from contextlib import closing
from pathlib import Path
import sys
import tempfile
import wave

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src import database
from src.models import product_repo
from src.services import excel_import_service, sound_service


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        test_db = tmp_dir / "test_phase6.db"
        database.init_db(test_db)
        database.seed_data(test_db)

        with closing(database.get_connection(test_db)) as conn:
            admin_id = int(
                conn.execute("SELECT id FROM users WHERE username = 'admin';").fetchone()["id"]
            )

        print("=== 1. Uji Template Excel (.xlsx) & Import Excel (.xlsx) ===")
        tpl_path = tmp_dir / "template_produk.xlsx"
        saved_tpl = excel_import_service.create_import_template(tpl_path)
        assert saved_tpl.exists() and saved_tpl.stat().st_size > 0

        res_xlsx = excel_import_service.import_products_from_file(
            saved_tpl,
            user_id=admin_id,
            on_duplicate="update",
            db_path=test_db,
        )
        assert res_xlsx["inserted"] == 3
        assert res_xlsx["updated"] == 0
        assert res_xlsx["errors"] == []

        kopi = product_repo.get_by_barcode("8991002101122", db_path=test_db)
        assert kopi is not None and kopi["nama"] == "Kopi Kapal Api 65g"
        assert kopi["harga_jual"] == 6500.0 and kopi["stok"] == 48.0
        kopi_tiers = product_repo.get_product_tiers(kopi["id"], db_path=test_db)
        assert [(t["min_qty"], t["harga_satuan"]) for t in kopi_tiers] == [
            (10.0, 6000.0),
            (24.0, 5700.0),
        ]

        telur = product_repo.get_by_barcode("CURAH-TELUR01", db_path=test_db)
        assert telur is not None and telur["is_curah"] == 1 and telur["stok"] == 18.5

        # Uji skip duplikat
        res_skip = excel_import_service.import_products_from_file(
            saved_tpl,
            user_id=admin_id,
            on_duplicate="skip",
            db_path=test_db,
        )
        assert res_skip["skipped"] == 3 and res_skip["inserted"] == 0
        print("OK - Template .xlsx, import produk baru (curah + grosir), & mode skip duplikat lulus.")

        print("=== 2. Uji Import CSV Format Aplikasi Lain (Alias Kolom & Format Rp) ===")
        csv_path = tmp_dir / "ekspor_aplikasi_lain.csv"
        csv_path.write_text(
            "\n".join(
                [
                    "kode_barang;nama_produk;jenis;unit;curah;hpp;harga;qty;min_stok;harga_grosir",
                    "8991002101122;Kopi Kapal Api 65g (Baru);Minuman Sachet;pcs;0;Rp 5.400;Rp 6.800;60;12;10:6200",
                    "SKU-BARU-99;Kecap Manis Botol;Bumbu Dapur;botol;Tidak;12.000;15.000;25;5;",
                    "SKU-ERROR-1;Barang Salah Stok;Umum;pcs;0;1000;2000;2.5;5;",
                ]
            ),
            encoding="utf-8-sig",
        )
        res_csv = excel_import_service.import_products_from_file(
            csv_path,
            user_id=admin_id,
            on_duplicate="update",
            db_path=test_db,
        )
        assert res_csv["inserted"] == 1
        assert res_csv["updated"] == 1
        assert len(res_csv["errors"]) == 1  # baris stok desimal pada produk non-curah ditolak

        kopi_upd = product_repo.get_by_barcode("8991002101122", db_path=test_db)
        assert kopi_upd["harga_beli"] == 5400.0
        assert kopi_upd["harga_jual"] == 6800.0
        assert kopi_upd["stok"] == 60.0

        kecap = product_repo.get_by_barcode("SKU-BARU-99", db_path=test_db)
        assert kecap is not None and kecap["nama_kategori"] == "Bumbu Dapur"
        assert kecap["harga_beli"] == 12000.0 and kecap["harga_jual"] == 15000.0

        # Pastikan stock_movements mencatat import masuk & opname update
        moves = product_repo.list_stock_movements(product_id=kopi_upd["id"], db_path=test_db)
        assert any(m["tipe"] == "masuk" and m["qty"] == 48.0 for m in moves)
        assert any(m["tipe"] == "opname" and m["qty"] == 12.0 for m in moves)
        print("OK - Import CSV delimiter ';', alias kolom, format Rp, kategori otomatis, & update stok lulus.")

        print("=== 3. Uji Notifikasi Suara QRIS (Terbilang ID & Chime WAV) ===")
        assert sound_service.number_to_indonesian_words(0) == "nol"
        assert sound_service.number_to_indonesian_words(1500) == "seribu lima ratus"
        assert (
            sound_service.number_to_indonesian_words(49500)
            == "empat puluh sembilan ribu lima ratus"
        )
        assert (
            sound_service.number_to_indonesian_words(125000)
            == "seratus dua puluh lima ribu"
        )
        assert (
            sound_service.format_qris_announcement(50000)
            == "Pembayaran QRIS masuk sebesar lima puluh ribu rupiah. Terima kasih."
        )

        wav_file = tmp_dir / "qris_chime.wav"
        res_sound = sound_service.play_qris_notification(
            amount=49500,
            mode="simulate",
            chime_path=wav_file,
        )
        assert wav_file.exists() and wav_file.stat().st_size > 1000
        with wave.open(str(wav_file), "rb") as wf:
            assert wf.getnchannels() == 1
            assert wf.getsampwidth() == 2
            assert wf.getframerate() == 22050
            assert wf.getnframes() > 10000
        assert "empat puluh sembilan ribu lima ratus rupiah" in res_sound["announcement"]
        print(f"OK - Chime WAV valid & kalimat suara: {res_sound['announcement']}")

    print("\nSEMUA PENGUJIAN FITUR IMPORT EXCEL & SUARA QRIS LULUS TANPA ERROR.")


if __name__ == "__main__":
    main()
