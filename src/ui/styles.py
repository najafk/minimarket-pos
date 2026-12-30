"""Sistem Tema Modern v1.6.0 (Clean Retail, Dark POS, Classic Retail Pro) & helper format."""

from pathlib import Path
import sys
from typing import Union


def get_asset_path(filename: str) -> Path:
    """Mengembalikan path absolut file aset di `assets/` (mendukung mode source & PyInstaller .exe)."""
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "assets" / filename)
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / "_internal" / "assets" / filename)
        candidates.append(exe_dir / "assets" / filename)
    candidates.append(Path(__file__).resolve().parent.parent.parent / "assets" / filename)
    for path in candidates:
        if path.exists():
            return path
    return candidates[-1]


# Warna indikator status (digunakan pada pewarnaan sel tabel & badge)
COLOR_STOCK_OUT_BG = "#FEE2E2"
COLOR_STOCK_OUT_FG = "#991B1B"
COLOR_STOCK_LOW_BG = "#FEF3C7"
COLOR_STOCK_LOW_FG = "#92400E"
COLOR_STOCK_OK_BG = "#DCFCE7"
COLOR_STOCK_OK_FG = "#166534"
COLOR_INACTIVE_BG = "#E2E8F0"
COLOR_INACTIVE_FG = "#64748B"

COLOR_MOVE_MASUK_FG = "#15803D"
COLOR_MOVE_KELUAR_FG = "#B91C1C"
COLOR_MOVE_OPNAME_FG = "#1D4ED8"
COLOR_MOVE_RUSAK_FG = "#C2410C"


def format_rupiah(amount: Union[int, float]) -> str:
    """Memformat angka ke format Rupiah Indonesia (contoh: Rp 12.500)."""
    value = float(amount)
    negative = value < 0
    abs_val = abs(value)
    if abs_val.is_integer():
        formatted = f"{int(abs_val):,}".replace(",", ".")
    else:
        int_part, dec_part = f"{abs_val:.2f}".split(".")
        formatted = f"{int(int_part):,}".replace(",", ".") + "," + dec_part
    prefix = "-Rp " if negative else "Rp "
    return f"{prefix}{formatted}"


def format_qty(qty: Union[int, float], is_curah: int = 0) -> str:
    """Memformat qty: bilangan bulat untuk non-curah, desimal ringkas untuk curah."""
    value = float(qty)
    if int(is_curah) == 0 and value.is_integer():
        return str(int(value))
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return text if text else "0"


def _build_stylesheet(
    *,
    bg_app: str,
    bg_surface: str,
    bg_alt: str,
    bg_input: str,
    bg_header: str,
    bg_ribbon: str,
    bg_ribbon_hover: str,
    bg_ribbon_checked: str,
    border: str,
    border_strong: str,
    text: str,
    text_muted: str,
    accent: str,
    accent_hover: str,
    table_sel_bg: str,
    table_sel_fg: str,
    table_hdr_bg: str,
    table_hdr_fg: str,
    radius: int,
    table_grid: str,
) -> str:
    return f"""
QWidget {{
    background-color: {bg_app};
    color: {text};
    font-family: "Segoe UI", "Inter", "Tahoma", Arial, sans-serif;
    font-size: 13px;
}}

QMainWindow, QDialog {{
    background-color: {bg_app};
}}

/* === Top Brand & Title Bar === */
QFrame#TopTitleBar {{
    background-color: {bg_header};
    border-bottom: 1px solid {border_strong};
}}

QLabel#AppBrandTitle {{
    color: #FFFFFF;
    font-size: 15px;
    font-weight: 800;
    background: transparent;
}}

QLabel#AppBrandSubtitle {{
    color: #CBD5E1;
    font-size: 11px;
    background: transparent;
}}

QLabel#UserNameLabel {{
    color: #F8FAFC;
    font-weight: 700;
    font-size: 12px;
    background: transparent;
}}

QLabel#RoleBadgeAdmin {{
    background-color: #F59E0B;
    color: #111827;
    font-weight: 800;
    font-size: 10px;
    padding: 3px 8px;
    border-radius: 10px;
}}

QLabel#RoleBadgeKasir {{
    background-color: #38BDF8;
    color: #0F172A;
    font-weight: 800;
    font-size: 10px;
    padding: 3px 8px;
    border-radius: 10px;
}}

/* === Top Ribbon Toolbar === */
QFrame#RibbonBar {{
    background-color: {bg_ribbon};
    border-bottom: 1px solid {border_strong};
}}

QPushButton[ribbonButton="true"] {{
    background-color: transparent;
    color: {text};
    border: 1px solid transparent;
    border-radius: {radius}px;
    padding: 6px 12px;
    font-weight: 700;
    font-size: 12px;
    min-height: 24px;
}}

QPushButton[ribbonButton="true"]:hover {{
    background-color: {bg_ribbon_hover};
    border-color: {border_strong};
}}

QPushButton[ribbonButton="true"]:checked {{
    background-color: {bg_ribbon_checked};
    color: #FFFFFF;
    border: 1px solid {accent};
}}

QPushButton[topQuickBtn="true"] {{
    background-color: rgba(255, 255, 255, 0.14);
    color: #F8FAFC;
    border: 1px solid rgba(255, 255, 255, 0.25);
    border-radius: {radius}px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 700;
    min-height: 20px;
}}

QPushButton[topQuickBtn="true"]:hover {{
    background-color: rgba(255, 255, 255, 0.24);
}}

QPushButton[topQuickBtn="true"]:checked {{
    background-color: #16A34A;
    border-color: #22C55E;
    color: #FFFFFF;
}}

/* === Cards & Frames === */
QFrame#Card {{
    background-color: {bg_surface};
    border: 1px solid {border};
    border-radius: {radius}px;
}}

QFrame#LedTotalBox {{
    background-color: #020617;
    border: 2px solid #22C55E;
    border-radius: {radius + 2}px;
}}

QLabel#LedTitleLabel {{
    color: #94A3B8;
    font-size: 11px;
    font-weight: 800;
    background: transparent;
}}

QLabel#LedTotalValue {{
    color: #4ADE80;
    font-family: "Consolas", "Courier New", monospace;
    font-size: 32px;
    font-weight: 800;
    background: transparent;
}}

QLabel#LedMetaLabel {{
    color: #CBD5E1;
    font-size: 11px;
    font-weight: 600;
    background: transparent;
}}

/* === Typography === */
QLabel#PageTitle {{
    font-size: 18px;
    font-weight: 800;
    color: {text};
    background: transparent;
}}

QLabel#SectionTitle {{
    font-size: 14px;
    font-weight: 800;
    color: {text};
    background: transparent;
}}

QLabel#MutedLabel {{
    color: {text_muted};
    font-size: 12px;
    background: transparent;
}}

QLabel#ErrorLabel {{
    color: #EF4444;
    font-weight: 700;
    background: transparent;
}}

QLabel#LowStockBanner {{
    background-color: {COLOR_STOCK_LOW_BG};
    color: {COLOR_STOCK_LOW_FG};
    border: 1px solid #F59E0B;
    border-radius: {radius}px;
    padding: 7px 12px;
    font-weight: 700;
}}

QLabel#CriticalStockBanner {{
    background-color: {COLOR_STOCK_OUT_BG};
    color: {COLOR_STOCK_OUT_FG};
    border: 1px solid #EF4444;
    border-radius: {radius}px;
    padding: 7px 12px;
    font-weight: 700;
}}

/* === GroupBox === */
QGroupBox {{
    background-color: {bg_surface};
    border: 1px solid {border};
    border-radius: {radius}px;
    margin-top: 12px;
    padding: 12px 10px 10px 10px;
    font-weight: 700;
    color: {text};
}}

QGroupBox::title {{
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 6px;
    background-color: {bg_surface};
}}

/* === Inputs === */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit, QTextEdit {{
    background-color: {bg_input};
    color: {text};
    border: 1px solid {border_strong};
    border-radius: {radius}px;
    padding: 5px 8px;
    min-height: 20px;
    selection-background-color: {accent};
    selection-color: #FFFFFF;
}}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QDateEdit:focus, QTextEdit:focus {{
    border: 2px solid {accent};
}}

QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{
    background-color: {bg_alt};
    color: {text_muted};
}}

QComboBox QAbstractItemView {{
    background-color: {bg_surface};
    color: {text};
    selection-background-color: {accent};
    selection-color: #FFFFFF;
    border: 1px solid {border_strong};
}}

QCheckBox {{
    background: transparent;
    color: {text};
    spacing: 6px;
}}

/* === Buttons === */
QPushButton {{
    background-color: {bg_surface};
    color: {text};
    border: 1px solid {border_strong};
    border-radius: {radius}px;
    padding: 6px 12px;
    font-weight: 700;
    min-height: 22px;
}}

QPushButton:hover {{
    background-color: {bg_ribbon_hover};
    border-color: {accent};
}}

QPushButton:disabled {{
    opacity: 0.5;
    color: {text_muted};
    background-color: {bg_alt};
}}

QPushButton#PrimaryButton {{
    background-color: {accent};
    color: #FFFFFF;
    border: 1px solid {accent_hover};
}}

QPushButton#PrimaryButton:hover {{
    background-color: {accent_hover};
}}

QPushButton#SuccessButton {{
    background-color: #16A34A;
    color: #FFFFFF;
    border: 1px solid #15803D;
}}

QPushButton#SuccessButton:hover {{
    background-color: #15803D;
}}

QPushButton#WarningButton {{
    background-color: #D97706;
    color: #FFFFFF;
    border: 1px solid #B45309;
}}

QPushButton#WarningButton:hover {{
    background-color: #B45309;
}}

QPushButton#DangerButton {{
    background-color: #DC2626;
    color: #FFFFFF;
    border: 1px solid #B91C1C;
}}

QPushButton#DangerButton:hover {{
    background-color: #B91C1C;
}}

QPushButton[methodButton="true"] {{
    background-color: {bg_alt};
    color: {text};
    border: 1px solid {border_strong};
    font-weight: 700;
}}

QPushButton[methodButton="true"]:checked {{
    background-color: {accent};
    color: #FFFFFF;
    border: 1px solid {accent_hover};
}}

QPushButton[quickItemButton="true"] {{
    background-color: {bg_surface};
    color: {text};
    border: 1px solid {border_strong};
    border-radius: {radius}px;
    text-align: left;
    padding: 6px 8px;
    font-size: 12px;
    font-weight: 700;
}}

QPushButton[quickItemButton="true"]:hover {{
    background-color: {table_sel_bg};
    color: {table_sel_fg};
    border-color: {accent};
}}

QPushButton[catPill="true"] {{
    background-color: {bg_alt};
    color: {text};
    border: 1px solid {border};
    border-radius: 12px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 700;
    min-height: 18px;
}}

QPushButton[catPill="true"]:checked {{
    background-color: {accent};
    color: #FFFFFF;
    border-color: {accent};
}}

QPushButton[numpadBtn="true"] {{
    background-color: {bg_surface};
    color: {text};
    border: 1px solid {border_strong};
    border-radius: {radius}px;
    font-size: 14px;
    font-weight: 800;
    min-height: 30px;
    padding: 2px 4px;
}}

QPushButton[numpadBtn="true"]:hover {{
    background-color: {table_sel_bg};
    border-color: {accent};
}}

/* === Tables === */
QTableWidget {{
    background-color: {bg_surface};
    alternate-background-color: {bg_alt};
    color: {text};
    border: 1px solid {border_strong};
    gridline-color: {table_grid};
    selection-background-color: {table_sel_bg};
    selection-color: {table_sel_fg};
    border-radius: {radius}px;
}}

QHeaderView::section {{
    background-color: {table_hdr_bg};
    color: {table_hdr_fg};
    border: none;
    border-right: 1px solid {border};
    border-bottom: 1px solid {border_strong};
    padding: 6px 8px;
    font-weight: 800;
    font-size: 12px;
}}

/* === Tabs === */
QTabWidget::pane {{
    background-color: {bg_surface};
    border: 1px solid {border_strong};
    border-radius: {radius}px;
    top: -1px;
}}

QTabBar::tab {{
    background-color: {bg_alt};
    color: {text_muted};
    border: 1px solid {border};
    border-bottom: none;
    border-top-left-radius: {radius}px;
    border-top-right-radius: {radius}px;
    padding: 7px 14px;
    margin-right: 3px;
    font-weight: 700;
}}

QTabBar::tab:selected {{
    background-color: {bg_surface};
    color: {accent};
    border-color: {border_strong};
    border-bottom: 2px solid {accent};
}}

/* === ScrollArea & StatusBar === */
QScrollArea {{
    border: none;
    background-color: transparent;
}}

QStatusBar {{
    background-color: {bg_ribbon};
    color: {text_muted};
    border-top: 1px solid {border};
    font-size: 11px;
    font-weight: 600;
}}
"""


THEME_STYLESHEETS: dict[str, str] = {
    "clean_retail": _build_stylesheet(
        bg_app="#F1F5F9",
        bg_surface="#FFFFFF",
        bg_alt="#F8FAFC",
        bg_input="#FFFFFF",
        bg_header="#0F172A",
        bg_ribbon="#FFFFFF",
        bg_ribbon_hover="#EFF6FF",
        bg_ribbon_checked="#2563EB",
        border="#CBD5E1",
        border_strong="#94A3B8",
        text="#0F172A",
        text_muted="#475569",
        accent="#2563EB",
        accent_hover="#1D4ED8",
        table_sel_bg="#DBEAFE",
        table_sel_fg="#1E3A8A",
        table_hdr_bg="#EFF6FF",
        table_hdr_fg="#1E3A8A",
        radius=6,
        table_grid="#E2E8F0",
    ),
    "dark_pos": _build_stylesheet(
        bg_app="#0B1120",
        bg_surface="#1E293B",
        bg_alt="#162033",
        bg_input="#0F172A",
        bg_header="#020617",
        bg_ribbon="#111827",
        bg_ribbon_hover="#1F2937",
        bg_ribbon_checked="#2563EB",
        border="#334155",
        border_strong="#475569",
        text="#F8FAFC",
        text_muted="#94A3B8",
        accent="#3B82F6",
        accent_hover="#2563EB",
        table_sel_bg="#1E3A8A",
        table_sel_fg="#F8FAFC",
        table_hdr_bg="#0F172A",
        table_hdr_fg="#93C5FD",
        radius=6,
        table_grid="#334155",
    ),
    "classic_pro": _build_stylesheet(
        bg_app="#DCE6F2",
        bg_surface="#FFFFFF",
        bg_alt="#F1F5F9",
        bg_input="#FFFFFF",
        bg_header="#1E3A8A",
        bg_ribbon="#E2E8F0",
        bg_ribbon_hover="#CBD5E1",
        bg_ribbon_checked="#1D4ED8",
        border="#94A3B8",
        border_strong="#64748B",
        text="#0F172A",
        text_muted="#475569",
        accent="#1D4ED8",
        accent_hover="#1E40AF",
        table_sel_bg="#BFDBFE",
        table_sel_fg="#0F172A",
        table_hdr_bg="#E2E8F0",
        table_hdr_fg="#0F172A",
        radius=2,
        table_grid="#CBD5E1",
    ),
}


def get_theme_stylesheet(theme_name: str = "clean_retail") -> str:
    """Mengembalikan QSS lengkap untuk tema pilihan ('clean_retail', 'dark_pos', 'classic_pro')."""
    return THEME_STYLESHEETS.get(str(theme_name or "").lower(), THEME_STYLESHEETS["clean_retail"])


# Alias kompatibilitas mundur
APP_STYLESHEET = THEME_STYLESHEETS["clean_retail"]
