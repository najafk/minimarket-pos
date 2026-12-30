"""Entrypoint utama Aplikasi Kasir (POS) & Inventaris Minimarket Desktop Windows.

Saat instalasi pertama (database belum memiliki akun pengguna), aplikasi selalu
mulai dalam keadaan 100% kosong (tanpa data dummy) dan menampilkan Pengaturan Awal
untuk mengisi nama toko serta membuat akun Admin pertama.
"""

from datetime import datetime
import faulthandler
import os
from pathlib import Path
import sys
import threading
import traceback
from typing import Optional

# Pastikan root proyek ada di sys.path saat dijalankan via `python src/main.py`
if not getattr(sys, "frozen", False):
    _ROOT_DIR = Path(__file__).resolve().parent.parent
    if str(_ROOT_DIR) not in sys.path:
        sys.path.insert(0, str(_ROOT_DIR))

from PySide6.QtCore import QThread
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from src import database
from src.services import config_service
from src.ui.login_window import LoginWindow
from src.ui.main_window import MainWindow
from src.ui.setup_dialog import SetupWizardDialog
from src.ui.styles import get_asset_path, get_theme_stylesheet

_CRASH_LOG_FH = None


def _is_writable_dir(directory: Path) -> bool:
    """Memeriksa apakah folder target dapat ditulis oleh pengguna Windows saat ini."""
    try:
        directory.mkdir(parents=True, exist_ok=True)
        probe = directory / ".write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def _configure_runtime_paths() -> None:
    """Mengatur folder `data/` saat dijalankan sebagai .exe PyInstaller.

    Prioritas: folder `data/` di samping `.exe`. Jika folder instalasi bersifat
    read-only (mis. Program Files), otomatis dialihkan ke `%LOCALAPPDATA%\\KasirMinimarket\\data`
    agar database SQLite tidak pernah gagal karena izin tulis.
    """
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        preferred_data = exe_dir / "data"
        if _is_writable_dir(preferred_data):
            data_dir = preferred_data
        else:
            local_app_data = os.environ.get("LOCALAPPDATA")
            fallback_root = (
                Path(local_app_data) / "KasirMinimarket"
                if local_app_data
                else (Path.home() / "KasirMinimarket")
            )
            data_dir = fallback_root / "data"
            data_dir.mkdir(parents=True, exist_ok=True)

        database.BASE_DIR = exe_dir
        database.DATA_DIR = data_dir
        database.DB_PATH = data_dir / "supermarket.db"


def _write_error_log(tb_text: str) -> None:
    try:
        log_path = database.DATA_DIR / "error.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(f"\n[{datetime.now().isoformat(timespec='seconds')}]\n{tb_text}\n")
    except OSError:
        pass


def _install_exception_hook() -> None:
    """Mencatat error Python/thread & crash native ke `data/error.log` / `data/crash.log` secara thread-safe."""
    global _CRASH_LOG_FH
    try:
        crash_path = database.DATA_DIR / "crash.log"
        crash_path.parent.mkdir(parents=True, exist_ok=True)
        _CRASH_LOG_FH = crash_path.open("a", encoding="utf-8")
        faulthandler.enable(file=_CRASH_LOG_FH, all_threads=True)
    except OSError:
        pass

    def _handle_exception(exc_type, exc_value, exc_tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return

        tb_text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        _write_error_log(tb_text)

        app = QApplication.instance()
        # PENTING: QMessageBox hanya boleh dipanggil dari GUI thread agar tidak memicu native crash/force-close
        if app is not None and QThread.currentThread() == app.thread():
            QMessageBox.critical(
                None,
                "Terjadi Kesalahan Aplikasi",
                (
                    f"Terjadi kesalahan tak terduga:\n{exc_value}\n\n"
                    f"Detail teknis disimpan di:\n{database.DATA_DIR / 'error.log'}"
                ),
            )
        else:
            sys.__excepthook__(exc_type, exc_value, exc_tb)

    def _handle_thread_exception(args: threading.ExceptHookArgs) -> None:
        if args.exc_type is SystemExit:
            return
        tb_text = "".join(
            traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)
        )
        _write_error_log(f"[Thread: {getattr(args.thread, 'name', 'unknown')}]\n{tb_text}")

    sys.excepthook = _handle_exception
    threading.excepthook = _handle_thread_exception


class AppController:
    """Mengelola transisi antara Setup Awal (install baru), Login, dan MainWindow."""

    def __init__(self, printer_config: Optional[dict] = None) -> None:
        self.printer_config = printer_config or config_service.load_config()
        store_name = str(
            (self.printer_config.get("store_info") or {}).get("nama") or "MINIMARKET POS"
        )
        self.login_window = LoginWindow(store_name=store_name)
        self.main_window: Optional[MainWindow] = None
        self.login_window.login_successful.connect(self._on_login_success)

    def start(self) -> bool:
        """Memulai aplikasi. Mengembalikan False jika pengguna membatalkan setup awal."""
        if not database.has_any_user():
            wizard = SetupWizardDialog()
            if wizard.exec() != QDialog.DialogCode.Accepted or wizard.created_user is None:
                return False
            if wizard.saved_config is not None:
                self.printer_config = wizard.saved_config
                store_name = str(
                    (self.printer_config.get("store_info") or {}).get("nama")
                    or "MINIMARKET POS"
                )
                self.login_window.set_store_name(store_name)
            self._on_login_success(wizard.created_user)
            return True

        self.login_window.show()
        return True

    def _on_login_success(self, user: dict) -> None:
        self.printer_config = config_service.load_config()
        self.main_window = MainWindow(
            current_user=user,
            printer_config=self.printer_config,
        )
        self.main_window.logout_requested.connect(self._on_logout)
        self.main_window.config_changed.connect(self._on_config_changed)
        self.login_window.hide()
        self.main_window.showMaximized()

    def _on_config_changed(self, new_config: dict) -> None:
        self.printer_config = new_config
        store_name = str(
            (new_config.get("store_info") or {}).get("nama") or "MINIMARKET POS"
        )
        self.login_window.set_store_name(store_name)

    def _on_logout(self) -> None:
        if self.main_window is not None:
            self.main_window.close()
            self.main_window.deleteLater()
            self.main_window = None
        self.login_window.reset_form()
        self.login_window.show()


def _set_windows_app_id() -> None:
    """Mengatur AppUserModelID Windows agar ikon Taskbar selalu memakai logo KasirKita."""
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "KasirKita.MinimarketPOS.Desktop"
            )
        except Exception:
            pass


def main() -> int:
    _set_windows_app_id()
    _configure_runtime_paths()
    database.init_db()

    app = QApplication(sys.argv)
    app.setApplicationName("KasirKita - Kasir Minimarket")
    icon_ico = get_asset_path("app_icon.ico")
    icon_png = get_asset_path("app_icon.png")
    if icon_ico.exists():
        app.setWindowIcon(QIcon(str(icon_ico)))
    elif icon_png.exists():
        app.setWindowIcon(QIcon(str(icon_png)))

    runtime_config = config_service.load_config()
    app.setStyleSheet(get_theme_stylesheet(str(runtime_config.get("theme", "clean_retail"))))
    _install_exception_hook()

    controller = AppController(printer_config=runtime_config)
    if not controller.start():
        return 0
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
