"""Pengujian menyeluruh end-to-end dari database 100% kosong (simulasi install baru di Windows).

Menguji:
1. Instalasi baru 100% kosong (0 user, 0 kategori, 0 produk, 0 pelanggan, 0 transaksi).
2. Pengaturan Awal (`SetupWizardDialog`) membuat akun Admin pertama & menyimpan `config.json`.
3. Seluruh halaman (`HomeView`, `PosView`, `ProductsView`, `StockView`, `DebtView`,
   `ReportsView`, `SettingsView`) terbuka aman tanpa crash saat database kosong.
4. Tambah produk (satuan + grosir + curah) dengan pencatatan stok awal, hapus produk tak terpakai,
   dan import CSV (termasuk banner judul di baris 1, angka curah `0.250`, dan encoding Windows-1252).
5. Transaksi POS lengkap (Tunai dengan walk-in customer `None`, QRIS, dan Bon dengan pelanggan baru)
   serta cicilan piutang, riwayat nota di `ReportsView`, dan pengelolaan akun Kasir di `SettingsView`.
"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from contextlib import closing
from pathlib import Path
import shutil
import sys

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from PySide6.QtWidgets import QApplication, QMessageBox

from src import database
from src.models import customer_repo, product_repo, report_repo, transaction_repo, user_repo
from src.services import config_service, excel_import_service, printer_service
from src.ui.main_window import MainWindow
from src.ui.products_view import ProductDialog
from src.ui.setup_dialog import SetupWizardDialog

TEST_DIR = ROOT_DIR / "data" / "test_empty_install_env"
TEST_DB = TEST_DIR / "supermarket.db"


def _setup_clean_env() -> None:
    if TEST_DIR.exists():
        shutil.rmtree(TEST_DIR)
    TEST_DIR.mkdir(parents=True, exist_ok=True)
    database.DATA_DIR = TEST_DIR
    database.DB_PATH = TEST_DB
    database.init_db(TEST_DB)


def _write_sample_table_pdf(dest: Path, title: str, rows: list[list[str]]) -> None:
    """Menghasilkan file PDF 1.4 valid berisi tabel bergaris + teks Helvetica (lintas OS)."""

    def _esc(text: str) -> str:
        return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    col_x = [30, 125, 290, 385, 445, 500, 585, 670, 745]
    top_y = 500
    row_h = 26
    bottom_y = top_y - row_h * len(rows)

    cmds: list[str] = [
        f"BT /F1 13 Tf 30 535 Td ({_esc(title)}) Tj ET",
        "0.5 w",
    ]
    # Garis horizontal & vertikal tabel
    for r in range(len(rows) + 1):
        y = top_y - r * row_h
        cmds.append(f"{col_x[0]} {y} m {col_x[-1]} {y} l S")
    for x in col_x:
        cmds.append(f"{x} {top_y} m {x} {bottom_y} l S")
    # Teks isi sel
    for r_idx, row in enumerate(rows):
        y_text = top_y - r_idx * row_h - 17
        for c_idx, val in enumerate(row):
            if val:
                cmds.append(
                    f"BT /F1 9 Tf {col_x[c_idx] + 4} {y_text} Td ({_esc(val)}) Tj ET"
                )

    stream = "\n".join(cmds).encode("latin-1")
    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        (
            b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 792 612] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n"
        ),
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        (
            f"5 0 obj << /Length {len(stream)} >> stream\n".encode("ascii")
            + stream
            + b"\nendstream endobj\n"
        ),
    ]

    buf = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for obj in objects:
        offsets.append(len(buf))
        buf.extend(obj)
    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.extend(
        (
            f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("ascii")
    )
    dest.write_bytes(bytes(buf))


def run_tests() -> None:
    _setup_clean_env()

    # 1. Verifikasi fresh install 100% kosong
    assert database.has_any_user(TEST_DB) is False, "DB baru seharusnya belum memiliki user"
    assert product_repo.list_products(active_only=False, db_path=TEST_DB) == []
    assert product_repo.list_categories(db_path=TEST_DB) == []
    assert customer_repo.list_customers(db_path=TEST_DB) == []
    print("[PASS] 1. Fresh install database 100% kosong (0 user, 0 produk, 0 kategori, 0 pelanggan)")

    app = QApplication.instance() or QApplication([])

    # Nonaktifkan popup QMessageBox blocking selama test otomatis
    orig_info = QMessageBox.information
    orig_warn = QMessageBox.warning
    orig_crit = QMessageBox.critical
    QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)  # type: ignore[assignment]
    QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)  # type: ignore[assignment]
    QMessageBox.critical = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)  # type: ignore[assignment]

    try:
        # 2. Setup Awal Toko & Admin Pertama
        wizard = SetupWizardDialog()
        wizard.store_name_input.setText("Toko Sumber Rejeki")
        wizard.store_address_input.setText("Jl. Merdeka No. 10")
        wizard.store_phone_input.setText("08123456789")
        wizard.admin_name_input.setText("Budi Pemilik")
        wizard.username_input.setText("admin")
        wizard.password_input.setText("rahasia123")
        wizard.confirm_password_input.setText("rahasia123")
        wizard._handle_submit()

        assert wizard.created_user is not None
        assert wizard.created_user["username"] == "admin"
        assert wizard.created_user["role"] == "admin"
        assert database.has_any_user(TEST_DB) is True
        cfg = config_service.load_config()
        assert cfg["store_info"]["nama"] == "Toko Sumber Rejeki"
        # Pastikan tidak ada dummy data yang ikut terisi
        assert product_repo.list_products(active_only=False) == []
        assert customer_repo.list_customers() == []
        print("[PASS] 2. Setup Awal membuat Admin & menyimpan config.json tanpa data dummy")

        # 3. Buka MainWindow di DB kosong & pindah ke semua tab
        win = MainWindow(current_user=wizard.created_user, printer_config=cfg)
        assert win.stack.currentWidget() is win.home_view, "Saat kosong default ke Beranda"
        assert win.home_view.onboarding_banner.isVisible() or not win.home_view.onboarding_banner.isHidden()

        for page_key in ("home", "pos", "products", "stock", "debt", "reports", "settings"):
            win.switch_page(page_key)
        assert win.pos_view.customer_combo.count() == 1
        assert win.pos_view.customer_combo.currentData() is None
        assert win.stock_view is not None and not win.stock_view.submit_btn.isEnabled()
        print("[PASS] 3. Semua 7 halaman (termasuk Pengaturan) aman dibuka pada database 100% kosong")

        # 4. Tambah produk via ProductDialog (dengan tier grosir & stok awal)
        dlg = ProductDialog(product=None, current_user=wizard.created_user)
        dlg.barcode_input.setText("8990001112223")
        dlg.nama_input.setText("Mie Goreng Spesial")
        dlg.harga_beli_spin.setValue(2400)
        dlg.harga_jual_spin.setValue(3000)
        dlg.stok_spin.setValue(50)
        dlg.stok_min_spin.setValue(10)
        dlg._add_tier_row(min_qty=10, harga_satuan=2700)
        dlg._handle_save()

        prods = product_repo.list_products(active_only=True)
        assert len(prods) == 1
        assert len(product_repo.list_stock_movements()) == 1, "Stok awal harus tercatat di mutasi"

        # Tambah produk kedua yang belum terjual lalu hapus permanen
        temp_prod = product_repo.create_product(
            nama="Produk Salah Input",
            barcode="TEMP-01",
            stok=5,
            harga_beli=1000,
            harga_jual=2000,
            initial_stock_user_id=wizard.created_user["id"],
        )
        del_res = product_repo.delete_or_deactivate_product(temp_prod["id"])
        assert del_res["action"] == "deleted"
        assert product_repo.get_product(temp_prod["id"]) is None
        print("[PASS] 4. Tambah produk + stok awal tercatat + hapus produk belum terjual berfungsi")

        # 5. Uji Import CSV dengan banner judul di baris 1, curah 0.250 & 1.500, dan cp1252
        csv_path = TEST_DIR / "ekspor_toko_lain.csv"
        csv_content = (
            "LAPORAN DATA BARANG TOKO LAMA\n"
            "\n"
            "kode_barang;nama_barang;kategori;satuan;is_curah;hpp;harga_jual;stok;grosir\n"
            "CURAH-01;Beras Pulen;Sembako;kg;1;13.000;15.000;1.500;5:14.500\n"
            "CURAH-02;Lada Bubuk;Bumbu;kg;Ya;50.000;65.000;0.250;\n"
        )
        csv_path.write_bytes(csv_content.encode("cp1252"))
        imp = excel_import_service.import_products_from_file(
            csv_path,
            user_id=wizard.created_user["id"],
            on_duplicate="update",
        )
        assert imp["inserted"] == 2 and not imp["errors"], f"Import gagal: {imp}"
        beras = product_repo.get_by_barcode("CURAH-01")
        lada = product_repo.get_by_barcode("CURAH-02")
        assert beras is not None and abs(float(beras["stok"]) - 1.5) < 1e-6
        assert beras["harga_jual"] == 15000.0
        assert lada is not None and abs(float(lada["stok"]) - 0.25) < 1e-6
        print("[PASS] 5. Import CSV (banner baris 1, cp1252, curah 0.250 & 1.500, harga 15.000) lulus")

        # 6. Transaksi POS Tunai (pelanggan umum -> customer_id None) & Bon
        win.switch_page("pos")
        mie = product_repo.get_by_barcode("8990001112223")
        assert mie is not None
        win.pos_view._add_product_to_cart(mie, add_qty=10.0)
        assert win.pos_view._current_grand_total() == 27000.0, "Harga grosir 10 x 2700 harus aktif"
        win.pos_view.bayar_spin.setValue(30000.0)
        win.pos_view._handle_checkout()

        # Setelah terjual, hapus produk harus menonaktifkan (bukan hard-delete)
        deact_res = product_repo.delete_or_deactivate_product(mie["id"])
        assert deact_res["action"] == "deactivated"

        # Buat pelanggan, lalu transaksi Bon dengan beras curah 1.5 kg
        cust = customer_repo.create_customer(
            nama="Warung Bu Ani",
            no_hp="081299998888",
            limit_utang=100000.0,
        )
        win.pos_view.refresh_data()
        assert win.pos_view.customer_combo.currentData() is None, "Default tetap Pelanggan Umum!"
        win.pos_view._add_product_to_cart(beras, add_qty=1.5)
        win.pos_view.btn_bon.setChecked(True)
        win.pos_view._set_payment_method("bon")
        assert win.pos_view.customer_combo.currentData() == cust["id"]
        win.pos_view._handle_checkout()

        # Cek laporan & riwayat transaksi + cetak ulang
        win.switch_page("reports")
        assert win.reports_view is not None
        assert win.reports_view.trx_table.rowCount() == 2
        win.reports_view.trx_table.selectRow(0)
        win.reports_view._handle_reprint_selected()
        assert printer_service.get_last_receipt() is not None
        print("[PASS] 6. POS Tunai (grosir), Bon (curah), soft-delete aman, & Riwayat Nota lulus")

        # 7. Kelola Akun di Pengaturan (buat Kasir, ganti password, login, hapus)
        kasir = user_repo.create_user("Kasir Shift 1", "kasir1", "kasir123", role="kasir")
        assert user_repo.authenticate_user("kasir1", "kasir123") is not None
        user_repo.update_user_password(kasir["id"], "baru456")
        assert user_repo.authenticate_user("kasir1", "baru456") is not None
        user_repo.delete_user(kasir["id"], current_user_id=wizard.created_user["id"])
        assert user_repo.authenticate_user("kasir1", "baru456") is None
        print("[PASS] 7. Pengaturan akun (buat kasir, ganti password, hapus akun aman) lulus")

        # 8. Pengaturan Printer Thermal + Laci Kasir (Print + Buka Laci RJ11)
        win.switch_page("settings")
        assert win.settings_view is not None
        win.settings_view.tabs.setCurrentIndex(1)
        idx_combo = win.settings_view.drawer_mode_combo.findData("print_and_drawer")
        assert idx_combo >= 0
        win.settings_view.drawer_mode_combo.setCurrentIndex(idx_combo)
        win.settings_view._handle_save_config()

        saved_cfg = config_service.load_config()
        assert saved_cfg["drawer_mode"] == "print_and_drawer"
        assert saved_cfg["cash_drawer_pin"] == 2
        assert printer_service.build_cash_drawer_pulse(2) == b"\x1bp\x00\x19\xfa"
        assert printer_service.build_cash_drawer_pulse(5) == b"\x1bp\x01\x19\xfa"

        # Transaksi tunai di mode print_and_drawer harus cetak struk + buka laci sekaligus
        hw_cash = printer_service.execute_checkout_hardware(
            transaction_data={
                "nomor_struk": "TRX-DRAWER-01",
                "created_at": "2026-12-28 08:00:00",
                "kasir_nama": "Budi",
                "subtotal": 10000.0,
                "diskon": 0.0,
                "total_harga": 10000.0,
                "bayar": 10000.0,
                "kembalian": 0.0,
                "sisa_utang": 0.0,
                "metode_bayar": "tunai",
            },
            items=[{"nama": "Item Tes", "qty": 1, "satuan": "pcs", "harga_jual_saat_itu": 10000.0, "subtotal": 10000.0}],
            config=saved_cfg,
        )
        assert hw_cash["success"] is True and hw_cash["drawer_opened"] is True
        assert "Buka Laci Kasir" in Path(hw_cash["file_path"]).read_text(encoding="utf-8")

        # Transaksi QRIS dengan pemicu cash_only mencetak struk tanpa membuka laci
        hw_qris = printer_service.execute_checkout_hardware(
            transaction_data={
                "nomor_struk": "TRX-DRAWER-02",
                "created_at": "2026-12-28 08:01:00",
                "kasir_nama": "Budi",
                "subtotal": 10000.0,
                "diskon": 0.0,
                "total_harga": 10000.0,
                "bayar": 10000.0,
                "kembalian": 0.0,
                "sisa_utang": 0.0,
                "metode_bayar": "qris",
            },
            items=[{"nama": "Item Tes", "qty": 1, "satuan": "pcs", "harga_jual_saat_itu": 10000.0, "subtotal": 10000.0}],
            config=saved_cfg,
        )
        assert hw_qris["success"] is True and hw_qris["drawer_opened"] is False

        # Uji buka laci manual ([F10] Buka Laci)
        win._on_open_cash_drawer()
        assert (TEST_DIR / "receipts" / "cash_drawer_log.txt").exists()
        print("[PASS] 8. Pengaturan Print + Buka Laci Kasir (RJ11 Pin 2/5) & [F10] Buka Laci lulus")

        # 9. Uji Import Langsung dari File PDF Asli (PDF 1.4 murni lintas-OS) & Konversi PDF -> Excel (.xlsx)
        pdf_path = TEST_DIR / "daftar_barang_lama.pdf"
        _write_sample_table_pdf(
            pdf_path,
            title="DAFTAR BARANG TOKO SEBELUMNYA",
            rows=[
                ["Kode Barang", "Nama Barang", "Kategori", "Satuan", "Curah", "Hrg Beli", "Hrg Jual", "Stok"],
                ["PDF-8991", "Kopi Hitam Sachet", "Minuman", "pcs", "0", "Rp 1.500", "Rp 2.000", "40"],
                ["PDF-CURAH1", "Gula Pasir Curah PDF", "Sembako", "kg", "Ya", "Rp 15.000", "Rp 17.500", "12.500"],
                ["", "Total", "", "", "", "", "", "52.5"],
            ],
        )

        pdf_parsed = excel_import_service.parse_excel_or_csv(pdf_path)
        assert len(pdf_parsed["rows"]) == 2, f"Seharusnya 2 baris produk dari PDF, dapat: {pdf_parsed}"
        assert not pdf_parsed["errors"], f"Error parsing PDF: {pdf_parsed['errors']}"

        # Simpan pratinjau hasil baca PDF ke .xlsx & pastikan .xlsx bisa dibaca kembali
        converted_xlsx = TEST_DIR / "hasil_pdf.xlsx"
        excel_import_service.export_parsed_rows_to_excel(pdf_parsed["rows"], converted_xlsx)
        assert converted_xlsx.exists()

        pdf_imp = excel_import_service.import_products_from_file(
            pdf_path,
            user_id=wizard.created_user["id"],
            on_duplicate="update",
        )
        assert pdf_imp["inserted"] == 2
        kopi_pdf = product_repo.get_by_barcode("PDF-8991")
        gula_pdf = product_repo.get_by_barcode("PDF-CURAH1")
        assert kopi_pdf is not None and kopi_pdf["harga_jual"] == 2000.0 and kopi_pdf["stok"] == 40.0
        assert gula_pdf is not None and abs(float(gula_pdf["stok"]) - 12.5) < 1e-6 and int(gula_pdf["is_curah"]) == 1
        print("[PASS] 9. Import langsung dari file PDF (tabel + curah + skip baris Total) & ekspor ke .xlsx lulus")

        # 10. Stress Test 10.000 Barang: Bulk Import O(N), Paginasi Master Barang, Stok, POS, & Background Thread
        import time
        from src.ui.pos_dialogs import SearchProductDialog
        from src.ui.products_view import ImportExcelDialog

        t0 = time.perf_counter()
        bulk_rows = [
            {
                "row_number": i + 2,
                "barcode": f"STRESS-{i:06d}",
                "nama": f"Produk Stress Test {i:05d}",
                "kategori": f"Kategori {i % 10}",
                "satuan": "pcs",
                "is_curah": 0,
                "harga_beli": 5000.0,
                "harga_jual": 6500.0,
                "stok": float(i % 20),
                "stok_minimum": 5.0,
                "tiers": [(10.0, 6000.0)] if i % 5 == 0 else [],
            }
            for i in range(10_000)
        ]
        bulk_res = excel_import_service.import_parsed_rows(
            parsed={"rows": bulk_rows, "errors": [], "detected_columns": ["barcode", "nama"]},
            user_id=wizard.created_user["id"],
            on_duplicate="update",
            source_name="stress_10k.csv",
        )
        t_import = time.perf_counter() - t0
        assert bulk_res["inserted"] == 10_000, f"Harusnya 10.000 inserted, dapat {bulk_res}"

        # Uji render semua tab pada 10.000+ produk (harus instan, tidak Not Responding)
        t_ui = time.perf_counter()
        win.switch_page("products")
        assert win.products_view.table.rowCount() == 100, "Paginasi default harus 100 baris/halaman"
        assert win.products_view._total_count >= 10_000
        assert win.products_view._total_pages >= 100
        win.products_view._go_next_page()
        assert win.products_view._current_page == 2
        win.products_view.search_input.setText("STRESS-009876")
        win.products_view._on_filter_changed()
        assert win.products_view.table.rowCount() == 1
        win.products_view.search_input.clear()
        win.products_view._on_filter_changed()

        win.switch_page("home")
        win.switch_page("stock")
        assert win.stock_view is not None
        assert win.stock_view.product_combo.count() <= 201
        assert win.stock_view.low_stock_table.rowCount() <= 200
        win.switch_page("pos")

        search_dlg = SearchProductDialog(initial_keyword="STRESS-005555")
        assert search_dlg.table.rowCount() == 1
        search_dlg.close()
        t_ui_elapsed = time.perf_counter() - t_ui
        assert t_ui_elapsed < 10.0, f"Render UI 10.000 produk terlalu lambat: {t_ui_elapsed:.2f}s"

        # Uji ImportExcelDialog dengan background worker QThread (selesai bersih tanpa hang/crash)
        imp_dlg = ImportExcelDialog(current_user=wizard.created_user)
        imp_dlg.load_file_preview(pdf_path, synchronous=False)
        deadline = time.perf_counter() + 10.0
        while imp_dlg._worker is not None and time.perf_counter() < deadline:
            app.processEvents()
            time.sleep(0.02)
        assert len(imp_dlg._parsed_rows) == 2, "Background worker PDF harus selesai memuat 2 baris"
        imp_dlg.close()

        print(
            f"[PASS] 10. Stress Test 10.000 produk lulus! "
            f"(Import 10k: {t_import:.2f}s, Render semua tab + cari: {t_ui_elapsed:.2f}s)"
        )

        # 11. Uji v1.5.1: Tahan Nota (Hold/Recall F4/F5), Retur Sebagian (Stok & Kas/Utang), & Void Nota
        from datetime import date
        from src.models import hold_repo
        from src.ui.return_dialogs import ReturnItemsDialog, VoidTransactionDialog

        kopi_now = product_repo.get_by_barcode("PDF-8991")
        assert kopi_now is not None
        stok_kopi_awal = float(kopi_now["stok"])

        # A. Hold & Recall Cart di PosView
        win.switch_page("pos")
        win.pos_view._add_product_to_cart(kopi_now, add_qty=3.0)
        assert len(win.pos_view._cart) == 1
        saved_hold = hold_repo.hold_cart(
            user_id=wizard.created_user["id"],
            items=win.pos_view._cart,
            diskon=500.0,
            catatan="Ibu Baju Merah",
        )
        win.pos_view._reset_cart()
        win.pos_view._update_hold_badge()
        assert hold_repo.count_held_carts() == 1
        assert "(1)" in win.pos_view.recall_btn.text()

        # Recall kembali ke keranjang -> item & diskon kembali, hold terhapus
        assert win.pos_view._restore_held_cart(saved_hold) is True
        assert len(win.pos_view._cart) == 1
        assert float(win.pos_view._cart[0]["qty"]) == 3.0
        assert float(win.pos_view.diskon_spin.value()) == 500.0
        assert hold_repo.count_held_carts() == 0
        win.pos_view._reset_cart()

        # B. Transaksi Tunai -> Retur Sebagian (2 dari 5 pcs) -> cek stok kembali & laporan omzet bersih
        today_str = date.today().isoformat()
        summary_before = report_repo.get_sales_summary(today_str, today_str)

        trx_ret_src = transaction_repo.create_transaction(
            user_id=wizard.created_user["id"],
            items=[{"product_id": kopi_now["id"], "qty": 5.0}],
            metode_bayar="tunai",
            bayar=10000.0,
        )
        assert float(product_repo.get_product(kopi_now["id"])["stok"]) == stok_kopi_awal - 5.0

        ret_res = transaction_repo.create_return(
            transaction_id=trx_ret_src["id"],
            items_to_return=[
                {"transaction_item_id": trx_ret_src["items"][0]["id"], "qty": 2.0}
            ],
            alasan="Kemasan sobek 2 pcs",
            user_id=wizard.created_user["id"],
            authorized_by=wizard.created_user["id"],
        )
        assert ret_res["total_refund"] == 4000.0 and ret_res["refund_tunai"] == 4000.0
        assert float(product_repo.get_product(kopi_now["id"])["stok"]) == stok_kopi_awal - 3.0

        # C. Transaksi Bon -> Void Penuh -> cek stok utuh kembali & utang pelanggan berkurang kembali
        cust_before = customer_repo.get_customer(cust["id"])
        assert cust_before is not None
        utang_awal = float(cust_before["total_utang"])

        trx_void_src = transaction_repo.create_transaction(
            user_id=wizard.created_user["id"],
            items=[{"product_id": kopi_now["id"], "qty": 4.0}],
            metode_bayar="bon",
            bayar=0.0,
            customer_id=cust["id"],
        )
        assert float(customer_repo.get_customer(cust["id"])["total_utang"]) == round(utang_awal + 8000.0, 2)

        void_res = transaction_repo.void_transaction(
            transaction_id=trx_void_src["id"],
            alasan="Salah scan kasir",
            user_id=wizard.created_user["id"],
            authorized_by=wizard.created_user["id"],
        )
        assert void_res["potong_utang"] == 8000.0 and void_res["refund_tunai"] == 0.0
        assert float(product_repo.get_product(kopi_now["id"])["stok"]) == stok_kopi_awal - 3.0
        assert float(customer_repo.get_customer(cust["id"])["total_utang"]) == utang_awal

        # Verifikasi laporan bersih: hanya +3 pcs (Rp 6.000) yang masuk omzet bersih, void=1, retur=4000
        summary_after = report_repo.get_sales_summary(today_str, today_str)
        assert round(summary_after["total_omzet"] - summary_before["total_omzet"], 2) == 6000.0
        assert summary_after["total_void"] == 1
        assert summary_after["total_retur"] == 4000.0

        # Verifikasi dialog UI Retur/Void & Tab Riwayat Retur di ReportsView terbuka mulus
        win.switch_page("reports")
        assert win.reports_view is not None
        assert win.reports_view.returns_table.rowCount() >= 2
        ret_dlg = ReturnItemsDialog(trx_ret_src["id"], wizard.created_user, wizard.created_user["id"])
        ret_dlg.close()
        void_dlg = VoidTransactionDialog(trx_ret_src["id"], wizard.created_user, wizard.created_user["id"])
        void_dlg.close()
        print("[PASS] 11. Hold/Recall Nota (F4/F5), Retur Sebagian, Void Nota (stok & utang akurat), & Laporan v1.5.1 lulus")

        # 12. Uji v1.5.2: Shift Kasir (Buka Shift, Kas Masuk/Keluar/Setor, Transaksi, Tutup Laci, & X/Z Report)
        from src.models import shift_repo

        win.switch_page("shift")
        assert win.shift_view.shift_stack.currentIndex() == 0, "Awalnya belum ada shift aktif"

        # Buka shift dengan modal awal Rp 200.000
        opened_sh = shift_repo.open_shift(
            user_id=wizard.created_user["id"],
            modal_awal=200_000.0,
            catatan="Shift Pagi",
        )
        assert opened_sh["status"] == "open"
        assert opened_sh["ekspektasi_tunai"] == 200_000.0

        # Catat kas masuk (+25.000), kas keluar (-15.000), setor (-50.000)
        shift_repo.add_cash_movement(opened_sh["id"], "masuk", 25_000.0, "Tambah uang receh", wizard.created_user["id"])
        shift_repo.add_cash_movement(opened_sh["id"], "keluar", 15_000.0, "Beli kantong plastik", wizard.created_user["id"])
        shift_repo.add_cash_movement(opened_sh["id"], "setor", 50_000.0, "Setor ke brankas pemilik", wizard.created_user["id"])

        # Transaksi tunai (+10.000) & QRIS (+6.000) di dalam shift
        transaction_repo.create_transaction(
            user_id=wizard.created_user["id"],
            items=[{"product_id": kopi_now["id"], "qty": 5.0}],
            metode_bayar="tunai",
            bayar=10_000.0,
        )
        transaction_repo.create_transaction(
            user_id=wizard.created_user["id"],
            items=[{"product_id": kopi_now["id"], "qty": 3.0}],
            metode_bayar="qris",
            bayar=6_000.0,
        )

        # Ekspektasi laci: 200.000 (modal) + 10.000 (tunai) + 25.000 (masuk) - 15.000 (keluar) - 50.000 (setor) = 170.000
        live_sh = shift_repo.calculate_shift_summary(opened_sh["id"])
        assert live_sh["total_tunai_sistem"] == 10_000.0
        assert live_sh["total_qris_sistem"] == 6_000.0
        assert live_sh["ekspektasi_tunai"] == 170_000.0

        # Refresh ShiftView & PosView badge
        win.shift_view.refresh_data()
        assert win.shift_view.shift_stack.currentIndex() == 1
        win.pos_view._update_shift_badge()
        assert opened_sh["kode_shift"] in win.pos_view.shift_status_btn.text()

        # Cetak X-Report (simulasi)
        x_res = printer_service.print_shift_report(live_sh, config=saved_cfg, report_type="X-REPORT (SHIFT AKTIF)")
        assert x_res["success"] is True and Path(x_res["file_path"]).exists()

        # Tutup shift dengan uang fisik Rp 168.000 -> selisih -2.000 (KURANG)
        closed_sh = shift_repo.close_shift(opened_sh["id"], uang_fisik_akhir=168_000.0, catatan="Tutup shift pagi")
        assert closed_sh["status"] == "closed"
        assert closed_sh["selisih"] == -2_000.0

        z_res = printer_service.print_shift_report(closed_sh, config=saved_cfg, report_type="Z-REPORT (TUTUP SHIFT)")
        assert z_res["success"] is True and "SELISIH (KURANG)" in Path(z_res["file_path"]).read_text(encoding="utf-8")

        win.shift_view.refresh_data()
        assert win.shift_view.shift_stack.currentIndex() == 0
        assert win.shift_view.history_table.rowCount() == 1
        print("[PASS] 12. Shift Kasir (Buka, Kas Masuk/Keluar/Setor, Rekonsiliasi Laci, Tutup, & X/Z Report v1.5.2) lulus")

        # 13. Uji v1.5.3: Multi-Satuan (Pcs / Pack / Dus) & Konversi Stok Otomatis
        mie_multi = product_repo.create_product(
            nama="Mie Goreng Multi Satuan",
            barcode="MIE-PCS-01",
            satuan="pcs",
            is_curah=0,
            harga_beli=2500.0,
            harga_jual=3200.0,
            stok=100.0,
            stok_minimum=10.0,
        )
        saved_units = product_repo.set_product_units(
            mie_multi["id"],
            [
                {"nama_satuan": "pack", "konversi": 10, "barcode": "MIE-PACK-01", "harga_jual": 30000.0},
                {"nama_satuan": "dus", "konversi": 40, "barcode": "MIE-DUS-01", "harga_jual": 112000.0},
            ],
        )
        assert len(saved_units) == 2

        # Scan barcode dus -> otomatis deteksi matched_unit = dus (konversi 40)
        scanned_dus = product_repo.get_by_barcode("MIE-DUS-01")
        assert scanned_dus is not None and scanned_dus["id"] == mie_multi["id"]
        assert scanned_dus["matched_unit"] is not None
        assert scanned_dus["matched_unit"]["nama_satuan"] == "dus"
        dus_unit_id = scanned_dus["matched_unit"]["id"]

        # Validasi barcode bentrok antar produk & satuan ditolak
        try:
            product_repo.create_product(nama="Produk Bentrok", barcode="MIE-DUS-01", satuan="pcs")
            raise AssertionError("Seharusnya gagal jika barcode produk bentrok dengan barcode satuan!")
        except ValueError:
            pass

        # POS: Scan 1 dus (Rp 112.000) + 3 pcs (Rp 9.600) dalam 1 keranjang = Rp 121.600 & potong 43 pcs
        win.switch_page("pos")
        win.pos_view._reset_cart()
        win.pos_view.barcode_input.setText("MIE-DUS-01")
        win.pos_view._handle_barcode_enter()
        win.pos_view.barcode_input.setText("MIE-PCS-01")
        win.pos_view.quick_qty_spin.setValue(3.0)
        win.pos_view._handle_barcode_enter()
        assert len(win.pos_view._cart) == 2
        assert win.pos_view._current_subtotal() == 121_600.0

        # Hold & Recall keranjang multi-satuan -> unit_id & subtotal tetap utuh
        multi_hold = hold_repo.hold_cart(
            user_id=wizard.created_user["id"],
            items=win.pos_view._cart,
            catatan="Warung Bu Siti",
        )
        win.pos_view._reset_cart()
        assert win.pos_view._restore_held_cart(multi_hold) is True
        assert len(win.pos_view._cart) == 2
        assert win.pos_view._cart[0]["unit_id"] == dus_unit_id
        assert win.pos_view._current_subtotal() == 121_600.0

        # Checkout multi-satuan via create_transaction & cek stok + laba kotor + struk 58mm
        summary_pre_multi = report_repo.get_sales_summary(today_str, today_str)
        trx_multi = transaction_repo.create_transaction(
            user_id=wizard.created_user["id"],
            items=[
                {"product_id": mie_multi["id"], "qty": 1.0, "unit_id": dus_unit_id},
                {"product_id": mie_multi["id"], "qty": 3.0},
            ],
            metode_bayar="tunai",
            bayar=150_000.0,
        )
        assert trx_multi["total_harga"] == 121_600.0
        assert trx_multi["kembalian"] == 28_400.0
        # Stok: 100 - 40 - 3 = 57 pcs
        assert float(product_repo.get_product(mie_multi["id"])["stok"]) == 57.0
        # Laba kotor transaksi ini: 121.600 - (43 * 2.500 = 107.500) = 14.100
        summary_post_multi = report_repo.get_sales_summary(today_str, today_str)
        assert round(summary_post_multi["total_omzet"] - summary_pre_multi["total_omzet"], 2) == 121_600.0
        assert round(summary_post_multi["estimasi_laba_kotor"] - summary_pre_multi["estimasi_laba_kotor"], 2) == 14_100.0

        # Struk harus mencetak "1 dus x 112.000" dan "3 pcs x 3.200"
        multi_receipt = printer_service.format_receipt_text(trx_multi, trx_multi["items"], paper_width=58)
        assert "1 dus x 112.000" in multi_receipt, f"Format struk dus tidak sesuai:\n{multi_receipt}"
        assert "3 pcs x 3.200" in multi_receipt, f"Format struk pcs tidak sesuai:\n{multi_receipt}"

        # StockView: Restok 2 dus (×40 = +80 pcs) dengan HPP baru Rp 96.000/dus -> HPP dasar Rp 2.400/pcs
        win.switch_page("stock")
        win.stock_view.barcode_input.setText("MIE-DUS-01")
        win.stock_view._handle_barcode_lookup()
        uid_sel, conv_sel, uname_sel = win.stock_view._current_unit_info()
        assert uid_sel == dus_unit_id and conv_sel == 40.0 and uname_sel == "dus"
        win.stock_view.qty_spin.setValue(2.0)
        win.stock_view.update_hpp_cb.setChecked(True)
        win.stock_view.new_hpp_spin.setValue(96_000.0)
        win.stock_view.keterangan_input.setText("Restok Agen Mie")
        win.stock_view._handle_submit()
        mie_after_restock = product_repo.get_product(mie_multi["id"])
        assert float(mie_after_restock["stok"]) == 137.0  # 57 + 80
        assert float(mie_after_restock["harga_beli"]) == 2400.0  # 96.000 / 40

        win.pos_view._reset_cart()
        print("[PASS] 13. Multi-Satuan (Pcs/Pack/Dus, Scan Barcode Dus, Hold/Recall, Struk, Laba, & Restok HPP v1.5.3) lulus")

        # 14. Uji v1.5.4: Generator Barcode EAN-13 / Code128 & Cetak Label Harga Rak (PDF 300 DPI)
        from src.services import barcode_service, label_render_service
        from src.ui.label_print_dialog import LabelPrintDialog

        # A. Validasi checksum EAN-13 (standar GS1) & encoder vektor EAN-13 (95 modul) + Code128-B
        assert barcode_service.compute_ean13_check_digit("899600160026") == "9"
        assert barcode_service.is_valid_ean13("8996001600269") is True
        assert barcode_service.is_valid_ean13("8996001600260") is False

        fmt_ean, bits_ean = barcode_service.encode_barcode_bars("8996001600269")
        assert fmt_ean == "EAN13" and len(bits_ean) == 95
        assert bits_ean.startswith("101") and bits_ean.endswith("101")

        fmt_128, bits_128 = barcode_service.encode_barcode_bars("MIE-DUS-01")
        assert fmt_128 == "CODE128"
        # Start(11) + 10 chars(110) + Checksum(11) + Stop(13) = 145 modul
        assert len(bits_128) == (len("MIE-DUS-01") + 2) * 11 + 13

        # B. Auto-generate barcode unik untuk barang warung tanpa barcode pabrik
        kerupuk = product_repo.create_product(
            nama="Kerupuk Kampung Lokal",
            barcode=None,
            satuan="bks",
            harga_beli=1500.0,
            harga_jual=2500.0,
            stok=30.0,
        )
        assert kerupuk["barcode"] is None
        gen_res = barcode_service.generate_missing_barcodes(product_ids=[kerupuk["id"]])
        assert gen_res["updated_count"] == 1
        kerupuk_updated = product_repo.get_product(kerupuk["id"])
        assert kerupuk_updated is not None and barcode_service.is_valid_ean13(kerupuk_updated["barcode"])
        assert kerupuk_updated["barcode"].startswith("200")
        assert product_repo.get_by_barcode(kerupuk_updated["barcode"])["id"] == kerupuk["id"]

        # C. LabelPrintDialog: antrean multi-barang + multi-satuan, pratinjau Pixmap, & ekspor PDF A4 + Roll 58mm
        lbl_dlg = LabelPrintDialog(initial_products=[mie_multi, kerupuk_updated], is_admin=True)
        assert len(lbl_dlg._queue) == 2
        assert lbl_dlg.preview_img_label.pixmap() is not None and not lbl_dlg.preview_img_label.pixmap().isNull()

        # Tambahkan juga label versi satuan 'dus' untuk mie_multi (13 salinan + 12 salinan = 25 label -> 2 halaman A4 3x8)
        lbl_dlg.add_product_to_queue(mie_multi, copies=13, unit_id=dus_unit_id)
        lbl_dlg._queue[0]["copies"] = 12
        expanded_a4 = label_render_service.expand_label_queue(lbl_dlg._queue)
        assert len(expanded_a4) == 26

        pdf_a4_path = TEST_DIR / "label_rak_a4.pdf"
        res_a4 = label_render_service.export_labels_to_pdf(
            expanded_items=expanded_a4,
            output_path=pdf_a4_path,
            preset_key="a4_3x8",
            options=lbl_dlg._current_options(),
        )
        assert res_a4["total_labels"] == 26 and res_a4["total_pages"] == 2
        assert pdf_a4_path.exists() and pdf_a4_path.read_bytes().startswith(b"%PDF-")
        assert pdf_a4_path.stat().st_size > 3000

        # Ekspor mode Thermal Roll 58mm (Mode Hemat Tinta B&W)
        pdf_roll_path = TEST_DIR / "label_roll_58.pdf"
        res_roll = label_render_service.export_labels_to_pdf(
            expanded_items=expanded_a4[:3],
            output_path=pdf_roll_path,
            preset_key="roll_58",
            options={**lbl_dlg._current_options(), "bw_mode": True},
        )
        assert res_roll["total_labels"] == 3 and res_roll["total_pages"] == 3
        assert pdf_roll_path.exists() and pdf_roll_path.read_bytes().startswith(b"%PDF-")

        lbl_dlg.close()
        print("[PASS] 14. Generator Barcode EAN-13/Code128 & Cetak Label Harga Rak PDF A4/58mm (v1.5.4) lulus")

        # 15. Uji v1.5.5: Master Supplier, Pembelian Kulakan Multi-Satuan (Moving Average HPP), & Utang Tempo
        from datetime import timedelta
        from src.models import audit_repo, inventory_repo, promo_repo, purchase_repo
        from src.services import backup_service, report_export_service
        from src.ui.command_palette import CommandPaletteDialog
        from src.ui.promo_dialog import PromoManagerDialog
        from src.ui.toast import ToastNotification

        sup = purchase_repo.create_supplier(
            nama="PT Sumber Makmur Sembako",
            sales_nama="Pak Budi",
            no_hp="081234567890",
            alamat="Jl. Raya Gudang No. 12",
        )
        assert sup["total_utang"] == 0.0

        # Mie saat ini stok=137 pcs, HPP=2.400/pcs -> kulakan 1 dus (40 pcs) @ Rp 120.000 (= Rp 3.000/pcs)
        # Moving Average HPP = (137*2400 + 40*3000) / 177 = 448.800 / 177 = 2535.59
        po = purchase_repo.create_purchase(
            supplier_id=sup["id"],
            user_id=wizard.created_user["id"],
            items=[
                {
                    "product_id": mie_multi["id"],
                    "qty": 1.0,
                    "harga_beli": 120_000.0,
                    "unit_id": dus_unit_id,
                }
            ],
            metode_bayar="tempo",
            bayar=20_000.0,
            jatuh_tempo=(date.today() + timedelta(days=14)).isoformat(),
            hpp_mode="moving_average",
            catatan="Kulakan mingguan",
        )
        assert po["total_harga"] == 120_000.0
        assert po["sisa_utang"] == 100_000.0
        assert po["status_bayar"] == "sebagian"

        mie_after_po = product_repo.get_product(mie_multi["id"])
        assert float(mie_after_po["stok"]) == 177.0
        assert abs(float(mie_after_po["harga_beli"]) - 2535.59) < 0.05
        assert float(purchase_repo.get_supplier(sup["id"])["total_utang"]) == 100_000.0

        # Lunasi utang supplier
        pay_sup = purchase_repo.record_supplier_payment(
            supplier_id=sup["id"],
            purchase_id=po["id"],
            jumlah_bayar=100_000.0,
            user_id=wizard.created_user["id"],
            catatan="Transfer BCA lunas",
        )
        assert pay_sup["sisa_utang_supplier"] == 0.0
        assert purchase_repo.get_purchase_detail(po["id"])["status_bayar"] == "lunas"
        assert float(purchase_repo.get_supplier(sup["id"])["total_utang"]) == 0.0

        win.switch_page("purchase")
        assert win.purchase_view is not None
        assert win.purchase_view.po_history_table.rowCount() >= 1
        assert win.purchase_view.sup_table.rowCount() >= 1
        print("[PASS] 15. Pembelian (Kulakan Multi-Satuan, Moving Average HPP, Utang Supplier & Pelunasan v1.5.5) lulus")

        # 16. Uji v1.5.6: Tracking Expired Date & Stok Opname Cepat Massal
        exp_near = (date.today() + timedelta(days=5)).isoformat()
        exp_med = (date.today() + timedelta(days=25)).isoformat()
        b1 = inventory_repo.add_product_batch(
            product_id=mie_multi["id"], expired_date=exp_near, qty=10.0, batch_code="BATCH-A"
        )
        b2 = inventory_repo.add_product_batch(
            product_id=kerupuk_updated["id"], expired_date=exp_med, qty=15.0, batch_code="BATCH-B"
        )
        assert b1["id"] > 0 and b2["id"] > 0

        exp_sum = inventory_repo.get_expiring_summary(days=30)
        assert exp_sum["critical_7d"] >= 1 and exp_sum["total_alert"] >= 2
        exp_list = inventory_repo.list_expiring_batches(within_days=30)
        assert len(exp_list) >= 2

        # Stok Opname massal: kerupuk fisik 28 (sistem 30 -> selisih -2, HPP 1.500 -> selisih -3.000)
        op_res = inventory_repo.apply_stock_opname(
            opname_items=[{"product_id": kerupuk_updated["id"], "stok_fisik": 28.0}],
            user_id=wizard.created_user["id"],
            catatan="Opname Akhir Bulan",
        )
        assert op_res["adjusted_count"] == 1
        assert op_res["details"][0]["selisih_qty"] == -2.0
        assert op_res["total_selisih_nilai"] == -3000.0
        assert float(product_repo.get_product(kerupuk_updated["id"])["stok"]) == 28.0

        win.switch_page("stock")
        assert win.stock_view.expired_table.rowCount() >= 2
        print("[PASS] 16. Tracking Expired Date & Stok Opname Cepat Massal (v1.5.6) lulus")

        # 17. Uji v1.5.7: Promo Periode (Diskon % + Bundling Beli 2 Gratis 1), Poin Member, & Ekspor Excel/PDF
        p_pct = promo_repo.create_promo(
            nama="Diskon Kerupuk 10%",
            tipe="percent",
            start_date=(date.today() - timedelta(days=1)).isoformat(),
            end_date=(date.today() + timedelta(days=7)).isoformat(),
            product_id=kerupuk_updated["id"],
            min_qty=2.0,
            discount_value=10.0,
        )
        p_bnd = promo_repo.create_promo(
            nama="Kopi Beli 2 Gratis 1",
            tipe="bundle",
            start_date=(date.today() - timedelta(days=1)).isoformat(),
            end_date=(date.today() + timedelta(days=7)).isoformat(),
            product_id=kopi_now["id"],
            min_qty=2.0,
            free_qty=1.0,
        )
        assert p_pct["id"] > 0 and p_bnd["id"] > 0

        promo_eval = promo_repo.evaluate_cart_promos(
            [
                {"product_id": kerupuk_updated["id"], "qty": 4.0, "harga_satuan": 2500.0, "subtotal": 10000.0},
                {"product_id": kopi_now["id"], "qty": 3.0, "harga_satuan": 2000.0, "subtotal": 6000.0},
            ]
        )
        # Kerupuk: 10% x 10.000 = 1.000; Kopi Beli 2 Gratis 1 dari 3 pcs -> 1 gratis = 2.000 -> total 3.000
        assert promo_eval["total_promo_discount"] == 3000.0
        assert len(promo_eval["applied_promos"]) == 2

        # Poin Member: Belanja Rp 50.000 -> dapat 5 poin -> transaksi berikutnya tukar 5 poin = diskon Rp 500
        trx_poin_1 = transaction_repo.create_transaction(
            user_id=wizard.created_user["id"],
            items=[{"product_id": kerupuk_updated["id"], "qty": 20.0}],  # 20 x 2500 = 50.000
            metode_bayar="tunai",
            bayar=50_000.0,
            customer_id=cust["id"],
            poin_enabled=True,
            poin_rupiah_per_poin=10_000.0,
            poin_nilai_per_poin=100.0,
        )
        assert trx_poin_1["poin_earned"] == 5
        assert int(customer_repo.get_customer(cust["id"])["poin"]) >= 5

        trx_poin_2 = transaction_repo.create_transaction(
            user_id=wizard.created_user["id"],
            items=[{"product_id": kopi_now["id"], "qty": 2.0}],  # 4.000 - 500 poin = 3.500
            metode_bayar="tunai",
            bayar=5_000.0,
            customer_id=cust["id"],
            poin_redeemed=5,
            poin_enabled=True,
            poin_rupiah_per_poin=10_000.0,
            poin_nilai_per_poin=100.0,
        )
        assert trx_poin_2["poin_redeemed"] == 5
        assert trx_poin_2["poin_discount"] == 500.0
        assert trx_poin_2["total_harga"] == 3500.0
        assert trx_poin_2["kembalian"] == 1500.0

        # Ekspor Laporan Excel (.xlsx 4 sheet) & PDF A4 300 DPI
        xlsx_path = TEST_DIR / "laporan_penjualan_v160.xlsx"
        pdf_rep_path = TEST_DIR / "laporan_penjualan_v160.pdf"
        report_export_service.export_sales_report_excel(today_str, today_str, xlsx_path)
        report_export_service.export_sales_report_pdf(today_str, today_str, pdf_rep_path)
        assert xlsx_path.exists() and xlsx_path.stat().st_size > 3000
        assert pdf_rep_path.exists() and pdf_rep_path.read_bytes().startswith(b"%PDF-")

        promo_dlg = PromoManagerDialog()
        assert promo_dlg.table.rowCount() >= 2
        promo_dlg.close()
        print("[PASS] 17. Promo Otomatis (% & Bundling), Poin Member (Earn & Redeem), & Ekspor Laporan Excel/PDF (v1.5.7) lulus")

        # 18. Uji v1.5.8–v1.6.0: Split Payment, Barcode Timbangan, Dual Monitor, Auto-Backup, Audit Log, 3 Tema, Grafik, & Ctrl+K
        # A. Barcode timbangan digital (prefix 21, PLU 00123, berat 01250 = 1.250 kg)
        scale_base = "210012301250"
        scale_code = scale_base + barcode_service.compute_ean13_check_digit(scale_base)
        parsed_scale = barcode_service.parse_scale_barcode(scale_code)
        assert parsed_scale is not None
        assert parsed_scale["plu"] == "00123"
        assert abs(parsed_scale["weight_kg"] - 1.250) < 1e-6

        # B. Split Payment (Tunai Rp 20.000 + QRIS Rp 12.000 = Rp 32.000) & cek rekonsiliasi Shift + Struk
        sh_split = shift_repo.open_shift(user_id=wizard.created_user["id"], modal_awal=100_000.0)
        trx_split = transaction_repo.create_transaction(
            user_id=wizard.created_user["id"],
            items=[{"product_id": mie_multi["id"], "qty": 10.0}],  # 10 x 3200 = 32.000
            metode_bayar="tunai",
            split_payments=[
                {"metode": "tunai", "jumlah": 20_000.0},
                {"metode": "qris", "jumlah": 12_000.0},
            ],
        )
        assert trx_split["is_split"] == 1
        assert len(trx_split["payments"]) == 2
        assert printer_service.should_open_drawer_for_transaction(
            trx_split, drawer_mode="print_and_drawer", trigger="cash_only"
        ) is True

        split_receipt = printer_service.format_receipt_text(trx_split, trx_split["items"], paper_width=58)
        assert "SPLIT (GABUNGAN)" in split_receipt
        assert "Tunai" in split_receipt and "QRIS" in split_receipt

        sh_split_summary = shift_repo.calculate_shift_summary(sh_split["id"])
        assert sh_split_summary["total_tunai_sistem"] == 20_000.0
        assert sh_split_summary["total_qris_sistem"] == 12_000.0
        shift_repo.close_shift(sh_split["id"], uang_fisik_akhir=120_000.0)

        # C. Auto-Backup & Rotasi Otomatis (keep=2)
        bkp_dir = TEST_DIR / "auto_backups"
        bkp_cfg = {"auto_backup_enabled": True, "auto_backup_dir": str(bkp_dir), "auto_backup_keep": 2}
        for _ in range(3):
            bkp_res = backup_service.run_auto_backup(bkp_cfg, force=True)
            assert bkp_res["skipped"] is False
        assert len(list(bkp_dir.glob("auto_backup_*.db"))) == 2

        # D. Audit Log Keamanan
        log_id = audit_repo.log_action(
            aksi="TEST_AUDIT",
            entitas="system",
            detail="Verifikasi audit log v1.5.9",
            user=wizard.created_user,
        )
        assert log_id is not None and log_id > 0
        logs = audit_repo.list_audit_logs(limit=20)
        assert any(l["aksi"] == "TEST_AUDIT" for l in logs)

        # E. UI v1.6.0: 3 Tema, Touch Mode, Grafik Dashboard Offline, Layar Pembeli, Toast, & Ctrl+K Palette
        win.show()
        win.switch_page("home")
        for theme_key in ("clean_retail", "dark_pos", "classic_pro", "clean_retail"):
            win.apply_theme(theme_key, save=False)
            app.processEvents()
        win.switch_page("pos")
        win.btn_touch_mode.setChecked(True)
        win._toggle_touch_mode(True)
        app.processEvents()
        assert win.pos_view.touch_numpad_frame.isVisible() is True

        win.btn_customer_display.setChecked(True)
        win._toggle_customer_display(True)
        assert win.customer_display is not None and win.customer_display.isVisible()
        win.customer_display.update_cart(
            items=[{"nama": "Mie Goreng", "qty": 2, "satuan": "pcs", "is_curah": 0, "harga_satuan": 3200, "subtotal": 6400}],
            grand_total=6400.0,
            metode_bayar="qris",
        )
        assert "6.400" in win.customer_display.grand_total_label.text()
        win.customer_display.show_thank_you(trx_split)
        win.customer_display.close()

        toast = ToastNotification.show_message(win, "Uji Toast v1.6.0 OK", kind="success", duration_ms=100)
        assert toast.isVisible()

        palette = CommandPaletteDialog(is_admin=True)
        palette.search_input.setText("dark")
        assert palette.list_widget.count() >= 1
        palette.close()
        print("[PASS] 18. Split Payment, Barcode Timbangan, Dual Monitor, Auto-Backup, Audit Log, 3 Tema, Grafik, & Ctrl+K (v1.5.8–v1.6.0) lulus")

        win.close()
        win.deleteLater()
    finally:
        QMessageBox.information = orig_info  # type: ignore[assignment]
        QMessageBox.warning = orig_warn  # type: ignore[assignment]
        QMessageBox.critical = orig_crit  # type: ignore[assignment]
        if TEST_DIR.exists():
            shutil.rmtree(TEST_DIR)

    print("\nSEMUA 18 PENGUJIAN LENGKAP (v1.0 HINGGA v1.6.0 FINAL + STRESS 10K) LULUS 100%!")


if __name__ == "__main__":
    run_tests()
