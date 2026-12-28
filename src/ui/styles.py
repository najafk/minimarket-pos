"""Stylesheet QSS bergaya SID Retail PRO v5 (kotak-kotak tegas, Ribbon Toolbar, kontras tinggi).

Modul ini sengaja tidak mengimpor PySide6 agar tetap aman diimpor dan diuji di
lingkungan Python murni.
"""

# Warna indikator status stok (kontras tinggi, mudah dibaca di monitor kasir)
COLOR_STOCK_OUT_BG = "#FEE2E2"
COLOR_STOCK_OUT_FG = "#991B1B"

COLOR_STOCK_LOW_BG = "#FEF3C7"
COLOR_STOCK_LOW_FG = "#92400E"

COLOR_STOCK_OK_BG = "#DCFCE7"
COLOR_STOCK_OK_FG = "#166534"

COLOR_INACTIVE_BG = "#F1F5F9"
COLOR_INACTIVE_FG = "#64748B"

# Warna tipe mutasi stok
COLOR_MOVE_MASUK_FG = "#15803D"
COLOR_MOVE_KELUAR_FG = "#1D4ED8"
COLOR_MOVE_OPNAME_FG = "#B45309"
COLOR_MOVE_RUSAK_FG = "#B91C1C"


def format_rupiah(amount: float) -> str:
    """Memformat angka menjadi string Rupiah dengan pemisah ribuan titik."""
    rounded = round(float(amount))
    sign = "-" if rounded < 0 else ""
    formatted = f"{abs(rounded):,}".replace(",", ".")
    return f"{sign}Rp {formatted}"


def format_qty(qty: float, is_curah: int = 0) -> str:
    """Memformat qty: bilangan bulat untuk barang biasa, desimal rapi untuk barang curah."""
    val = float(qty)
    if int(is_curah) == 0 and val.is_integer():
        return str(int(val))
    text = f"{val:.3f}".rstrip("0").rstrip(".")
    return text if text != "-0" else "0"


APP_STYLESHEET = """
/* === Global Canvas & Typography (SID Retail PRO v5 Desktop Style) === */
QWidget {
    font-family: "Segoe UI", "Tahoma", "Arial", sans-serif;
    font-size: 13px;
    color: #0F172A;
    background-color: #E8EEF5;
}

QMainWindow {
    background-color: #E8EEF5;
}

QLabel {
    background-color: transparent;
    color: #0F172A;
}

QLabel#PageTitle {
    font-size: 18px;
    font-weight: 800;
    color: #0F172A;
}

QLabel#SectionTitle {
    font-size: 13px;
    font-weight: 800;
    color: #1E293B;
}

QLabel#MutedLabel {
    font-size: 12px;
    color: #475569;
}

QLabel#ErrorLabel {
    color: #991B1B;
    background-color: #FEE2E2;
    border: 1px solid #DC2626;
    border-radius: 3px;
    padding: 6px 10px;
    font-weight: 700;
}

/* === Alert Banners === */
QLabel#LowStockBanner {
    background-color: #FEF3C7;
    color: #92400E;
    border: 1px solid #D97706;
    border-left: 5px solid #B45309;
    border-radius: 3px;
    padding: 8px 12px;
    font-weight: 700;
}

QLabel#CriticalStockBanner {
    background-color: #FEE2E2;
    color: #991B1B;
    border: 1px solid #DC2626;
    border-left: 5px solid #991B1B;
    border-radius: 3px;
    padding: 8px 12px;
    font-weight: 800;
}

/* === Top Titlebar & Ribbon Toolbar (SID Retail PRO v5) === */
QFrame#TopTitleBar {
    background-color: #1E3A8A;
    border-bottom: 1px solid #172554;
}

QFrame#TopTitleBar QLabel#AppBrandTitle {
    color: #FFFFFF;
    font-size: 14px;
    font-weight: 800;
}

QFrame#TopTitleBar QLabel#AppBrandSubtitle {
    color: #BFDBFE;
    font-size: 12px;
}

QFrame#TopTitleBar QLabel#UserNameLabel {
    color: #FFFFFF;
    font-size: 12px;
    font-weight: 700;
}

QLabel#RoleBadgeAdmin {
    background-color: #FFFFFF;
    color: #1E3A8A;
    border-radius: 3px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 800;
}

QLabel#RoleBadgeKasir {
    background-color: #0D9488;
    color: #FFFFFF;
    border-radius: 3px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 800;
}

QFrame#RibbonBar {
    background-color: #F8FAFC;
    border-bottom: 2px solid #94A3B8;
}

QPushButton[ribbonButton="true"] {
    background-color: #E2E8F0;
    color: #0F172A;
    border: 1px solid #94A3B8;
    border-radius: 3px;
    padding: 5px 12px;
    font-size: 12px;
    font-weight: 700;
    min-width: 88px;
    min-height: 36px;
}

QPushButton[ribbonButton="true"]:hover {
    background-color: #DBEAFE;
    border-color: #2563EB;
}

QPushButton[ribbonButton="true"]:checked {
    background-color: #1D4ED8;
    color: #FFFFFF;
    border: 1px solid #1E3A8A;
    font-weight: 800;
}

/* === Panels, Cards & LED Display Box === */
QFrame#Card, QFrame#LoginCard, QGroupBox {
    background-color: #FFFFFF;
    border: 1px solid #94A3B8;
    border-radius: 3px;
}

QScrollArea {
    background-color: transparent;
    border: none;
}

QFrame#LoginCard {
    border: 2px solid #64748B;
    border-radius: 4px;
}

QFrame#LedTotalBox {
    background-color: #0F172A;
    border: 2px solid #334155;
    border-radius: 3px;
}

QLabel#LedTotalCaption {
    color: #94A3B8;
    font-size: 11px;
    font-weight: 800;
}

QLabel#LedTotalValue {
    color: #4ADE80;
    font-family: "Consolas", "Courier New", monospace;
    font-size: 30px;
    font-weight: 800;
}

QLabel#LedMetaLabel {
    color: #CBD5E1;
    font-size: 12px;
    font-weight: 600;
}

QGroupBox {
    font-weight: 800;
    font-size: 12px;
    color: #1E293B;
    margin-top: 9px;
    padding: 10px 8px 8px 8px;
}

QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 10px;
    padding: 0 6px;
    background-color: #FFFFFF;
    color: #1E3A8A;
}

/* === Buttons (Kotak Klasik Desktop Kontras Tinggi) === */
QPushButton {
    background-color: #E2E8F0;
    color: #0F172A;
    border: 1px solid #94A3B8;
    border-radius: 3px;
    padding: 5px 11px;
    font-weight: 700;
    min-height: 20px;
}

QPushButton:hover {
    background-color: #CBD5E1;
}

QPushButton:pressed {
    background-color: #94A3B8;
}

QPushButton:disabled {
    background-color: #F1F5F9;
    color: #94A3B8;
    border-color: #CBD5E1;
}

QPushButton[methodButton="true"] {
    background-color: #F1F5F9;
    color: #334155;
    border: 1px solid #94A3B8;
    padding: 6px 10px;
    font-weight: 700;
}

QPushButton[methodButton="true"]:hover {
    background-color: #DBEAFE;
    border-color: #2563EB;
}

QPushButton[methodButton="true"]:checked {
    background-color: #1D4ED8;
    color: #FFFFFF;
    border: 2px solid #1E3A8A;
    font-weight: 800;
}

QPushButton#PrimaryButton {
    background-color: #1D4ED8;
    color: #FFFFFF;
    border: 1px solid #1E3A8A;
}

QPushButton#PrimaryButton:hover {
    background-color: #1E40AF;
}

QPushButton#SuccessButton {
    background-color: #15803D;
    color: #FFFFFF;
    border: 1px solid #166534;
}

QPushButton#SuccessButton:hover {
    background-color: #166534;
}

QPushButton#WarningButton {
    background-color: #D97706;
    color: #FFFFFF;
    border: 1px solid #B45309;
}

QPushButton#WarningButton:hover {
    background-color: #B45309;
}

QPushButton#DangerButton {
    background-color: #DC2626;
    color: #FFFFFF;
    border: 1px solid #991B1B;
}

QPushButton#DangerButton:hover {
    background-color: #B91C1C;
}

QPushButton#TableDangerButton {
    background-color: #DC2626;
    color: #FFFFFF;
    border: 1px solid #991B1B;
    border-radius: 3px;
    padding: 2px 6px;
    font-size: 11px;
    font-weight: 700;
    min-height: 18px;
}

QPushButton#TableDangerButton:hover {
    background-color: #B91C1C;
}

QPushButton[quickItemButton="true"] {
    background-color: #F8FAFC;
    color: #0F172A;
    border: 1px solid #94A3B8;
    border-radius: 3px;
    text-align: left;
    padding: 5px 8px;
    font-size: 12px;
    font-weight: 700;
}

QPushButton[quickItemButton="true"]:hover {
    background-color: #DBEAFE;
    border-color: #1D4ED8;
}

/* === Inputs === */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit, QTextEdit {
    background-color: #FFFFFF;
    color: #0F172A;
    border: 1px solid #64748B;
    border-radius: 2px;
    padding: 4px 8px;
    min-height: 22px;
    selection-background-color: #1D4ED8;
    selection-color: #FFFFFF;
}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QDateEdit:focus, QTextEdit:focus {
    border: 2px solid #1D4ED8;
    background-color: #FFFFFF;
}

QLineEdit:read-only, QDoubleSpinBox:disabled, QSpinBox:disabled, QComboBox:disabled {
    background-color: #F1F5F9;
    color: #475569;
    border-color: #94A3B8;
}

QCheckBox, QRadioButton {
    spacing: 7px;
    color: #0F172A;
    background-color: transparent;
}

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border: 1px solid #475569;
    border-radius: 3px;
    background-color: #FFFFFF;
}

QCheckBox::indicator:hover {
    border: 1px solid #1D4ED8;
}

QCheckBox::indicator:checked {
    background-color: #1D4ED8;
    border: 1px solid #1E3A8A;
}

/* === Tables (Kotak-Kotak Grid Tegas ala Excel / SID Retail PRO) === */
QTableWidget {
    background-color: #FFFFFF;
    alternate-background-color: #F8FAFC;
    color: #0F172A;
    gridline-color: #94A3B8;
    border: 1px solid #64748B;
    border-radius: 2px;
    selection-background-color: #BFDBFE;
    selection-color: #0F172A;
}

QTableWidget::item {
    padding: 5px 7px;
}

QTableWidget::item:selected {
    background-color: #BFDBFE;
    color: #0F172A;
}

QHeaderView::section {
    background-color: #1E293B;
    color: #F8FAFC;
    padding: 7px 8px;
    border: 1px solid #475569;
    font-weight: 800;
    font-size: 12px;
}

/* === Tabs & StatusBar === */
QTabWidget::pane {
    border: 1px solid #94A3B8;
    border-radius: 2px;
    background-color: #FFFFFF;
    top: -1px;
}

QTabBar::tab {
    background-color: #E2E8F0;
    color: #334155;
    border: 1px solid #94A3B8;
    border-bottom: none;
    border-top-left-radius: 3px;
    border-top-right-radius: 3px;
    padding: 7px 14px;
    margin-right: 2px;
    font-weight: 700;
}

QTabBar::tab:selected {
    background-color: #FFFFFF;
    color: #1D4ED8;
    font-weight: 800;
}

QStatusBar {
    background-color: #CBD5E1;
    color: #0F172A;
    border-top: 1px solid #64748B;
    font-size: 12px;
    font-weight: 600;
}
"""
