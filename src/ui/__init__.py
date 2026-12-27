"""Paket antarmuka pengguna desktop Windows (PySide6 / Qt6).

Impor modul widget PySide6 dilakukan secara eksplisit oleh pemanggil agar utilitas
gaya (``styles.py``) tetap dapat diimpor pada lingkungan tanpa PySide6.
"""

from src.ui.styles import APP_STYLESHEET, format_qty, format_rupiah

__all__ = [
    "APP_STYLESHEET",
    "format_qty",
    "format_rupiah",
]
