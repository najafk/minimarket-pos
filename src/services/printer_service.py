"""Layanan cetak struk thermal 58mm/80mm & buka laci kasir (Cash Drawer RJ11).

Mendukung 3 mode koneksi perangkat:
1. ``simulate`` : Menyimpan teks struk & log laci kasir ke folder ``data/receipts/``.
2. ``windows``  : Mengirim perintah RAW ESC/POS langsung ke Printer Windows (``winspool.drv``)
                  sehingga tidak memerlukan Zadig/VID/PID dan langsung mendukung laci RJ11.
3. ``usb``      : Mengirim perintah langsung lewat USB ``python-escpos`` (VID/PID).
"""

import ctypes
from datetime import datetime
from pathlib import Path
import subprocess
import sys
import textwrap
from typing import Any, Optional, Sequence, Union

from src import database

PAPER_CHAR_WIDTHS: dict[int, int] = {
    58: 32,
    80: 48,
}

DEFAULT_STORE_INFO: dict[str, str] = {
    "nama": "MINIMARKET BERKAH",
    "alamat": "Jl. Raya Minimarket No. 1",
    "telepon": "Telp: 0812-0000-0000",
    "footer": "Terima kasih atas kunjungan Anda!\nBarang yg dibeli tdk dpt ditukar",
}

# Perintah ESC/POS standar Epson/Xprinter/Panda/VSC/Eppos
ESCPOS_INIT: bytes = b"\x1b@"
ESCPOS_CUT_PARTIAL: bytes = b"\x1dV\x42\x00"
ESCPOS_DRAWER_PIN_2: bytes = b"\x1bp\x00\x19\xfa"  # ESC p 0 25 250 (Pin 2, standar)
ESCPOS_DRAWER_PIN_5: bytes = b"\x1bp\x01\x19\xfa"  # ESC p 1 25 250 (Pin 5, alternatif)

_LAST_RECEIPT: Optional[dict[str, Any]] = None


def build_cash_drawer_pulse(pin: int = 2) -> bytes:
    """Mengembalikan byte ESC/POS standar untuk memicu pembukaan laci kasir RJ11."""
    if int(pin) == 2:
        return ESCPOS_DRAWER_PIN_2
    if int(pin) == 5:
        return ESCPOS_DRAWER_PIN_5
    raise ValueError(f"Pin laci kasir tidak valid: {pin}. Gunakan 2 atau 5.")


def list_windows_printers() -> list[str]:
    """Mengambil daftar nama printer yang terpasang di Windows (aman di OS non-Windows)."""
    if not sys.platform.startswith("win"):
        return []
    try:
        proc = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-WindowStyle",
                "Hidden",
                "-Command",
                "Get-Printer | Select-Object -ExpandProperty Name",
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode != 0:
            return []
        return [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    except Exception:
        return []


def _send_raw_windows_printer(
    printer_name: str,
    raw_bytes: bytes,
    doc_name: str = "KasirMinimarket",
) -> None:
    """Mengirim byte RAW ESC/POS ke Printer Windows memakai winspool.drv bawaan OS."""
    if not sys.platform.startswith("win"):
        raise RuntimeError(
            "Mode Printer Windows hanya tersedia saat aplikasi dijalankan di PC Windows."
        )
    cleaned_name = str(printer_name or "").strip()
    if not cleaned_name:
        raise ValueError("Nama Printer Windows belum dipilih.")

    class _DocInfo1W(ctypes.Structure):
        _fields_ = [
            ("pDocName", ctypes.c_wchar_p),
            ("pOutputFile", ctypes.c_wchar_p),
            ("pDatatype", ctypes.c_wchar_p),
        ]

    winspool = ctypes.WinDLL("winspool.drv", use_last_error=True)  # type: ignore[attr-defined]
    handle = ctypes.c_void_p()

    if not winspool.OpenPrinterW(ctypes.c_wchar_p(cleaned_name), ctypes.byref(handle), None):
        err_code = ctypes.get_last_error()
        raise RuntimeError(
            f"Printer Windows '{cleaned_name}' tidak dapat dibuka (kode {err_code})."
        )

    doc_started = False
    page_started = False
    try:
        doc_info = _DocInfo1W(
            pDocName=doc_name,
            pOutputFile=None,
            pDatatype="RAW",
        )
        job_id = winspool.StartDocPrinterW(handle, 1, ctypes.byref(doc_info))
        if job_id == 0:
            err_code = ctypes.get_last_error()
            raise RuntimeError(f"StartDocPrinter gagal (kode {err_code}).")
        doc_started = True

        if not winspool.StartPagePrinter(handle):
            err_code = ctypes.get_last_error()
            raise RuntimeError(f"StartPagePrinter gagal (kode {err_code}).")
        page_started = True

        written = ctypes.c_uint32(0)
        buf = ctypes.create_string_buffer(raw_bytes, len(raw_bytes))
        if not winspool.WritePrinter(handle, buf, len(raw_bytes), ctypes.byref(written)):
            err_code = ctypes.get_last_error()
            raise RuntimeError(f"WritePrinter gagal (kode {err_code}).")
    finally:
        if page_started:
            winspool.EndPagePrinter(handle)
        if doc_started:
            winspool.EndDocPrinter(handle)
        winspool.ClosePrinter(handle)


def _format_money(value: float) -> str:
    rounded = round(float(value))
    sign = "-" if rounded < 0 else ""
    return f"{sign}{abs(rounded):,}".replace(",", ".")


def _format_qty(value: float) -> str:
    num = float(value)
    if num.is_integer():
        return str(int(num))
    text = f"{num:.3f}".rstrip("0").rstrip(".")
    return text if text != "-0" else "0"


def _center_wrapped(text: str, width: int) -> list[str]:
    lines: list[str] = []
    for raw_line in str(text).splitlines():
        cleaned = raw_line.strip()
        if not cleaned:
            continue
        for chunk in textwrap.wrap(cleaned, width=width, break_long_words=True):
            lines.append(chunk.center(width).rstrip())
    return lines


def _lr_line(left: str, right: str, width: int) -> str:
    right_str = str(right)
    if len(right_str) >= width:
        return right_str[:width]
    max_left = width - len(right_str) - 1
    left_str = str(left)
    if max_left <= 0:
        return right_str.rjust(width)
    if len(left_str) > max_left:
        left_str = (
            left_str[: max(1, max_left - 1)] + "." if max_left > 1 else left_str[:1]
        )
    gap = width - len(left_str) - len(right_str)
    return f"{left_str}{' ' * gap}{right_str}"


def format_receipt_text(
    transaction_data: dict,
    items: Sequence[dict],
    store_info: Optional[dict] = None,
    paper_width: int = 58,
) -> str:
    """Memformat data transaksi menjadi teks struk thermal 58mm (32 char) atau 80mm (48 char)."""
    if paper_width not in PAPER_CHAR_WIDTHS:
        raise ValueError(
            f"paper_width tidak didukung: {paper_width}. Gunakan 58 atau 80."
        )

    width = PAPER_CHAR_WIDTHS[paper_width]
    info = {**DEFAULT_STORE_INFO, **(store_info or {})}

    lines: list[str] = []
    sep_double = "=" * width
    sep_single = "-" * width

    # === Header Toko ===
    lines.extend(_center_wrapped(str(info.get("nama", "MINIMARKET")).upper(), width))
    if info.get("alamat"):
        lines.extend(_center_wrapped(str(info["alamat"]), width))
    if info.get("telepon"):
        lines.extend(_center_wrapped(str(info["telepon"]), width))
    lines.append(sep_double)

    # === Metadata Struk ===
    nomor_struk = str(transaction_data.get("nomor_struk") or "-")
    created_at = str(transaction_data.get("created_at") or "-")
    kasir = str(
        transaction_data.get("kasir_nama")
        or transaction_data.get("user_nama")
        or f"User #{transaction_data.get('user_id', '-')}"
    )
    customer_nama = transaction_data.get("customer_nama")

    lines.append(_lr_line("No:", nomor_struk, width))
    lines.append(_lr_line("Tgl:", created_at, width))
    lines.append(_lr_line("Kasir:", kasir, width))
    if customer_nama:
        lines.append(_lr_line("Plg:", str(customer_nama), width))
    lines.append(sep_single)

    # === Daftar Barang ===
    for item in items:
        nama = str(item.get("nama") or f"Produk #{item.get('product_id', '')}")
        is_grosir = bool(item.get("is_grosir", False))
        display_name = f"{nama} [GROSIR]" if is_grosir else nama

        for wrapped_name in textwrap.wrap(
            display_name, width=width, break_long_words=True
        ):
            lines.append(wrapped_name)

        base_qty = float(item.get("qty", 0.0))
        harga_satuan = float(
            item.get("harga_jual_saat_itu", item.get("harga_satuan", 0.0))
        )
        item_subtotal = float(
            item.get(
                "subtotal",
                round(base_qty * harga_satuan, 2),
            )
        )

        unit_conv = float(item.get("unit_conversion") or 1.0)
        unit_name_val = str(item.get("unit_name") or "").strip()
        unit_qty_raw = item.get("unit_qty")
        if unit_conv != 1.0 and unit_name_val and unit_qty_raw is not None:
            display_qty = float(unit_qty_raw)
            display_satuan = unit_name_val
            display_price = (
                round(item_subtotal / display_qty, 2) if display_qty > 0 else harga_satuan
            )
        else:
            display_qty = base_qty
            display_satuan = str(item.get("satuan") or "").strip()
            display_price = harga_satuan

        qty_str = _format_qty(display_qty)
        qty_part = f"{qty_str} {display_satuan}" if display_satuan else qty_str
        detail_left = f"  {qty_part} x {_format_money(display_price)}"
        detail_right = _format_money(item_subtotal)
        lines.append(_lr_line(detail_left, detail_right, width))

    lines.append(sep_single)

    # === Ringkasan Nominal ===
    subtotal = float(transaction_data.get("subtotal", 0.0))
    diskon = float(transaction_data.get("diskon", 0.0))
    total_harga = float(transaction_data.get("total_harga", 0.0))
    bayar = float(transaction_data.get("bayar", 0.0))
    kembalian = float(transaction_data.get("kembalian", 0.0))
    sisa_utang = float(transaction_data.get("sisa_utang", 0.0))
    metode_raw = str(transaction_data.get("metode_bayar") or "tunai").lower()
    metode_label = {"tunai": "Tunai", "qris": "QRIS", "bon": "Bon"}.get(
        metode_raw, metode_raw.upper()
    )

    lines.append(_lr_line("Subtotal", f"Rp {_format_money(subtotal)}", width))
    lines.append(
        _lr_line(
            "Diskon",
            f"-Rp {_format_money(diskon)}" if diskon > 0 else "Rp 0",
            width,
        )
    )
    lines.append(_lr_line("TOTAL", f"Rp {_format_money(total_harga)}", width))
    lines.append(sep_single)

    payments = transaction_data.get("payments") or []
    is_split = bool(transaction_data.get("is_split")) or len(payments) > 1
    if is_split and payments:
        lines.append(_lr_line("Metode", "SPLIT (GABUNGAN)", width))
        for sp in payments:
            m_lbl = {"tunai": "Tunai", "qris": "QRIS", "bon": "Bon"}.get(
                str(sp.get("metode", "")).lower(), str(sp.get("metode", "")).upper()
            )
            lines.append(_lr_line(f"  {m_lbl}", f"Rp {_format_money(float(sp.get('jumlah', 0.0)))}", width))
    else:
        lines.append(_lr_line("Metode", metode_label, width))
    bayar_label = "Bayar / DP" if metode_raw == "bon" else "Bayar"
    lines.append(_lr_line(bayar_label, f"Rp {_format_money(bayar)}", width))

    if metode_raw == "bon" or sisa_utang > 0:
        lines.append(_lr_line("Sisa Utang", f"Rp {_format_money(sisa_utang)}", width))
    else:
        lines.append(_lr_line("Kembalian", f"Rp {_format_money(kembalian)}", width))

    poin_earned = int(transaction_data.get("poin_earned") or 0)
    poin_redeemed = int(transaction_data.get("poin_redeemed") or 0)
    if poin_earned > 0 or poin_redeemed > 0:
        lines.append(sep_single)
        if poin_redeemed > 0:
            lines.append(_lr_line("Poin Ditukar", f"-{poin_redeemed} poin", width))
        if poin_earned > 0:
            lines.append(_lr_line("Poin Didapat", f"+{poin_earned} poin", width))

    # === Footer ===
    lines.append(sep_double)
    footer_text = info.get("footer") or DEFAULT_STORE_INFO["footer"]
    lines.extend(_center_wrapped(str(footer_text), width))

    return "\n".join(lines) + "\n"


def should_open_drawer_for_transaction(
    transaction_data: dict,
    drawer_mode: str = "print_only",
    trigger: str = "cash_only",
) -> bool:
    """Menentukan apakah laci kasir perlu dibuka otomatis untuk transaksi tertentu."""
    if drawer_mode not in ("print_and_drawer", "drawer_only"):
        return False
    if trigger == "all":
        return True
    payments = transaction_data.get("payments") or []
    for sp in payments:
        if str(sp.get("metode") or "").lower() == "tunai" and float(sp.get("jumlah") or 0.0) > 0:
            return True
    metode = str(transaction_data.get("metode_bayar") or "").lower()
    bayar = float(transaction_data.get("bayar") or 0.0)
    if metode == "tunai":
        return True
    if metode == "bon" and bayar > 0:
        return True
    return False


def open_cash_drawer(
    mode: str = "simulate",
    cash_drawer_pin: int = 2,
    windows_printer_name: Optional[str] = None,
    usb_vendor_id: Optional[int] = None,
    usb_product_id: Optional[int] = None,
    output_dir: Optional[Union[str, Path]] = None,
) -> dict:
    """Mengirim sinyal buka laci kasir (Cash Drawer RJ11 via printer thermal)."""
    if mode not in ("simulate", "windows", "usb"):
        raise ValueError(
            f"Mode printer tidak valid: {mode}. Gunakan 'simulate', 'windows', atau 'usb'."
        )
    pulse = build_cash_drawer_pulse(cash_drawer_pin)

    if mode == "simulate":
        target_dir = (
            Path(output_dir) if output_dir is not None else (database.DATA_DIR / "receipts")
        )
        target_dir.mkdir(parents=True, exist_ok=True)
        log_file = target_dir / "cash_drawer_log.txt"
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with log_file.open("a", encoding="utf-8") as fh:
            fh.write(f"[{stamp}] SIMULASI BUKA LACI KASIR (RJ11 Pin {cash_drawer_pin})\n")
        return {
            "success": True,
            "mode": "simulate",
            "drawer_opened": True,
            "file_path": str(log_file),
            "message": f"Simulasi buka laci kasir (RJ11 Pin {cash_drawer_pin}) dicatat di {log_file}",
        }

    if mode == "windows":
        if not windows_printer_name:
            return {
                "success": False,
                "mode": "windows",
                "drawer_opened": False,
                "file_path": None,
                "message": "Nama Printer Windows belum dipilih di menu Pengaturan.",
            }
        try:
            _send_raw_windows_printer(
                windows_printer_name,
                ESCPOS_INIT + pulse,
                doc_name="Buka Laci Kasir",
            )
            return {
                "success": True,
                "mode": "windows",
                "drawer_opened": True,
                "file_path": None,
                "message": (
                    f"Sinyal buka laci kasir (Pin {cash_drawer_pin}) berhasil dikirim "
                    f"ke printer '{windows_printer_name}'."
                ),
            }
        except Exception as exc:
            return {
                "success": False,
                "mode": "windows",
                "drawer_opened": False,
                "file_path": None,
                "message": f"Gagal membuka laci via Printer Windows '{windows_printer_name}': {exc}",
            }

    # Mode USB (python-escpos)
    if usb_vendor_id is None or usb_product_id is None:
        return {
            "success": False,
            "mode": "usb",
            "drawer_opened": False,
            "file_path": None,
            "message": "USB Vendor ID dan Product ID printer belum dikonfigurasi.",
        }

    try:
        from escpos.printer import Usb  # type: ignore[import-not-found]
    except ImportError:
        return {
            "success": False,
            "mode": "usb",
            "drawer_opened": False,
            "file_path": None,
            "message": "Library python-escpos belum terpasang.",
        }

    printer = None
    try:
        printer = Usb(usb_vendor_id, usb_product_id)
        printer.cashdraw(int(cash_drawer_pin))
        return {
            "success": True,
            "mode": "usb",
            "drawer_opened": True,
            "file_path": None,
            "message": f"Sinyal buka laci kasir (Pin {cash_drawer_pin}) berhasil dikirim via USB.",
        }
    except Exception as exc:
        return {
            "success": False,
            "mode": "usb",
            "drawer_opened": False,
            "file_path": None,
            "message": f"Gagal membuka laci kasir via USB: {exc}",
        }
    finally:
        if printer is not None and hasattr(printer, "close"):
            try:
                printer.close()
            except Exception:
                pass


def print_receipt(
    transaction_data: dict,
    items: Sequence[dict],
    store_info: Optional[dict] = None,
    mode: str = "simulate",
    paper_width: int = 58,
    usb_vendor_id: Optional[int] = None,
    usb_product_id: Optional[int] = None,
    windows_printer_name: Optional[str] = None,
    open_drawer: bool = False,
    cash_drawer_pin: int = 2,
    output_dir: Optional[Union[str, Path]] = None,
) -> dict:
    """Mencetak struk thermal (Simulasi / Printer Windows / USB) + opsional buka laci kasir RJ11."""
    global _LAST_RECEIPT

    if mode not in ("simulate", "windows", "usb"):
        raise ValueError(
            f"Mode printer tidak valid: {mode}. Gunakan 'simulate', 'windows', atau 'usb'."
        )

    receipt_text = format_receipt_text(
        transaction_data=transaction_data,
        items=items,
        store_info=store_info,
        paper_width=paper_width,
    )
    drawer_pulse = build_cash_drawer_pulse(cash_drawer_pin) if open_drawer else b""

    _LAST_RECEIPT = {
        "transaction_data": dict(transaction_data),
        "items": [dict(i) for i in items],
        "store_info": dict(store_info) if store_info is not None else None,
        "paper_width": paper_width,
        "mode": mode,
        "windows_printer_name": windows_printer_name,
        "usb_vendor_id": usb_vendor_id,
        "usb_product_id": usb_product_id,
        "output_dir": output_dir,
    }

    nomor_struk = str(transaction_data.get("nomor_struk") or "STRUK").replace("/", "_")

    if mode == "simulate":
        target_dir = (
            Path(output_dir) if output_dir is not None else (database.DATA_DIR / "receipts")
        )
        target_dir.mkdir(parents=True, exist_ok=True)
        file_path = target_dir / f"{nomor_struk}.txt"
        sim_content = receipt_text
        if open_drawer:
            sim_content += f"[SIMULASI] Sinyal Buka Laci Kasir (RJ11 Pin {cash_drawer_pin})\n"
        file_path.write_text(sim_content, encoding="utf-8")
        drawer_note = (
            f" + simulasi buka laci (Pin {cash_drawer_pin})" if open_drawer else ""
        )
        return {
            "success": True,
            "mode": "simulate",
            "paper_width": paper_width,
            "drawer_opened": bool(open_drawer),
            "file_path": str(file_path),
            "text": receipt_text,
            "message": f"Struk simulasi disimpan ke {file_path}{drawer_note}",
        }

    if mode == "windows":
        if not windows_printer_name:
            return {
                "success": False,
                "mode": "windows",
                "paper_width": paper_width,
                "drawer_opened": False,
                "file_path": None,
                "text": receipt_text,
                "message": "Nama Printer Windows belum dipilih di menu Pengaturan.",
            }
        try:
            raw_payload = (
                ESCPOS_INIT
                + receipt_text.encode("cp437", errors="replace")
                + b"\n\n\n"
                + ESCPOS_CUT_PARTIAL
                + drawer_pulse
            )
            _send_raw_windows_printer(
                windows_printer_name,
                raw_payload,
                doc_name=f"Struk {nomor_struk}",
            )
            drawer_note = (
                f" & laci kasir (Pin {cash_drawer_pin}) dibuka" if open_drawer else ""
            )
            return {
                "success": True,
                "mode": "windows",
                "paper_width": paper_width,
                "drawer_opened": bool(open_drawer),
                "file_path": None,
                "text": receipt_text,
                "message": (
                    f"Struk {nomor_struk} berhasil dicetak ke '{windows_printer_name}'"
                    f"{drawer_note}."
                ),
            }
        except Exception as exc:
            return {
                "success": False,
                "mode": "windows",
                "paper_width": paper_width,
                "drawer_opened": False,
                "file_path": None,
                "text": receipt_text,
                "message": f"Gagal mencetak ke Printer Windows '{windows_printer_name}': {exc}",
            }

    # Mode USB (python-escpos) — aman dari crash jika library / perangkat tidak tersedia
    if usb_vendor_id is None or usb_product_id is None:
        return {
            "success": False,
            "mode": "usb",
            "paper_width": paper_width,
            "drawer_opened": False,
            "file_path": None,
            "text": receipt_text,
            "message": (
                "USB Vendor ID dan Product ID printer belum dikonfigurasi. "
                "Atur di menu Pengaturan → Printer Thermal & Laci Kasir."
            ),
        }

    try:
        from escpos.printer import Usb  # type: ignore[import-not-found]
    except ImportError:
        return {
            "success": False,
            "mode": "usb",
            "paper_width": paper_width,
            "drawer_opened": False,
            "file_path": None,
            "text": receipt_text,
            "message": (
                "Library python-escpos belum terpasang. "
                "Jalankan 'pip install -r requirements.txt' di PC Windows."
            ),
        }

    printer = None
    try:
        printer = Usb(usb_vendor_id, usb_product_id)
        printer.text(receipt_text)
        printer.text("\n\n")
        printer.cut()
        if open_drawer:
            printer.cashdraw(int(cash_drawer_pin))
        drawer_note = (
            f" & laci kasir (Pin {cash_drawer_pin}) dibuka" if open_drawer else ""
        )
        return {
            "success": True,
            "mode": "usb",
            "paper_width": paper_width,
            "drawer_opened": bool(open_drawer),
            "file_path": None,
            "text": receipt_text,
            "message": f"Struk {nomor_struk} berhasil dicetak ke printer thermal USB{drawer_note}.",
        }
    except Exception as exc:
        return {
            "success": False,
            "mode": "usb",
            "paper_width": paper_width,
            "drawer_opened": False,
            "file_path": None,
            "text": receipt_text,
            "message": f"Gagal mencetak ke printer USB: {exc}",
        }
    finally:
        if printer is not None and hasattr(printer, "close"):
            try:
                printer.close()
            except Exception:
                pass


def execute_checkout_hardware(
    transaction_data: dict,
    items: Sequence[dict],
    config: dict,
    output_dir: Optional[Union[str, Path]] = None,
) -> dict:
    """Menjalankan aksi printer thermal & laci kasir sesuai konfigurasi toko saat checkout."""
    global _LAST_RECEIPT

    mode = str(config.get("mode", "simulate"))
    paper_width = int(config.get("paper_width", 58))
    windows_printer_name = config.get("windows_printer_name") or None
    usb_vendor_id = config.get("usb_vendor_id")
    usb_product_id = config.get("usb_product_id")
    store_info = config.get("store_info")
    drawer_mode = str(config.get("drawer_mode", "print_only"))
    pin = int(config.get("cash_drawer_pin", 2))
    trigger = str(config.get("cash_drawer_trigger", "cash_only"))

    open_drawer = should_open_drawer_for_transaction(
        transaction_data, drawer_mode=drawer_mode, trigger=trigger
    )

    if drawer_mode == "drawer_only":
        # Tetap simpan payload struk terakhir agar [F9] Cetak Ulang tetap bisa mencetak jika dibutuhkan
        _LAST_RECEIPT = {
            "transaction_data": dict(transaction_data),
            "items": [dict(i) for i in items],
            "store_info": dict(store_info) if store_info is not None else None,
            "paper_width": paper_width,
            "mode": mode,
            "windows_printer_name": windows_printer_name,
            "usb_vendor_id": usb_vendor_id,
            "usb_product_id": usb_product_id,
            "output_dir": output_dir,
        }
        if open_drawer:
            return open_cash_drawer(
                mode=mode,
                cash_drawer_pin=pin,
                windows_printer_name=windows_printer_name,
                usb_vendor_id=usb_vendor_id,
                usb_product_id=usb_product_id,
                output_dir=output_dir,
            )
        return {
            "success": True,
            "mode": mode,
            "drawer_opened": False,
            "file_path": None,
            "message": "Transaksi disimpan (mode hanya buka laci: laci tidak dibuka untuk metode non-tunai).",
        }

    return print_receipt(
        transaction_data=transaction_data,
        items=items,
        store_info=store_info,
        mode=mode,
        paper_width=paper_width,
        usb_vendor_id=usb_vendor_id,
        usb_product_id=usb_product_id,
        windows_printer_name=windows_printer_name,
        open_drawer=open_drawer,
        cash_drawer_pin=pin,
        output_dir=output_dir,
    )


def get_last_receipt() -> Optional[dict[str, Any]]:
    """Mengembalikan payload struk terakhir yang dicetak pada sesi ini."""
    return _LAST_RECEIPT


def reprint_last_receipt(
    mode: Optional[str] = None,
    paper_width: Optional[int] = None,
    usb_vendor_id: Optional[int] = None,
    usb_product_id: Optional[int] = None,
    windows_printer_name: Optional[str] = None,
    output_dir: Optional[Union[str, Path]] = None,
) -> dict:
    """Mencetak ulang struk terakhir (tanpa membuka laci kasir ulang)."""
    if _LAST_RECEIPT is None:
        return {
            "success": False,
            "mode": mode or "simulate",
            "paper_width": paper_width or 58,
            "drawer_opened": False,
            "file_path": None,
            "text": "",
            "message": "Belum ada struk transaksi terakhir untuk dicetak ulang.",
        }

    return print_receipt(
        transaction_data=_LAST_RECEIPT["transaction_data"],
        items=_LAST_RECEIPT["items"],
        store_info=_LAST_RECEIPT["store_info"],
        mode=mode or _LAST_RECEIPT["mode"],
        paper_width=paper_width or _LAST_RECEIPT["paper_width"],
        usb_vendor_id=(
            usb_vendor_id
            if usb_vendor_id is not None
            else _LAST_RECEIPT["usb_vendor_id"]
        ),
        usb_product_id=(
            usb_product_id
            if usb_product_id is not None
            else _LAST_RECEIPT["usb_product_id"]
        ),
        windows_printer_name=(
            windows_printer_name
            if windows_printer_name is not None
            else _LAST_RECEIPT.get("windows_printer_name")
        ),
        open_drawer=False,
        output_dir=(
            output_dir if output_dir is not None else _LAST_RECEIPT["output_dir"]
        ),
    )


def _fmt_signed_rp(amount: float) -> str:
    val = round(float(amount))
    sign = "-" if val < 0 else ("+" if val > 0 else "")
    formatted = f"{abs(val):,}".replace(",", ".")
    return f"{sign}Rp {formatted}"


def _fmt_rp(amount: float) -> str:
    val = round(float(amount))
    prefix = "-Rp " if val < 0 else "Rp "
    return f"{prefix}{abs(val):,}".replace(",", ".")


def format_shift_report_text(
    shift_data: dict,
    store_info: Optional[dict] = None,
    paper_width: int = 58,
    report_type: Optional[str] = None,
) -> str:
    """Memformat ringkasan shift kasir (X-Report / Z-Report) ke teks struk thermal 58mm/80mm."""
    if paper_width not in PAPER_CHAR_WIDTHS:
        raise ValueError(
            f"paper_width tidak didukung: {paper_width}. Gunakan 58 atau 80."
        )

    width = PAPER_CHAR_WIDTHS[paper_width]
    info = {**DEFAULT_STORE_INFO, **(store_info or {})}
    is_closed = str(shift_data.get("status", "open")) == "closed"
    title = report_type or (
        "Z-REPORT (TUTUP SHIFT)" if is_closed else "X-REPORT (SHIFT AKTIF)"
    )

    sep_double = "=" * width
    sep_single = "-" * width
    lines: list[str] = []

    lines.extend(_center_wrapped(str(info.get("nama", "MINIMARKET")).upper(), width))
    lines.extend(_center_wrapped(title, width))
    lines.append(sep_double)

    lines.append(_lr_line("Shift:", str(shift_data.get("kode_shift") or "-"), width))
    lines.append(_lr_line("Kasir:", str(shift_data.get("kasir_nama") or "-"), width))
    lines.append(_lr_line("Buka:", str(shift_data.get("opened_at") or "-"), width))
    lines.append(
        _lr_line(
            "Tutup:",
            str(shift_data.get("closed_at") or "(Masih Aktif)"),
            width,
        )
    )
    lines.append(sep_single)

    lines.append("RINGKASAN PENJUALAN")
    lines.append(
        _lr_line("Nota Valid:", f"{int(shift_data.get('jumlah_transaksi', 0))} nota", width)
    )
    if int(shift_data.get("jumlah_void", 0)) > 0:
        lines.append(
            _lr_line("Nota Void:", f"{int(shift_data['jumlah_void'])} nota", width)
        )
    if "total_omzet_bersih" in shift_data:
        lines.append(
            _lr_line("Omzet Bersih:", _fmt_rp(shift_data["total_omzet_bersih"]), width)
        )
    lines.append(
        _lr_line("Tunai (+DP):", _fmt_rp(shift_data.get("total_tunai_sistem", 0.0)), width)
    )
    lines.append(
        _lr_line("QRIS:", _fmt_rp(shift_data.get("total_qris_sistem", 0.0)), width)
    )
    lines.append(
        _lr_line("Bon/Piutang:", _fmt_rp(shift_data.get("total_bon_sistem", 0.0)), width)
    )
    lines.append(
        _lr_line(
            "Bayar Bon:",
            _fmt_rp(shift_data.get("total_bayar_bon_tunai", 0.0)),
            width,
        )
    )
    lines.append(sep_single)

    lines.append("ARUS KAS LACI TUNAI")
    lines.append(
        _lr_line("Modal Awal:", _fmt_rp(shift_data.get("modal_awal", 0.0)), width)
    )
    lines.append(
        _lr_line("Kas Masuk:", _fmt_rp(shift_data.get("total_kas_masuk", 0.0)), width)
    )
    lines.append(
        _lr_line(
            "Kas Keluar/Str:",
            f"-{_fmt_rp(shift_data.get('total_kas_keluar', 0.0))}",
            width,
        )
    )
    lines.append(
        _lr_line(
            "Refund Tunai:",
            f"-{_fmt_rp(shift_data.get('total_refund_tunai', 0.0))}",
            width,
        )
    )
    lines.append(sep_double)

    ekspektasi = float(shift_data.get("ekspektasi_tunai", 0.0))
    lines.append(_lr_line("EKSPEKTASI:", _fmt_rp(ekspektasi), width))

    if is_closed and shift_data.get("uang_fisik_akhir") is not None:
        fisik = float(shift_data["uang_fisik_akhir"])
        selisih = float(shift_data.get("selisih", round(fisik - ekspektasi, 2)))
        status_sel = "KLOP" if selisih == 0 else ("LEBIH" if selisih > 0 else "KURANG")
        lines.append(_lr_line("UANG FISIK:", _fmt_rp(fisik), width))
        lines.append(
            _lr_line(f"SELISIH ({status_sel}):", _fmt_signed_rp(selisih), width)
        )

    if shift_data.get("catatan"):
        lines.append(sep_single)
        lines.extend(textwrap.wrap(f"Catatan: {shift_data['catatan']}", width=width))

    lines.append(sep_double)
    lines.extend(_center_wrapped("Paraf Kasir       Paraf Admin", width))
    lines.append("")
    lines.append("")
    lines.extend(_center_wrapped("(__________)     (__________)", width))
    lines.append("")
    return "\n".join(lines) + "\n"


def print_shift_report(
    shift_data: dict,
    config: Optional[dict] = None,
    report_type: Optional[str] = None,
    output_dir: Optional[Union[str, Path]] = None,
) -> dict:
    """Mencetak laporan shift kasir (X-Report / Z-Report) sesuai pengaturan printer aktif."""
    cfg = config or {}
    mode = str(cfg.get("mode", "simulate"))
    paper_width = int(cfg.get("paper_width", 58))
    store_info = cfg.get("store_info")
    windows_printer_name = cfg.get("windows_printer_name") or None
    usb_vendor_id = cfg.get("usb_vendor_id")
    usb_product_id = cfg.get("usb_product_id")

    text = format_shift_report_text(
        shift_data=shift_data,
        store_info=store_info,
        paper_width=paper_width,
        report_type=report_type,
    )
    kode = str(shift_data.get("kode_shift") or "SHIFT").replace("/", "_")
    tag = "Z" if str(shift_data.get("status")) == "closed" else "X"

    if mode == "simulate":
        target_dir = (
            Path(output_dir) if output_dir is not None else (database.DATA_DIR / "receipts")
        )
        target_dir.mkdir(parents=True, exist_ok=True)
        file_path = target_dir / f"{kode}_{tag}Report.txt"
        file_path.write_text(text, encoding="utf-8")
        return {
            "success": True,
            "mode": "simulate",
            "file_path": str(file_path),
            "text": text,
            "message": f"Laporan {tag}-Report disimpan ke {file_path}",
        }

    if mode == "windows":
        if not windows_printer_name:
            return {
                "success": False,
                "mode": "windows",
                "file_path": None,
                "text": text,
                "message": "Nama Printer Windows belum dipilih di menu Pengaturan.",
            }
        try:
            raw_payload = (
                ESCPOS_INIT
                + text.encode("ascii", errors="replace")
                + b"\n\n\n"
                + ESCPOS_CUT_PARTIAL
            )
            _send_raw_windows_printer(
                windows_printer_name,
                raw_payload,
                doc_name=f"Shift {kode} {tag}-Report",
            )
            return {
                "success": True,
                "mode": "windows",
                "file_path": None,
                "text": text,
                "message": f"Laporan {tag}-Report berhasil dicetak ke '{windows_printer_name}'.",
            }
        except Exception as exc:
            return {
                "success": False,
                "mode": "windows",
                "file_path": None,
                "text": text,
                "message": f"Gagal mencetak {tag}-Report: {exc}",
            }

    # Mode USB
    if usb_vendor_id is None or usb_product_id is None:
        return {
            "success": False,
            "mode": "usb",
            "file_path": None,
            "text": text,
            "message": "USB Vendor ID dan Product ID printer belum dikonfigurasi.",
        }
    try:
        from escpos.printer import Usb  # type: ignore[import-not-found]
    except ImportError:
        return {
            "success": False,
            "mode": "usb",
            "file_path": None,
            "text": text,
            "message": "Library python-escpos belum terpasang.",
        }

    printer = None
    try:
        printer = Usb(usb_vendor_id, usb_product_id)
        printer.text(text)
        printer.cut()
        return {
            "success": True,
            "mode": "usb",
            "file_path": None,
            "text": text,
            "message": f"Laporan {tag}-Report berhasil dicetak ke printer thermal USB.",
        }
    except Exception as exc:
        return {
            "success": False,
            "mode": "usb",
            "file_path": None,
            "text": text,
            "message": f"Gagal mencetak {tag}-Report ke printer USB: {exc}",
        }
    finally:
        if printer is not None and hasattr(printer, "close"):
            try:
                printer.close()
            except Exception:
                pass

