"""Layanan format & cetak struk thermal 58mm/80mm (mode simulasi file & USB python-escpos)."""

from pathlib import Path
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

_LAST_RECEIPT: Optional[dict[str, Any]] = None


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
        left_str = left_str[: max(1, max_left - 1)] + "." if max_left > 1 else left_str[:1]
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

        qty_str = _format_qty(float(item.get("qty", 0.0)))
        satuan = str(item.get("satuan") or "").strip()
        harga_satuan = float(
            item.get("harga_jual_saat_itu", item.get("harga_satuan", 0.0))
        )
        item_subtotal = float(item.get("subtotal", round(float(item.get("qty", 0.0)) * harga_satuan, 2)))

        qty_part = f"{qty_str} {satuan}" if satuan else qty_str
        detail_left = f"  {qty_part} x {_format_money(harga_satuan)}"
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
    lines.append(_lr_line("Diskon", f"-Rp {_format_money(diskon)}" if diskon > 0 else "Rp 0", width))
    lines.append(_lr_line("TOTAL", f"Rp {_format_money(total_harga)}", width))
    lines.append(sep_single)

    lines.append(_lr_line("Metode", metode_label, width))
    bayar_label = "Bayar / DP" if metode_raw == "bon" else "Bayar"
    lines.append(_lr_line(bayar_label, f"Rp {_format_money(bayar)}", width))

    if metode_raw == "bon" or sisa_utang > 0:
        lines.append(_lr_line("Sisa Utang", f"Rp {_format_money(sisa_utang)}", width))
    else:
        lines.append(_lr_line("Kembalian", f"Rp {_format_money(kembalian)}", width))

    # === Footer ===
    lines.append(sep_double)
    footer_text = info.get("footer") or DEFAULT_STORE_INFO["footer"]
    lines.extend(_center_wrapped(str(footer_text), width))

    return "\n".join(lines) + "\n"


def print_receipt(
    transaction_data: dict,
    items: Sequence[dict],
    store_info: Optional[dict] = None,
    mode: str = "simulate",
    paper_width: int = 58,
    usb_vendor_id: Optional[int] = None,
    usb_product_id: Optional[int] = None,
    output_dir: Optional[Union[str, Path]] = None,
) -> dict:
    """Mencetak struk ke file simulasi (``data/receipts/{nomor_struk}.txt``) atau printer USB."""
    global _LAST_RECEIPT

    if mode not in ("simulate", "usb"):
        raise ValueError(f"Mode printer tidak valid: {mode}. Gunakan 'simulate' atau 'usb'.")

    receipt_text = format_receipt_text(
        transaction_data=transaction_data,
        items=items,
        store_info=store_info,
        paper_width=paper_width,
    )

    _LAST_RECEIPT = {
        "transaction_data": dict(transaction_data),
        "items": [dict(i) for i in items],
        "store_info": dict(store_info) if store_info is not None else None,
        "paper_width": paper_width,
        "mode": mode,
        "usb_vendor_id": usb_vendor_id,
        "usb_product_id": usb_product_id,
        "output_dir": output_dir,
    }

    nomor_struk = str(transaction_data.get("nomor_struk") or "STRUK").replace("/", "_")

    if mode == "simulate":
        target_dir = Path(output_dir) if output_dir is not None else (database.DATA_DIR / "receipts")
        target_dir.mkdir(parents=True, exist_ok=True)
        file_path = target_dir / f"{nomor_struk}.txt"
        file_path.write_text(receipt_text, encoding="utf-8")
        return {
            "success": True,
            "mode": "simulate",
            "paper_width": paper_width,
            "file_path": str(file_path),
            "text": receipt_text,
            "message": f"Struk simulasi disimpan ke {file_path}",
        }

    # Mode USB (python-escpos) — aman dari crash jika library / perangkat tidak tersedia
    if usb_vendor_id is None or usb_product_id is None:
        return {
            "success": False,
            "mode": "usb",
            "paper_width": paper_width,
            "file_path": None,
            "text": receipt_text,
            "message": (
                "USB Vendor ID dan Product ID printer belum dikonfigurasi. "
                "Periksa pengaturan printer USB di panduan README."
            ),
        }

    try:
        from escpos.printer import Usb  # type: ignore[import-not-found]
    except ImportError:
        return {
            "success": False,
            "mode": "usb",
            "paper_width": paper_width,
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
        return {
            "success": True,
            "mode": "usb",
            "paper_width": paper_width,
            "file_path": None,
            "text": receipt_text,
            "message": f"Struk {nomor_struk} berhasil dicetak ke printer thermal USB.",
        }
    except Exception as exc:
        return {
            "success": False,
            "mode": "usb",
            "paper_width": paper_width,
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


def get_last_receipt() -> Optional[dict[str, Any]]:
    """Mengembalikan payload struk terakhir yang dicetak pada sesi ini."""
    return _LAST_RECEIPT


def reprint_last_receipt(
    mode: Optional[str] = None,
    paper_width: Optional[int] = None,
    usb_vendor_id: Optional[int] = None,
    usb_product_id: Optional[int] = None,
    output_dir: Optional[Union[str, Path]] = None,
) -> dict:
    """Mencetak ulang struk terakhir yang pernah diproses oleh ``print_receipt``."""
    if _LAST_RECEIPT is None:
        return {
            "success": False,
            "mode": mode or "simulate",
            "paper_width": paper_width or 58,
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
        output_dir=(
            output_dir if output_dir is not None else _LAST_RECEIPT["output_dir"]
        ),
    )
