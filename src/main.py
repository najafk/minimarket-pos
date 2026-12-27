"""Entrypoint utama Aplikasi Kasir (POS) & Inventaris Minimarket Desktop Windows."""

from pathlib import Path
import sys
from typing import Optional

# Pastikan root proyek ada di sys.path saat dijalankan via `python src/main.py`
if not getattr(sys, "frozen", False):
    _ROOT_DIR = Path(__file__).resolve().parent.parent
    if str(_ROOT_DIR) not in sys.path:
        sys.path.insert(0, str(_ROOT_DIR))

from PySide6.QtWidgets import QApplication

from src import database
from src.services.printer_service import DEFAULT_STORE_INFO
from src.ui.login_window import LoginWindow
from src.ui.main_window import MainWindow
from src.ui.styles import APP_STYLESHEET

# === Konfigurasi Toko & Printer Thermal ===
# Ubah `mode` menjadi "usb" dan isi `usb_vendor_id` & `usb_product_id` (format hex,
# misal 0x0416 dan 0x5011) saat dijalankan di PC kasir Windows dengan printer thermal USB.
PRINTER_CONFIG: dict = {
    "mode": "simulate",  # "simulate" (simpan ke data/receipts/*.txt) atau "usb"
    "paper_width": 58,   # 58 (58mm, 32 char/baris) atau 80 (80mm, 48 char/baris)
    "usb_vendor_id": None,
    "usb_product_id": None,
    "store_info": {
        **DEFAULT_STORE_INFO,
    },
}


def _configure_runtime_paths() -> None:
    """Saat dijalankan sebagai .exe PyInstaller, simpan folder data/ di samping file .exe."""
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        database.BASE_DIR = exe_dir
        database.DATA_DIR = exe_dir / "data"
        database.DB_PATH = database.DATA_DIR / "supermarket.db"


class AppController:
    """Mengelola transisi antara jendela Login dan MainWindow."""

    def __init__(self, printer_config: Optional[dict] = None) -> None:
        self.printer_config = printer_config or dict(PRINTER_CONFIG)
        self.login_window = LoginWindow()
        self.main_window: Optional[MainWindow] = None
        self.login_window.login_successful.connect(self._on_login_success)

    def start(self) -> None:
        self.login_window.show()

    def _on_login_success(self, user: dict) -> None:
        self.main_window = MainWindow(
            current_user=user,
            printer_config=self.printer_config,
        )
        self.main_window.logout_requested.connect(self._on_logout)
        self.login_window.hide()
        self.main_window.show()

    def _on_logout(self) -> None:
        if self.main_window is not None:
            self.main_window.close()
            self.main_window.deleteLater()
            self.main_window = None
        self.login_window.reset_form()
        self.login_window.show()


def main() -> int:
    _configure_runtime_paths()
    database.init_db()
    database.seed_data()

    app = QApplication(sys.argv)
    app.setApplicationName("Kasir Minimarket")
    app.setStyleSheet(APP_STYLESHEET)

    controller = AppController(printer_config=PRINTER_CONFIG)
    controller.start()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
