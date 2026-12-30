"""Jendela utama modern v1.6.0 dengan 3 Tema, Grafik Offline, Ctrl+K, Touch Mode, & Dual Monitor."""

from datetime import date, timedelta
from typing import Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from src.models import (
    audit_repo,
    customer_repo,
    inventory_repo,
    product_repo,
    report_repo,
)
from src.services import backup_service, config_service, printer_service, sound_service
from src.ui.charts_widget import (
    PaymentRatioChartWidget,
    PeakHoursChartWidget,
    SalesTrendChartWidget,
)
from src.ui.command_palette import CommandPaletteDialog
from src.ui.customer_display_window import CustomerDisplayWindow
from src.ui.debt_view import DebtView
from src.ui.pos_view import PosView
from src.ui.products_view import ProductsView
from src.ui.purchase_view import PurchaseView
from src.ui.reports_view import ReportsView
from src.ui.settings_view import SettingsView
from src.ui.shift_view import ShiftView
from src.ui.stock_view import StockView
from src.ui.styles import format_rupiah, get_asset_path, get_theme_stylesheet
from src.ui.toast import ToastNotification

_THEME_ORDER = ("clean_retail", "dark_pos", "classic_pro")
_THEME_LABELS = {
    "clean_retail": "Tema: Terang",
    "dark_pos": "Tema: Gelap",
    "classic_pro": "Tema: Klasik",
}


class HomeView(QWidget):
    """Halaman Beranda Modern v1.6.0: Alur Kerja, 4 KPI, & 3 Grafik Interaktif 100% Offline."""

    navigate_requested = Signal(str)

    def __init__(self, current_user: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.current_user = current_user
        self.is_admin = current_user.get("role") == "admin"
        self._is_dark = False
        self._build_ui()
        self.refresh_data()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(12)

        # === Alur Kerja Operasional Toko ===
        flow_group = QGroupBox("Alur Kerja Operasional Toko (Klik Menu atau Tekan Ctrl+K)")
        flow_grid = QGridLayout(flow_group)
        flow_grid.setSpacing(8)
        flow_grid.setContentsMargins(10, 12, 10, 10)

        steps: list[tuple[str, str, str, bool]] = []
        steps.append(("products", "Master Barang", "Input / Import / Label", False))
        if self.is_admin:
            steps.append(("purchase", "Pembelian", "Kulakan && Supplier", False))
            steps.append(("stock", "Stok && Opname", "Expired && Opname", False))
        steps.append(("pos", "Kasir (POS)", "Transaksi Cepat", True))
        steps.append(("shift", "Shift Kasir", "Buka / Tutup Laci", False))
        steps.append(("debt", "Piutang / Bon", "Pelanggan && Poin", False))
        if self.is_admin:
            steps.append(("reports", "Laporan", "Excel, PDF && Audit", False))
            steps.append(("settings", "Pengaturan", "Tema, Printer && Backup", False))

        cols = 4
        for idx, (key, title, subtitle, is_primary) in enumerate(steps):
            btn = QPushButton(f"{title}\n{subtitle}")
            btn.setMinimumHeight(52)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            if is_primary:
                btn.setObjectName("PrimaryButton")
            btn.clicked.connect(
                lambda _c=False, target=key: self.navigate_requested.emit(target)
            )
            flow_grid.addWidget(btn, idx // cols, idx % cols)

        layout.addWidget(flow_group)

        # === 4 Kartu Ringkasan Hari Ini ===
        kpi_grid = QGridLayout()
        kpi_grid.setSpacing(10)

        self.lbl_omzet = self._create_kpi_card(
            kpi_grid, 0, 0, "PENJUALAN HARI INI", "#2563EB"
        )
        self.lbl_laba_kas = self._create_kpi_card(
            kpi_grid,
            0,
            1,
            "ESTIMASI LABA KOTOR" if self.is_admin else "KAS MASUK HARI INI",
            "#16A34A",
        )
        self.lbl_piutang = self._create_kpi_card(
            kpi_grid, 0, 2, "TOTAL PIUTANG AKTIF", "#D97706"
        )
        self.lbl_low_stock = self._create_kpi_card(
            kpi_grid, 0, 3, "STOK RESTOK & EXPIRED", "#DC2626"
        )
        layout.addLayout(kpi_grid)

        self.onboarding_banner = QLabel(
            "Database baru masih kosong. Mulai dengan menambahkan barang di menu "
            "'Master Barang' (input manual atau Import Excel/CSV/PDF), lalu transaksi di 'Kasir (POS)'."
        )
        self.onboarding_banner.setObjectName("LowStockBanner")
        self.onboarding_banner.setWordWrap(True)
        self.onboarding_banner.setVisible(False)
        layout.addWidget(self.onboarding_banner)

        # === Grafik Interaktif 100% Offline (v1.6.0) ===
        charts_top = QHBoxLayout()
        charts_top.setSpacing(10)

        trend_card = QFrame()
        trend_card.setObjectName("Card")
        trend_lay = QVBoxLayout(trend_card)
        trend_lay.setContentsMargins(6, 6, 6, 6)
        self.sales_trend_chart = SalesTrendChartWidget()
        trend_lay.addWidget(self.sales_trend_chart)

        ratio_card = QFrame()
        ratio_card.setObjectName("Card")
        ratio_lay = QVBoxLayout(ratio_card)
        ratio_lay.setContentsMargins(6, 6, 6, 6)
        self.payment_ratio_chart = PaymentRatioChartWidget()
        ratio_lay.addWidget(self.payment_ratio_chart)

        charts_top.addWidget(trend_card, 3)
        charts_top.addWidget(ratio_card, 2)
        layout.addLayout(charts_top)

        peak_card = QFrame()
        peak_card.setObjectName("Card")
        peak_lay = QVBoxLayout(peak_card)
        peak_lay.setContentsMargins(6, 6, 6, 6)
        self.peak_hours_chart = PeakHoursChartWidget()
        peak_lay.addWidget(self.peak_hours_chart)
        layout.addWidget(peak_card)

        layout.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll)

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
        card.setStyleSheet(f"QFrame#Card {{ border-top: 4px solid {accent}; }}")
        vbox = QVBoxLayout(card)
        vbox.setContentsMargins(12, 10, 12, 10)
        vbox.setSpacing(4)

        t_lbl = QLabel(title)
        t_lbl.setObjectName("MutedLabel")
        t_lbl.setStyleSheet("font-size: 11px; font-weight: 800;")

        val_lbl = QLabel("Rp 0")
        val_lbl.setStyleSheet(
            "font-family: 'Consolas', monospace; font-size: 20px; "
            "font-weight: 800; background: transparent;"
        )

        sub_lbl = QLabel("")
        sub_lbl.setObjectName("MutedLabel")

        vbox.addWidget(t_lbl)
        vbox.addWidget(val_lbl)
        vbox.addWidget(sub_lbl)
        grid.addWidget(card, row, col)
        return val_lbl, sub_lbl

    def set_dark_mode(self, is_dark: bool) -> None:
        self._is_dark = bool(is_dark)
        self.refresh_data()

    def refresh_data(self) -> None:
        """Memperbarui KPI hari ini & 3 grafik interaktif offline (100% SQL agregat cepat)."""
        today = date.today()
        today_str = today.isoformat()
        week_start_str = (today - timedelta(days=6)).isoformat()

        summary = report_repo.get_sales_summary(today_str, today_str)
        prod_counts = product_repo.get_product_counts()
        cust_summary = customer_repo.get_customer_summary()
        exp_summary = inventory_repo.get_expiring_summary(days=30)

        total_active = int(prod_counts["total_active"])
        low_stock = int(prod_counts["low_stock"])
        total_customers = int(cust_summary["total_customers"])
        total_piutang = float(cust_summary["total_piutang"])
        exp_alert = int(exp_summary["total_alert"])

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

        self.lbl_low_stock[0].setText(f"{low_stock:,} restok")
        if exp_alert > 0:
            self.lbl_low_stock[1].setText(
                f"Aktif: {total_active:,} • Exp ≤30h: {exp_alert:,} batch"
            )
        else:
            self.lbl_low_stock[1].setText(f"Dari {total_active:,} produk aktif")

        # Update 3 grafik offline
        trend_rows = report_repo.get_daily_sales_trend(days=7)
        pay_breakdown = report_repo.get_payment_method_breakdown(week_start_str, today_str)
        peak_hours = report_repo.get_hourly_sales_distribution(week_start_str, today_str)

        self.sales_trend_chart.set_data(trend_rows, dark=self._is_dark)
        self.payment_ratio_chart.set_data(pay_breakdown, dark=self._is_dark)
        self.peak_hours_chart.set_data(peak_hours, dark=self._is_dark)


class MainWindow(QMainWindow):
    """Kerangka utama desktop Windows v1.6.0 (Top Ribbon, 3 Tema, Ctrl+K, Touch Mode, & Dual Monitor)."""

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

        self.resize(1240, 720)
        self.setMinimumSize(980, 600)

        self._nav_buttons: dict[str, QPushButton] = {}
        self._pages: dict[str, QWidget] = {}
        self._page_indices: dict[str, int] = {}
        self.customer_display: Optional[CustomerDisplayWindow] = None

        self._build_ui()
        self._setup_global_shortcuts()
        self._apply_config_to_ui()
        self._wire_cross_view_signals()
        self._select_default_page()

        # Auto-backup database terjadwal (diam-diam saat aplikasi dibuka)
        QTimer.singleShot(1500, self._run_startup_auto_backup)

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
        title_layout.setSpacing(8)

        icon_path = get_asset_path("app_icon.png")
        if icon_path.exists():
            brand_icon = QLabel()
            brand_icon.setStyleSheet("background: transparent;")
            brand_icon.setPixmap(
                QPixmap(str(icon_path)).scaled(
                    26,
                    26,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
            title_layout.addWidget(brand_icon)

        self.brand_title = QLabel("MINIMARKET POS PRO")
        self.brand_title.setObjectName("AppBrandTitle")
        brand_sub = QLabel("|  KasirKita v1.6.1 Offline POS")
        brand_sub.setObjectName("AppBrandSubtitle")

        # Tombol Cepat Top Bar (Ctrl+K, Tema, Touch Mode, Layar Pembeli)
        self.btn_cmd_palette = QPushButton("Ctrl+K Cari")
        self.btn_cmd_palette.setProperty("topQuickBtn", True)
        self.btn_cmd_palette.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cmd_palette.setToolTip("Buka Pencarian Global Cepat (Ctrl+K)")
        self.btn_cmd_palette.clicked.connect(self._open_command_palette)

        self.btn_theme = QPushButton("Tema: Terang")
        self.btn_theme.setProperty("topQuickBtn", True)
        self.btn_theme.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_theme.setToolTip("Ganti Tema Tampilan (Clean Retail / Dark POS / Classic)")
        self.btn_theme.clicked.connect(self._cycle_theme)

        self.btn_touch_mode = QPushButton("Touch")
        self.btn_touch_mode.setCheckable(True)
        self.btn_touch_mode.setProperty("topQuickBtn", True)
        self.btn_touch_mode.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_touch_mode.setToolTip("Aktifkan Numpad & Tombol Besar Layar Sentuh di POS")
        self.btn_touch_mode.clicked.connect(self._toggle_touch_mode)

        self.btn_customer_display = QPushButton("Layar Pembeli")
        self.btn_customer_display.setCheckable(True)
        self.btn_customer_display.setProperty("topQuickBtn", True)
        self.btn_customer_display.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_customer_display.setToolTip("Buka/Tutup Jendela Layar Pembeli (Dual Monitor)")
        self.btn_customer_display.clicked.connect(self._toggle_customer_display)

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
        title_layout.addWidget(self.btn_cmd_palette)
        title_layout.addWidget(self.btn_theme)
        title_layout.addWidget(self.btn_touch_mode)
        title_layout.addWidget(self.btn_customer_display)
        title_layout.addWidget(role_badge)
        title_layout.addWidget(user_name)
        title_layout.addWidget(self.logout_button)
        root_layout.addWidget(title_bar)

        # === 2. Top Ribbon Toolbar ===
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

        self.purchase_view: Optional[PurchaseView] = None
        if self.is_admin:
            self.purchase_view = PurchaseView(self.current_user)
            self._register_page("purchase", "Pembelian", self.purchase_view, ribbon_layout)

        self.stock_view: Optional[StockView] = None
        if self.is_admin:
            self.stock_view = StockView(self.current_user)
            self._register_page("stock", "Stok / Opname", self.stock_view, ribbon_layout)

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

    def _setup_global_shortcuts(self) -> None:
        sc_cmd = QShortcut(QKeySequence("Ctrl+K"), self)
        sc_cmd.activated.connect(self._open_command_palette)

    def apply_theme(self, theme_name: str, save: bool = False) -> None:
        """Menerapkan tema global (clean_retail / dark_pos / classic_pro) secara langsung."""
        if theme_name not in _THEME_ORDER:
            theme_name = "clean_retail"
        self.printer_config["theme"] = theme_name
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(get_theme_stylesheet(theme_name))
        self.btn_theme.setText(_THEME_LABELS.get(theme_name, "Tema: Terang"))
        self.home_view.set_dark_mode(theme_name == "dark_pos")
        if save:
            config_service.save_config(self.printer_config)
            self.config_changed.emit(self.printer_config)

    def _cycle_theme(self) -> None:
        cur = str(self.printer_config.get("theme", "clean_retail"))
        try:
            next_idx = (_THEME_ORDER.index(cur) + 1) % len(_THEME_ORDER)
        except ValueError:
            next_idx = 0
        next_theme = _THEME_ORDER[next_idx]
        self.apply_theme(next_theme, save=True)
        ToastNotification.show_message(
            self,
            f"Tema diganti ke {_THEME_LABELS[next_theme].replace('Tema: ', '')}",
            kind="info",
            duration_ms=1800,
        )

    def _toggle_touch_mode(self, checked: bool) -> None:
        self.printer_config["touch_mode"] = bool(checked)
        self.pos_view.set_touch_mode(bool(checked))
        config_service.save_config(self.printer_config)
        self.config_changed.emit(self.printer_config)
        ToastNotification.show_message(
            self,
            "Mode Layar Sentuh POS Aktif" if checked else "Mode Layar Sentuh POS Dimatikan",
            kind="info",
            duration_ms=1800,
        )

    def _toggle_customer_display(self, checked: bool) -> None:
        if checked:
            store_nama = str(
                (self.printer_config.get("store_info") or {}).get("nama") or "MINIMARKET"
            )
            if self.customer_display is None:
                self.customer_display = CustomerDisplayWindow(store_name=store_nama)
            else:
                self.customer_display.set_store_name(store_nama)
            # Pindahkan ke monitor ke-2 jika tersedia
            screens = QApplication.screens()
            if len(screens) >= 2:
                geo = screens[1].availableGeometry()
                self.customer_display.move(geo.left() + 20, geo.top() + 20)
            self.customer_display.show()
            self.customer_display.raise_()
            ToastNotification.show_message(
                self, "Layar Pembeli (Dual Monitor) dibuka", kind="info", duration_ms=1800
            )
        else:
            if self.customer_display is not None:
                self.customer_display.hide()

    def _on_pos_cart_updated(
        self,
        items: list,
        grand_total: float,
        diskon: float,
        metode_bayar: str,
    ) -> None:
        if self.customer_display is not None and self.customer_display.isVisible():
            self.customer_display.update_cart(
                items=items,
                grand_total=grand_total,
                diskon=diskon,
                metode_bayar=metode_bayar,
            )

    def _open_command_palette(self) -> None:
        dlg = CommandPaletteDialog(is_admin=self.is_admin, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted or not dlg.selected_action:
            return
        act = dlg.selected_action
        atype = act.get("type")
        target = act.get("target")
        if atype == "page" and isinstance(target, str):
            self.switch_page(target)
        elif atype == "theme" and isinstance(target, str):
            self.apply_theme(target, save=True)
            ToastNotification.show_message(
                self, f"Tema aktif: {_THEME_LABELS.get(target, target)}", kind="info"
            )
        elif atype == "action":
            if target == "toggle_touch":
                new_val = not self.btn_touch_mode.isChecked()
                self.btn_touch_mode.setChecked(new_val)
                self._toggle_touch_mode(new_val)
            elif target == "toggle_customer_display":
                new_val = not self.btn_customer_display.isChecked()
                self.btn_customer_display.setChecked(new_val)
                self._toggle_customer_display(new_val)
            elif target == "open_labels":
                self.switch_page("products")
                self.products_view._open_label_print_dialog()
            elif target == "open_promos" and self.is_admin:
                self.switch_page("products")
                self.products_view._open_promo_dialog()
        elif atype == "add_to_pos" and isinstance(target, dict):
            self.switch_page("pos")
            self.pos_view._add_product_to_cart(target)

    def _run_startup_auto_backup(self) -> None:
        if not self.printer_config.get("auto_backup_enabled", True):
            return
        try:
            res = backup_service.run_auto_backup(self.printer_config)
        except Exception:
            return
        if not res.get("skipped") and res.get("file_path"):
            self.status_bar.showMessage(
                f"Auto-Backup siap ({res.get('kept_count', 1)} arsip tersimpan)",
                4000,
            )

    def _apply_config_to_ui(self) -> None:
        store_nama = str(
            (self.printer_config.get("store_info") or {}).get("nama") or "MINIMARKET POS"
        )
        self.setWindowTitle(f"{store_nama} — KasirKita v1.6.1")
        self.brand_title.setText(store_nama.upper())
        self.pos_view.qris_sound_cb.setChecked(
            bool(self.printer_config.get("qris_sound_enabled", True))
        )

        theme = str(self.printer_config.get("theme", "clean_retail"))
        self.apply_theme(theme, save=False)

        touch_on = bool(self.printer_config.get("touch_mode", False))
        self.btn_touch_mode.setChecked(touch_on)
        self.pos_view.set_touch_mode(touch_on)

        if self.customer_display is not None:
            self.customer_display.set_store_name(store_nama)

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
            "Ctrl+K: Cari Cepat • F1: Barang • F4: Tahan • F5: Panggil • F6: Retur • F8: Simpan • F10: Laci"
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
        self.pos_view.cart_updated.connect(self._on_pos_cart_updated)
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
            lambda: self._mark_dirty("home", "pos", "stock", "purchase")
        )
        if self.purchase_view is not None:
            self.purchase_view.purchase_completed.connect(self._on_purchase_completed)
        if self.stock_view is not None:
            self.stock_view.stock_changed.connect(
                lambda: self._mark_dirty("home", "pos", "products", "reports")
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

    def _on_purchase_completed(self) -> None:
        self._mark_dirty("home", "products", "stock", "pos", "reports")
        ToastNotification.show_message(
            self, "Faktur pembelian & stok gudang diperbarui", kind="success"
        )

    def _mark_dirty(self, *page_keys: str) -> None:
        """Menandai halaman lain agar di-refresh secara malas (lazy) saat dibuka nanti."""
        for key in page_keys:
            if key in self._pages and key != self._current_page_key:
                self._dirty_pages.add(key)

    def _on_config_updated(self, new_config: dict) -> None:
        self.printer_config = dict(new_config)
        self._apply_config_to_ui()
        self.config_changed.emit(self.printer_config)
        ToastNotification.show_message(self, "Pengaturan toko & tampilan disimpan", kind="success")

    def _on_transaction_completed(self, transaction: dict) -> None:
        # Bunyikan notifikasi suara QRIS untuk transaksi QRIS atau Split Payment yang memuat QRIS
        qris_amount = 0.0
        if transaction.get("metode_bayar") == "qris":
            qris_amount = float(transaction.get("total_harga", 0.0))
        elif transaction.get("payments"):
            qris_amount = sum(
                float(p.get("jumlah", 0.0))
                for p in transaction["payments"]
                if str(p.get("metode", "")).lower() == "qris"
            )

        if qris_amount > 0 and transaction.get("qris_sound_enabled", True):
            sound_res = sound_service.play_qris_notification(
                amount=qris_amount,
                speak_text=True,
                async_play=True,
            )
            self.status_bar.showMessage(sound_res["announcement"], 7000)

        if self.customer_display is not None and self.customer_display.isVisible():
            self.customer_display.show_thank_you(transaction)

        hw_result = printer_service.execute_checkout_hardware(
            transaction_data=transaction,
            items=transaction.get("items", []),
            config=self.printer_config,
        )
        # Cetak salinan ke-2 khusus nota Bon jika diaktifkan di Pengaturan
        if (
            hw_result["success"]
            and transaction.get("metode_bayar") == "bon"
            and int(self.printer_config.get("bon_print_copies", 1)) >= 2
        ):
            printer_service.print_receipt(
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

        if hw_result["success"]:
            self.status_bar.showMessage(hw_result["message"], 6000)
            ToastNotification.show_message(
                self,
                f"Nota {transaction.get('nomor_struk', '')} selesai — {format_rupiah(transaction.get('total_harga', 0.0))}",
                kind="success",
            )
        else:
            QMessageBox.warning(
                self,
                "Peringatan Printer / Laci Kasir",
                (
                    f"Transaksi {transaction.get('nomor_struk', '')} tersimpan, "
                    f"namun perangkat printer/laci gagal:\n{hw_result['message']}"
                ),
            )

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
            audit_repo.log_action(
                aksi="BUKA_LACI_MANUAL",
                entitas="cash_drawer",
                detail=result["message"],
                user=self.current_user,
            )
            self.status_bar.showMessage(result["message"], 5000)
            ToastNotification.show_message(self, "Laci kasir dibuka manual", kind="info")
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
            if self.customer_display is not None:
                self.customer_display.close()
                self.customer_display = None
            self.logout_requested.emit()

    def closeEvent(self, event) -> None:
        if self.customer_display is not None:
            self.customer_display.close()
            self.customer_display = None
        super().closeEvent(event)
