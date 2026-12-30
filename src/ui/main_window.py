"""Jendela utama bergaya SID Retail PRO v5 dengan Top Ribbon Toolbar, Beranda, dan hak akses."""

from datetime import date
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from src.models import customer_repo, product_repo, report_repo
from src.services import config_service, printer_service, sound_service
from src.ui.debt_view import DebtView
from src.ui.pos_view import PosView
from src.ui.products_view import ProductsView
from src.ui.reports_view import ReportsView
from src.ui.settings_view import SettingsView
from src.ui.shift_view import ShiftView
from src.ui.stock_view import StockView
from src.ui.styles import format_rupiah


class HomeView(QWidget):
    """Halaman Beranda khas SID Retail PRO v5: Alur Kerja + Ringkasan Hari Ini."""

    navigate_requested = Signal(str)

    def __init__(self, current_user: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.current_user = current_user
        self.is_admin = current_user.get("role") == "admin"
        self._build_ui()
        self.refresh_data()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(12)

        # === Alur Kerja Operasional Toko ===
        flow_group = QGroupBox("Alur Kerja Operasional Toko (Klik Menu untuk Membuka)")
        flow_row = QHBoxLayout(flow_group)
        flow_row.setSpacing(10)

        steps: list[tuple[str, str, str, bool]] = []
        steps.append(("products", "1. Master Barang", "Input / Import Excel", False))
        if self.is_admin:
            steps.append(("stock", "2. Stok / Restok", "Update Stok && HPP", False))
        steps.append(("pos", "Kasir (POS)", "Transaksi Cepat", True))
        steps.append(("shift", "Shift Kasir", "Buka / Tutup Laci", False))
        steps.append(("debt", "Piutang / Bon", "Pelanggan && Cicilan", False))
        if self.is_admin:
            steps.append(("reports", "Laporan && Backup", "Omzet && Laba Kotor", False))
            steps.append(("settings", "Pengaturan", "Toko, Printer && Kasir", False))

        for key, title, subtitle, is_primary in steps:
            btn = QPushButton(f"{title}\n{subtitle}")
            btn.setMinimumHeight(64)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            if is_primary:
                btn.setObjectName("PrimaryButton")
            btn.clicked.connect(
                lambda _c=False, target=key: self.navigate_requested.emit(target)
            )
            flow_row.addWidget(btn, 1)

        layout.addWidget(flow_group)

        # === 4 Kartu Ringkasan Hari Ini ===
        kpi_grid = QGridLayout()
        kpi_grid.setSpacing(10)

        self.lbl_omzet = self._create_kpi_card(
            kpi_grid, 0, 0, "PENJUALAN HARI INI", "#1D4ED8"
        )
        self.lbl_laba_kas = self._create_kpi_card(
            kpi_grid,
            0,
            1,
            "ESTIMASI LABA KOTOR" if self.is_admin else "KAS MASUK HARI INI",
            "#15803D",
        )
        self.lbl_piutang = self._create_kpi_card(
            kpi_grid, 0, 2, "TOTAL PIUTANG AKTIF", "#D97706"
        )
        self.lbl_low_stock = self._create_kpi_card(
            kpi_grid, 0, 3, "STOK PERLU RESTOK", "#DC2626"
        )
        layout.addLayout(kpi_grid)

        self.onboarding_banner = QLabel(
            "Database baru masih kosong. Mulai dengan menambahkan barang di menu "
            "'Master Barang' (input manual atau Import Excel/CSV), lalu transaksi di 'Kasir (POS)'."
        )
        self.onboarding_banner.setObjectName("LowStockBanner")
        self.onboarding_banner.setWordWrap(True)
        self.onboarding_banner.setVisible(False)
        layout.addWidget(self.onboarding_banner)

        layout.addStretch(1)

    def _create_kpi_card(
        self,
        grid: QGridLayout,
        row: int,
        col: int,
        title: str,
        accent: str,
    ) -> tuple[QLabel, QLabel]:
        card = QFrame()
        card.setObjectName("Card")
        card.setStyleSheet(
            f"QFrame#Card {{ background-color: #FFFFFF; border: 1px solid #94A3B8; "
            f"border-top: 4px solid {accent}; border-radius: 3px; }}"
        )
        vbox = QVBoxLayout(card)
        vbox.setContentsMargins(12, 10, 12, 10)
        vbox.setSpacing(4)

        t_lbl = QLabel(title)
        t_lbl.setStyleSheet("font-size: 11px; font-weight: 800; color: #475569;")

        val_lbl = QLabel("Rp 0")
        val_lbl.setStyleSheet(
            "font-family: 'Consolas', monospace; font-size: 20px; "
            "font-weight: 800; color: #0F172A;"
        )

        sub_lbl = QLabel("")
        sub_lbl.setObjectName("MutedLabel")

        vbox.addWidget(t_lbl)
        vbox.addWidget(val_lbl)
        vbox.addWidget(sub_lbl)
        grid.addWidget(card, row, col)
        return val_lbl, sub_lbl

    def refresh_data(self) -> None:
        """Memperbarui angka ringkasan hari ini di halaman Beranda (100% SQL agregat cepat)."""
        today_str = date.today().isoformat()
        summary = report_repo.get_sales_summary(today_str, today_str)
        prod_counts = product_repo.get_product_counts()
        cust_summary = customer_repo.get_customer_summary()

        total_active = int(prod_counts["total_active"])
        low_stock = int(prod_counts["low_stock"])
        total_customers = int(cust_summary["total_customers"])
        total_piutang = float(cust_summary["total_piutang"])

        self.onboarding_banner.setVisible(total_active == 0)

        self.lbl_omzet[0].setText(format_rupiah(summary["total_omzet"]))
        self.lbl_omzet[1].setText(f"{summary['total_transaksi']:,} nota hari ini")

        if self.is_admin:
            self.lbl_laba_kas[0].setText(format_rupiah(summary["estimasi_laba_kotor"]))
            self.lbl_laba_kas[1].setText("Berbasis snapshot HPP")
        else:
            self.lbl_laba_kas[0].setText(format_rupiah(summary["kas_masuk"]))
            self.lbl_laba_kas[1].setText("Penjualan + bayar bon")

        self.lbl_piutang[0].setText(format_rupiah(total_piutang))
        self.lbl_piutang[1].setText(f"{total_customers:,} pelanggan terdaftar")

        self.lbl_low_stock[0].setText(f"{low_stock:,} barang")
        self.lbl_low_stock[1].setText(f"Dari {total_active:,} produk aktif")


class MainWindow(QMainWindow):
    """Kerangka utama desktop Windows bergaya SID Retail PRO v5 (Top Ribbon + Stack)."""

    logout_requested = Signal()
    config_changed = Signal(dict)

    def __init__(
        self,
        current_user: dict,
        printer_config: Optional[dict] = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.current_user = current_user
        self.is_admin = current_user.get("role") == "admin"

        base_cfg = config_service.load_config()
        self.printer_config: dict = {
            **base_cfg,
            **(printer_config or {}),
        }
        if not self.printer_config.get("store_info"):
            self.printer_config["store_info"] = dict(printer_service.DEFAULT_STORE_INFO)

        self.resize(1180, 680)
        self.setMinimumSize(940, 580)

        self._nav_buttons: dict[str, QPushButton] = {}
        self._pages: dict[str, QWidget] = {}
        self._page_indices: dict[str, int] = {}

        self._build_ui()
        self._apply_config_to_ui()
        self._wire_cross_view_signals()
        self._select_default_page()

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)

        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # === 1. Top Title Bar ===
        title_bar = QFrame()
        title_bar.setObjectName("TopTitleBar")
        title_layout = QHBoxLayout(title_bar)
        title_layout.setContentsMargins(14, 6, 14, 6)
        title_layout.setSpacing(10)

        self.brand_title = QLabel("MINIMARKET POS PRO")
        self.brand_title.setObjectName("AppBrandTitle")
        brand_sub = QLabel("|  Aplikasi Kasir & Inventaris Desktop (100% Offline)")
        brand_sub.setObjectName("AppBrandSubtitle")

        role_badge = QLabel("ADMIN" if self.is_admin else "KASIR")
        role_badge.setObjectName(
            "RoleBadgeAdmin" if self.is_admin else "RoleBadgeKasir"
        )

        user_name = QLabel(
            self.current_user.get("nama") or self.current_user["username"]
        )
        user_name.setObjectName("UserNameLabel")

        self.logout_button = QPushButton("Logout")
        self.logout_button.setObjectName("DangerButton")
        self.logout_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.logout_button.clicked.connect(self._handle_logout)

        title_layout.addWidget(self.brand_title)
        title_layout.addWidget(brand_sub)
        title_layout.addStretch(1)
        title_layout.addWidget(role_badge)
        title_layout.addWidget(user_name)
        title_layout.addWidget(self.logout_button)
        root_layout.addWidget(title_bar)

        # === 2. Top Ribbon Toolbar (Khas SID Retail PRO v5) ===
        ribbon_bar = QFrame()
        ribbon_bar.setObjectName("RibbonBar")
        ribbon_layout = QHBoxLayout(ribbon_bar)
        ribbon_layout.setContentsMargins(10, 5, 10, 5)
        ribbon_layout.setSpacing(6)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)

        self.stack = QStackedWidget()

        self.home_view = HomeView(self.current_user)
        self._register_page("home", "Beranda", self.home_view, ribbon_layout)

        self.pos_view = PosView(self.current_user)
        self._register_page("pos", "Kasir (POS)", self.pos_view, ribbon_layout)

        self.shift_view = ShiftView(self.current_user)
        self._register_page("shift", "Shift Kasir", self.shift_view, ribbon_layout)

        self.products_view = ProductsView(self.current_user)
        self._register_page("products", "Master Barang", self.products_view, ribbon_layout)

        self.stock_view: Optional[StockView] = None
        if self.is_admin:
            self.stock_view = StockView(self.current_user)
            self._register_page("stock", "Stok / Restok", self.stock_view, ribbon_layout)

        self.debt_view = DebtView(self.current_user)
        self._register_page("debt", "Piutang / Bon", self.debt_view, ribbon_layout)

        self.reports_view: Optional[ReportsView] = None
        if self.is_admin:
            self.reports_view = ReportsView(current_user=self.current_user)
            self._register_page(
                "reports", "Laporan && Backup", self.reports_view, ribbon_layout
            )

        self.settings_view: Optional[SettingsView] = None
        if self.is_admin:
            self.settings_view = SettingsView(
                current_user=self.current_user,
                config=self.printer_config,
            )
            self._register_page(
                "settings", "Pengaturan", self.settings_view, ribbon_layout
            )

        ribbon_layout.addStretch(1)
        root_layout.addWidget(ribbon_bar)
        root_layout.addWidget(self.stack, 1)

        # === 3. Status Bar Bawah ===
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)

    def _apply_config_to_ui(self) -> None:
        store_nama = str(
            (self.printer_config.get("store_info") or {}).get("nama") or "MINIMARKET POS"
        )
        self.setWindowTitle(f"{store_nama} — Kasir Minimarket")
        self.brand_title.setText(store_nama.upper())
        self.pos_view.qris_sound_cb.setChecked(
            bool(self.printer_config.get("qris_sound_enabled", True))
        )

        role_text = "Admin / Pemilik" if self.is_admin else "Kasir"
        mode_text = str(self.printer_config.get("mode", "simulate")).upper()
        drawer_mode = str(self.printer_config.get("drawer_mode", "print_only"))
        drawer_label_map = {
            "print_only": "Cetak Struk",
            "print_and_drawer": f"Print + Laci Pin {self.printer_config.get('cash_drawer_pin', 2)}",
            "drawer_only": f"Laci Saja Pin {self.printer_config.get('cash_drawer_pin', 2)}",
        }
        hw_label = drawer_label_map.get(drawer_mode, "Cetak Struk")
        self.status_bar.showMessage(
            f"Operator: {self.current_user['nama']} ({role_text})  |  "
            f"Perangkat: {mode_text} ({self.printer_config.get('paper_width', 58)}mm • {hw_label})  |  "
            "F1: Cari • F2: Qty • F4: Tahan • F5: Panggil • F6: Retur/Void • F8: Simpan • F10: Laci"
        )

    def _register_page(
        self,
        key: str,
        label: str,
        widget: QWidget,
        ribbon_layout: QHBoxLayout,
    ) -> None:
        idx = self.stack.addWidget(widget)
        self._pages[key] = widget
        self._page_indices[key] = idx

        btn = QPushButton(label)
        btn.setCheckable(True)
        btn.setProperty("ribbonButton", True)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(
            lambda _checked=False, page_key=key: self.switch_page(page_key)
        )

        self.nav_group.addButton(btn)
        self._nav_buttons[key] = btn
        ribbon_layout.addWidget(btn)

    def _wire_cross_view_signals(self) -> None:
        self._dirty_pages: set[str] = set()
        self._current_page_key: Optional[str] = None

        self.home_view.navigate_requested.connect(self.switch_page)
        self.pos_view.navigate_requested.connect(self.switch_page)
        self.pos_view.transaction_completed.connect(self._on_transaction_completed)
        self.pos_view.return_completed.connect(
            lambda: self._mark_dirty("home", "shift", "products", "debt", "stock", "reports")
        )
        self.pos_view.reprint_requested.connect(self._on_reprint_last_receipt)
        self.pos_view.open_drawer_requested.connect(self._on_open_cash_drawer)
        self.shift_view.shift_changed.connect(lambda: self._mark_dirty("pos", "home"))
        self.shift_view.print_shift_requested.connect(self._on_print_shift_report)
        self.debt_view.debt_changed.connect(self._on_debt_changed)

        self.products_view.products_changed.connect(
            lambda: self._mark_dirty("home", "pos", "stock")
        )
        if self.stock_view is not None:
            self.stock_view.stock_changed.connect(
                lambda: self._mark_dirty("home", "pos", "products")
            )

        if self.reports_view is not None:
            self.reports_view.reprint_transaction_requested.connect(
                self._on_reprint_specific_transaction
            )
            self.reports_view.transactions_changed.connect(
                lambda: self._mark_dirty("home", "pos", "shift", "products", "debt", "stock")
            )

        if self.settings_view is not None:
            self.settings_view.config_updated.connect(self._on_config_updated)

    def _mark_dirty(self, *page_keys: str) -> None:
        """Menandai halaman lain agar di-refresh secara malas (lazy) saat dibuka nanti."""
        for key in page_keys:
            if key in self._pages and key != self._current_page_key:
                self._dirty_pages.add(key)

    def _on_config_updated(self, new_config: dict) -> None:
        self.printer_config = dict(new_config)
        self._apply_config_to_ui()
        self.config_changed.emit(self.printer_config)

    def _on_transaction_completed(self, transaction: dict) -> None:
        if (
            transaction.get("metode_bayar") == "qris"
            and transaction.get("qris_sound_enabled", True)
        ):
            sound_res = sound_service.play_qris_notification(
                amount=float(transaction.get("total_harga", 0.0)),
                speak_text=True,
                async_play=True,
            )
            self.status_bar.showMessage(sound_res["announcement"], 7000)

        hw_result = printer_service.execute_checkout_hardware(
            transaction_data=transaction,
            items=transaction.get("items", []),
            config=self.printer_config,
        )
        if hw_result["success"]:
            self.status_bar.showMessage(hw_result["message"], 6000)
        else:
            QMessageBox.warning(
                self,
                "Peringatan Printer / Laci Kasir",
                (
                    f"Transaksi {transaction.get('nomor_struk', '')} tersimpan, "
                    f"namun perangkat printer/laci gagal:\n{hw_result['message']}"
                ),
            )

        # Tandai halaman non-aktif agar tidak me-reload 5 tabel sekaligus saat kasir sedang melayani
        self._mark_dirty("home", "shift", "products", "debt", "stock", "reports")

    def _on_print_shift_report(self, shift_data: dict, report_type: str) -> None:
        result = printer_service.print_shift_report(
            shift_data=shift_data,
            config=self.printer_config,
            report_type=report_type,
        )
        if result["success"]:
            self.status_bar.showMessage(result["message"], 6000)
            QMessageBox.information(self, f"Cetak {report_type}", result["message"])
        else:
            QMessageBox.warning(self, f"Gagal Cetak {report_type}", result["message"])

    def _on_open_cash_drawer(self) -> None:
        result = printer_service.open_cash_drawer(
            mode=str(self.printer_config.get("mode", "simulate")),
            cash_drawer_pin=int(self.printer_config.get("cash_drawer_pin", 2)),
            windows_printer_name=self.printer_config.get("windows_printer_name") or None,
            usb_vendor_id=self.printer_config.get("usb_vendor_id"),
            usb_product_id=self.printer_config.get("usb_product_id"),
        )
        if result["success"]:
            self.status_bar.showMessage(result["message"], 5000)
        else:
            QMessageBox.warning(self, "Gagal Membuka Laci Kasir", result["message"])

    def _on_reprint_last_receipt(self) -> None:
        result = printer_service.reprint_last_receipt(
            mode=str(self.printer_config.get("mode", "simulate")),
            paper_width=int(self.printer_config.get("paper_width", 58)),
            usb_vendor_id=self.printer_config.get("usb_vendor_id"),
            usb_product_id=self.printer_config.get("usb_product_id"),
            windows_printer_name=self.printer_config.get("windows_printer_name") or None,
        )
        if result["success"]:
            self.status_bar.showMessage(f"Cetak ulang: {result['message']}", 5000)
            QMessageBox.information(self, "Cetak Ulang Struk", result["message"])
        else:
            QMessageBox.warning(self, "Gagal Cetak Ulang", result["message"])

    def _on_reprint_specific_transaction(self, transaction: dict) -> None:
        result = printer_service.print_receipt(
            transaction_data=transaction,
            items=transaction.get("items", []),
            store_info=self.printer_config.get("store_info"),
            mode=str(self.printer_config.get("mode", "simulate")),
            paper_width=int(self.printer_config.get("paper_width", 58)),
            usb_vendor_id=self.printer_config.get("usb_vendor_id"),
            usb_product_id=self.printer_config.get("usb_product_id"),
            windows_printer_name=self.printer_config.get("windows_printer_name") or None,
            open_drawer=False,
        )
        if result["success"]:
            self.status_bar.showMessage(f"Cetak ulang: {result['message']}", 5000)
            QMessageBox.information(self, "Cetak Ulang Struk", result["message"])
        else:
            QMessageBox.warning(self, "Gagal Cetak Ulang", result["message"])

    def _on_debt_changed(self) -> None:
        self._mark_dirty("home", "pos", "shift", "reports")

    def _select_default_page(self) -> None:
        # Jika database masih kosong (install baru), tampilkan Beranda agar alur kerja awal jelas
        total_active = product_repo.get_product_counts()["total_active"]
        if self.is_admin and total_active == 0:
            self.switch_page("home")
        else:
            self.switch_page("pos")

    def switch_page(self, key: str) -> None:
        """Berpindah ke halaman target, menyegarkan halaman aktif, dan auto-focus barcode di POS."""
        if key not in self._page_indices:
            return
        self._current_page_key = key
        self.stack.setCurrentIndex(self._page_indices[key])
        btn = self._nav_buttons.get(key)
        if btn is not None:
            btn.setChecked(True)

        self._dirty_pages.discard(key)
        page = self._pages[key]
        refresh = getattr(page, "refresh_data", None)
        if callable(refresh):
            refresh()

        if key == "pos":
            self.pos_view.focus_barcode_input()

    def _handle_logout(self) -> None:
        reply = QMessageBox.question(
            self,
            "Konfirmasi Logout",
            "Keluar dari sesi pengguna saat ini dan kembali ke halaman login?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.logout_requested.emit()
