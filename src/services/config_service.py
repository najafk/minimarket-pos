"""Layanan konfigurasi toko, printer thermal, & laci kasir berbasis `data/config.json`.

Memungkinkan pengguna versi .exe Windows mengubah nama/alamat toko, mode printer
(Simulasi / Printer Windows / USB python-escpos), mode gabungan Print + Buka Laci Kasir
(RJ11), Pin Laci (Pin 2 / Pin 5), dan preferensi suara QRIS langsung dari GUI.
"""

import json
from pathlib import Path
from typing import Any, Optional, Union

from src import database

VALID_PRINTER_MODES = ("simulate", "windows", "usb")
VALID_DRAWER_MODES = ("print_only", "print_and_drawer", "drawer_only")
VALID_DRAWER_TRIGGERS = ("cash_only", "all")

DEFAULT_CONFIG: dict[str, Any] = {
    "mode": "simulate",
    "windows_printer_name": "",
    "paper_width": 58,
    "usb_vendor_id": None,
    "usb_product_id": None,
    "drawer_mode": "print_only",
    "cash_drawer_pin": 2,
    "cash_drawer_trigger": "cash_only",
    "qris_sound_enabled": True,
    "store_info": {
        "nama": "TOKO SAYA",
        "alamat": "",
        "telepon": "",
        "footer": "Terima kasih atas kunjungan Anda!",
    },
}


def get_config_path(config_path: Optional[Union[str, Path]] = None) -> Path:
    """Mengembalikan lokasi file konfigurasi JSON aktif."""
    if config_path is not None:
        return Path(config_path)
    return database.DATA_DIR / "config.json"


def parse_usb_id(raw: Any) -> Optional[int]:
    """Mengubah input string hex/desimal (mis. '0x0416' atau '1046') menjadi int atau None."""
    if raw is None:
        return None
    if isinstance(raw, bool):
        raise ValueError("USB ID tidak valid.")
    if isinstance(raw, int):
        if raw < 0 or raw > 0xFFFF:
            raise ValueError("USB ID harus berada di rentang 0x0000 sampai 0xFFFF.")
        return raw

    text = str(raw).strip()
    if not text:
        return None
    try:
        value = int(text, 16) if text.lower().startswith("0x") else int(text, 10)
    except ValueError:
        try:
            value = int(text, 16)
        except ValueError as exc:
            raise ValueError(
                f"Format USB ID tidak valid: '{text}'. Gunakan format hex seperti 0x0416."
            ) from exc

    if value < 0 or value > 0xFFFF:
        raise ValueError("USB ID harus berada di rentang 0x0000 sampai 0xFFFF.")
    return value


def format_usb_id(value: Optional[int]) -> str:
    """Memformat integer USB ID menjadi string hex 4-digit (mis. '0x0416')."""
    if value is None:
        return ""
    return f"0x{int(value):04X}"


def load_config(config_path: Optional[Union[str, Path]] = None) -> dict[str, Any]:
    """Memuat konfigurasi aplikasi dari file JSON dengan fallback aman ke nilai bawaan."""
    path = get_config_path(config_path)
    merged: dict[str, Any] = {
        **DEFAULT_CONFIG,
        "store_info": dict(DEFAULT_CONFIG["store_info"]),
    }

    if not path.exists():
        return merged

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return merged
    except (OSError, ValueError):
        return merged

    mode = str(raw.get("mode", merged["mode"])).lower()
    merged["mode"] = mode if mode in VALID_PRINTER_MODES else "simulate"

    merged["windows_printer_name"] = str(raw.get("windows_printer_name") or "").strip()

    try:
        paper_width = int(raw.get("paper_width", merged["paper_width"]))
    except (TypeError, ValueError):
        paper_width = 58
    merged["paper_width"] = paper_width if paper_width in (58, 80) else 58

    for key in ("usb_vendor_id", "usb_product_id"):
        try:
            merged[key] = parse_usb_id(raw.get(key))
        except ValueError:
            merged[key] = None

    drawer_mode = str(raw.get("drawer_mode", merged["drawer_mode"])).lower()
    merged["drawer_mode"] = (
        drawer_mode if drawer_mode in VALID_DRAWER_MODES else "print_only"
    )

    try:
        pin = int(raw.get("cash_drawer_pin", merged["cash_drawer_pin"]))
    except (TypeError, ValueError):
        pin = 2
    merged["cash_drawer_pin"] = pin if pin in (2, 5) else 2

    trigger = str(raw.get("cash_drawer_trigger", merged["cash_drawer_trigger"])).lower()
    merged["cash_drawer_trigger"] = (
        trigger if trigger in VALID_DRAWER_TRIGGERS else "cash_only"
    )

    merged["qris_sound_enabled"] = bool(raw.get("qris_sound_enabled", True))

    raw_store = raw.get("store_info")
    if isinstance(raw_store, dict):
        for s_key in ("nama", "alamat", "telepon", "footer"):
            if s_key in raw_store and raw_store[s_key] is not None:
                merged["store_info"][s_key] = str(raw_store[s_key]).strip()

    return merged


def save_config(
    config: dict[str, Any],
    config_path: Optional[Union[str, Path]] = None,
) -> Path:
    """Menyimpan konfigurasi aplikasi secara aman ke `data/config.json`."""
    path = get_config_path(config_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    mode = str(config.get("mode", "simulate")).lower()
    if mode not in VALID_PRINTER_MODES:
        raise ValueError("Mode printer harus 'simulate', 'windows', atau 'usb'.")

    paper_width = int(config.get("paper_width", 58))
    if paper_width not in (58, 80):
        raise ValueError("Lebar kertas printer harus 58 atau 80.")

    drawer_mode = str(config.get("drawer_mode", "print_only")).lower()
    if drawer_mode not in VALID_DRAWER_MODES:
        raise ValueError(
            "drawer_mode harus 'print_only', 'print_and_drawer', atau 'drawer_only'."
        )

    cash_drawer_pin = int(config.get("cash_drawer_pin", 2))
    if cash_drawer_pin not in (2, 5):
        raise ValueError("Pin laci kasir RJ11 harus 2 atau 5.")

    cash_drawer_trigger = str(config.get("cash_drawer_trigger", "cash_only")).lower()
    if cash_drawer_trigger not in VALID_DRAWER_TRIGGERS:
        raise ValueError("cash_drawer_trigger harus 'cash_only' atau 'all'.")

    raw_store = config.get("store_info") or {}
    store_nama = str(raw_store.get("nama") or "TOKO SAYA").strip() or "TOKO SAYA"

    payload: dict[str, Any] = {
        "mode": mode,
        "windows_printer_name": str(config.get("windows_printer_name") or "").strip(),
        "paper_width": paper_width,
        "usb_vendor_id": parse_usb_id(config.get("usb_vendor_id")),
        "usb_product_id": parse_usb_id(config.get("usb_product_id")),
        "drawer_mode": drawer_mode,
        "cash_drawer_pin": cash_drawer_pin,
        "cash_drawer_trigger": cash_drawer_trigger,
        "qris_sound_enabled": bool(config.get("qris_sound_enabled", True)),
        "store_info": {
            "nama": store_nama,
            "alamat": str(raw_store.get("alamat") or "").strip(),
            "telepon": str(raw_store.get("telepon") or "").strip(),
            "footer": str(
                raw_store.get("footer") or "Terima kasih atas kunjungan Anda!"
            ).strip(),
        },
    }

    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return path
