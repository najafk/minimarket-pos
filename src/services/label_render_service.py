"""Layanan render vektor Label Harga Rak & Barcode (Preview Pixmap, PDF A4/Roll 300 DPI, & Direct Print)."""

from datetime import date
from pathlib import Path
from typing import Optional, Sequence, Union

from PySide6.QtCore import QMarginsF, QRectF, QSizeF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QPageLayout,
    QPageSize,
    QPainter,
    QPdfWriter,
    QPen,
    QPixmap,
)

from src.services import barcode_service
from src.ui.styles import format_qty, format_rupiah

LABEL_PRESETS: dict[str, dict] = {
    "a4_3x8": {
        "key": "a4_3x8",
        "name": "A4 — Label Rak Standar (3×8 = 24/hal, ~63×33 mm)",
        "page_w_mm": 210.0,
        "page_h_mm": 297.0,
        "cols": 3,
        "rows": 8,
        "margin_x_mm": 8.0,
        "margin_y_mm": 10.0,
        "gap_x_mm": 2.5,
        "gap_y_mm": 2.5,
        "is_roll": False,
    },
    "a4_2x6": {
        "key": "a4_2x6",
        "name": "A4 — Label Rak Besar (2×6 = 12/hal, ~95×44 mm)",
        "page_w_mm": 210.0,
        "page_h_mm": 297.0,
        "cols": 2,
        "rows": 6,
        "margin_x_mm": 8.0,
        "margin_y_mm": 10.0,
        "gap_x_mm": 4.0,
        "gap_y_mm": 3.5,
        "is_roll": False,
    },
    "a4_4x10": {
        "key": "a4_4x10",
        "name": "A4 — Stiker Produk Kecil (4×10 = 40/hal, ~47×26 mm)",
        "page_w_mm": 210.0,
        "page_h_mm": 297.0,
        "cols": 4,
        "rows": 10,
        "margin_x_mm": 7.0,
        "margin_y_mm": 9.0,
        "gap_x_mm": 2.0,
        "gap_y_mm": 2.0,
        "is_roll": False,
    },
    "roll_58": {
        "key": "roll_58",
        "name": "Thermal / Label Roll 58mm (54×32 mm, 1 label/hal)",
        "page_w_mm": 58.0,
        "page_h_mm": 36.0,
        "cols": 1,
        "rows": 1,
        "margin_x_mm": 2.0,
        "margin_y_mm": 2.0,
        "gap_x_mm": 0.0,
        "gap_y_mm": 0.0,
        "is_roll": True,
    },
    "roll_80": {
        "key": "roll_80",
        "name": "Thermal / Label Roll 80mm (74×40 mm, 1 label/hal)",
        "page_w_mm": 80.0,
        "page_h_mm": 44.0,
        "cols": 1,
        "rows": 1,
        "margin_x_mm": 3.0,
        "margin_y_mm": 2.0,
        "gap_x_mm": 0.0,
        "gap_y_mm": 0.0,
        "is_roll": True,
    },
}

DEFAULT_LABEL_OPTIONS: dict = {
    "store_name": "MINIMARKET",
    "show_store_name": True,
    "show_barcode": True,
    "show_grosir": True,
    "show_date": True,
    "show_cut_lines": True,
    "bw_mode": False,
}


def get_preset(preset_key: str) -> dict:
    return LABEL_PRESETS.get(preset_key, LABEL_PRESETS["a4_3x8"])


def _label_size_mm(preset: dict) -> tuple[float, float]:
    usable_w = (
        preset["page_w_mm"]
        - 2.0 * preset["margin_x_mm"]
        - (preset["cols"] - 1) * preset["gap_x_mm"]
    )
    usable_h = (
        preset["page_h_mm"]
        - 2.0 * preset["margin_y_mm"]
        - (preset["rows"] - 1) * preset["gap_y_mm"]
    )
    return usable_w / preset["cols"], usable_h / preset["rows"]


def build_grosir_text(tiers: Sequence[dict], is_curah: int = 0) -> str:
    """Membentuk ringkasan harga grosir singkat untuk tercetak pada label rak."""
    if not tiers:
        return ""
    parts = [
        f"≥{format_qty(t['min_qty'], is_curah)}: {format_rupiah(t['harga_satuan'])}"
        for t in tiers[:2]
    ]
    return "Grosir " + " | ".join(parts)


def expand_label_queue(queue_items: Sequence[dict]) -> list[dict]:
    """Mengembangkan antrean cetak sesuai jumlah salinan ('copies') per item."""
    expanded: list[dict] = []
    for item in queue_items:
        copies = max(1, min(500, int(item.get("copies", 1))))
        for _ in range(copies):
            expanded.append(item)
    return expanded


def _set_font_px(font: QFont, px_size: float, bold: bool = False) -> QFont:
    f = QFont(font)
    f.setPixelSize(max(6, int(round(px_size))))
    f.setBold(bold)
    return f


def draw_price_label(
    painter: QPainter,
    rect: QRectF,
    label_item: dict,
    options: Optional[dict] = None,
) -> None:
    """Menggambar satu label harga rak + barcode vektor tajam di dalam ``rect``."""
    opts = {**DEFAULT_LABEL_OPTIONS, **(options or {})}
    bw_mode = bool(opts.get("bw_mode", False))
    show_store = bool(opts.get("show_store_name", True))
    show_barcode = bool(opts.get("show_barcode", True))
    show_grosir = bool(opts.get("show_grosir", True))
    show_date = bool(opts.get("show_date", True))
    show_cut = bool(opts.get("show_cut_lines", True))

    x = rect.x()
    y = rect.y()
    w = rect.width()
    h = rect.height()
    pad_x = w * 0.04
    pad_y = h * 0.04

    painter.save()
    painter.setClipRect(rect)

    # Latar putih bersih
    painter.fillRect(rect, QColor("#FFFFFF"))

    # Garis potong / bingkai label
    if show_cut:
        border_pen = QPen(QColor("#94A3B8" if not bw_mode else "#64748B"))
        border_pen.setWidthF(max(1.0, min(w, h) * 0.008))
        border_pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(border_pen)
        painter.drawRect(rect.adjusted(0.5, 0.5, -0.5, -0.5))

    cur_y = y + pad_y
    inner_w = w - 2.0 * pad_x

    # 1. Header Strip (Nama Toko + Tanggal Cetak)
    if show_store or show_date:
        header_h = h * 0.145
        header_rect = QRectF(x, y, w, header_h)
        if not bw_mode:
            painter.fillRect(header_rect, QColor("#1E3A8A"))
            header_fg = QColor("#FFFFFF")
        else:
            # Mode hemat tinta: latar putih + garis pemisah hitam tipis
            line_pen = QPen(QColor("#0F172A"))
            line_pen.setWidthF(max(1.0, h * 0.01))
            painter.setPen(line_pen)
            painter.drawLine(
                int(x + pad_x),
                int(y + header_h),
                int(x + w - pad_x),
                int(y + header_h),
            )
            header_fg = QColor("#0F172A")

        painter.setPen(header_fg)
        h_font = _set_font_px(QFont("Sans Serif"), header_h * 0.58, bold=True)
        painter.setFont(h_font)
        store_text = str(opts.get("store_name") or "MINIMARKET").upper() if show_store else ""
        date_text = date.today().strftime("%d/%m/%y") if show_date else ""

        text_rect = QRectF(x + pad_x, y, inner_w, header_h)
        if store_text:
            fm = QFontMetricsF(h_font)
            avail_store_w = inner_w * (0.68 if date_text else 1.0)
            elided_store = fm.elidedText(store_text, Qt.TextElideMode.ElideRight, avail_store_w)
            painter.drawText(
                text_rect,
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                elided_store,
            )
        if date_text:
            d_font = _set_font_px(QFont("Sans Serif"), header_h * 0.50, bold=False)
            painter.setFont(d_font)
            painter.drawText(
                text_rect,
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                date_text,
            )
        cur_y = y + header_h + pad_y * 0.7

    # 2. Nama Produk + Satuan
    nama = str(label_item.get("nama") or "Produk").strip()
    satuan = str(label_item.get("satuan") or "pcs").strip()
    unit_conv = float(label_item.get("unit_conversion") or 1.0)
    unit_suffix = (
        f" / {satuan} (×{format_qty(unit_conv, int(label_item.get('is_curah', 0)))})"
        if unit_conv != 1.0
        else f" / {satuan}"
    )

    barcode_str = str(label_item.get("barcode") or "").strip()
    has_barcode = show_barcode and bool(barcode_str) and barcode_str != "-"
    grosir_text = str(label_item.get("grosir_text") or "").strip()
    has_grosir = show_grosir and bool(grosir_text)

    remaining_h = (y + h - pad_y) - cur_y
    name_h = remaining_h * (0.24 if has_barcode else 0.34)
    name_rect = QRectF(x + pad_x, cur_y, inner_w, name_h)
    name_font = _set_font_px(QFont("Sans Serif"), name_h * 0.44, bold=True)
    painter.setFont(name_font)
    painter.setPen(QColor("#0F172A"))
    painter.drawText(
        name_rect,
        Qt.AlignmentFlag.AlignLeft
        | Qt.AlignmentFlag.AlignTop
        | Qt.TextFlag.TextWordWrap,
        nama,
    )
    cur_y += name_h

    # 3. Harga Eceran JUMBO
    price_h = remaining_h * (0.31 if has_barcode else 0.44)
    price_rect = QRectF(x + pad_x, cur_y, inner_w, price_h)
    if not bw_mode:
        painter.fillRect(price_rect, QColor("#FEF9C3"))
    price_val = float(label_item.get("harga_jual", 0.0))
    price_str = format_rupiah(price_val)

    # Sesuaikan ukuran font harga agar pasti muat tanpa terpotong
    price_px = price_h * 0.72
    price_font = _set_font_px(QFont("Sans Serif"), price_px, bold=True)
    fm_price = QFontMetricsF(price_font)
    unit_font = _set_font_px(QFont("Sans Serif"), price_h * 0.28, bold=False)
    fm_unit = QFontMetricsF(unit_font)
    unit_w = fm_unit.horizontalAdvance(unit_suffix) + pad_x * 0.5
    max_price_w = max(inner_w * 0.55, inner_w - unit_w)
    while price_px > 8.0 and fm_price.horizontalAdvance(price_str) > max_price_w:
        price_px *= 0.9
        price_font = _set_font_px(QFont("Sans Serif"), price_px, bold=True)
        fm_price = QFontMetricsF(price_font)

    painter.setFont(price_font)
    painter.setPen(QColor("#B91C1C" if not bw_mode else "#000000"))
    painter.drawText(
        price_rect.adjusted(pad_x * 0.35, 0, -unit_w, 0),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        price_str,
    )
    painter.setFont(unit_font)
    painter.setPen(QColor("#334155" if not bw_mode else "#000000"))
    painter.drawText(
        price_rect.adjusted(0, 0, -pad_x * 0.35, 0),
        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
        unit_suffix,
    )
    cur_y += price_h + pad_y * 0.25

    # 4. Info Harga Grosir (Opsional)
    if has_grosir:
        grosir_h = remaining_h * 0.12
        grosir_rect = QRectF(x + pad_x, cur_y, inner_w, grosir_h)
        g_font = _set_font_px(QFont("Sans Serif"), grosir_h * 0.72, bold=True)
        painter.setFont(g_font)
        painter.setPen(QColor("#15803D" if not bw_mode else "#0F172A"))
        fm_g = QFontMetricsF(g_font)
        elided_g = fm_g.elidedText(grosir_text, Qt.TextElideMode.ElideRight, inner_w)
        painter.drawText(
            grosir_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            elided_g,
        )
        cur_y += grosir_h + pad_y * 0.2

    # 5. Garis Barcode Vektor + Teks Kode di Bawahnya
    if has_barcode:
        avail_bc_h = max(4.0, (y + h - pad_y * 0.6) - cur_y)
        code_text_h = avail_bc_h * 0.30
        bars_h = max(3.0, avail_bc_h - code_text_h)

        try:
            _fmt, bits = barcode_service.encode_barcode_bars(barcode_str)
        except ValueError:
            bits = ""

        if bits:
            # Quiet zone 8% kiri & kanan agar 100% terbaca scanner optik/laser
            quiet_w = inner_w * 0.08
            bc_total_w = inner_w - 2.0 * quiet_w
            bc_x0 = x + pad_x + quiet_w
            mod_w = bc_total_w / len(bits)

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#000000"))

            # Gabungkan '1' berurutan menjadi 1 persegi panjang agar garis super tajam tanpa celah sub-pixel
            i = 0
            n = len(bits)
            while i < n:
                if bits[i] == "1":
                    start = i
                    while i < n and bits[i] == "1":
                        i += 1
                    bar_rect = QRectF(
                        bc_x0 + start * mod_w,
                        cur_y,
                        (i - start) * mod_w,
                        bars_h,
                    )
                    painter.drawRect(bar_rect)
                else:
                    i += 1

        # Teks kode barcode di bawah garis
        bc_text_rect = QRectF(x + pad_x, cur_y + bars_h, inner_w, code_text_h)
        bc_font = _set_font_px(QFont("Monospace"), code_text_h * 0.84, bold=True)
        painter.setFont(bc_font)
        painter.setPen(QColor("#000000"))
        painter.drawText(
            bc_text_rect,
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
            barcode_str,
        )

    painter.restore()


def render_label_preview_pixmap(
    label_item: dict,
    preset_key: str = "a4_3x8",
    options: Optional[dict] = None,
    target_width_px: int = 340,
) -> QPixmap:
    """Merender 1 label harga ke QPixmap beresolusi tinggi untuk pratinjau langsung di dialog."""
    preset = get_preset(preset_key)
    label_w_mm, label_h_mm = _label_size_mm(preset)
    aspect = label_h_mm / label_w_mm if label_w_mm > 0 else 0.55
    w_px = max(200, int(target_width_px))
    h_px = max(110, int(round(w_px * aspect)))

    pixmap = QPixmap(w_px, h_px)
    pixmap.fill(QColor("#FFFFFF"))

    painter = QPainter(pixmap)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        draw_price_label(
            painter,
            QRectF(0.0, 0.0, float(w_px), float(h_px)),
            label_item,
            options=options,
        )
    finally:
        painter.end()
    return pixmap


def configure_page_layout(paged_device, preset_key: str) -> None:
    """Mengatur ukuran halaman (A4 atau custom Thermal Roll) tanpa margin bawaan printer."""
    preset = get_preset(preset_key)
    if preset["is_roll"]:
        page_size = QPageSize(
            QSizeF(preset["page_w_mm"], preset["page_h_mm"]),
            QPageSize.Unit.Millimeter,
            preset["key"],
        )
    else:
        page_size = QPageSize(QPageSize.PageSizeId.A4)

    layout = QPageLayout(
        page_size,
        QPageLayout.Orientation.Portrait,
        QMarginsF(0.0, 0.0, 0.0, 0.0),
        QPageLayout.Unit.Millimeter,
    )
    paged_device.setPageLayout(layout)


def render_labels_to_device(
    paged_device,
    expanded_items: Sequence[dict],
    preset_key: str = "a4_3x8",
    options: Optional[dict] = None,
) -> int:
    """Merender seluruh label ke QPdfWriter atau QPrinter sesuai grid preset. Mengembalikan jumlah halaman."""
    if not expanded_items:
        raise ValueError("Antrean cetak label masih kosong.")

    preset = get_preset(preset_key)
    cols = int(preset["cols"])
    rows = int(preset["rows"])
    per_page = cols * rows

    page_w_px = float(paged_device.width())
    page_h_px = float(paged_device.height())
    px_per_mm_x = page_w_px / float(preset["page_w_mm"])
    px_per_mm_y = page_h_px / float(preset["page_h_mm"])

    label_w_mm, label_h_mm = _label_size_mm(preset)
    margin_x_px = preset["margin_x_mm"] * px_per_mm_x
    margin_y_px = preset["margin_y_mm"] * px_per_mm_y
    gap_x_px = preset["gap_x_mm"] * px_per_mm_x
    gap_y_px = preset["gap_y_mm"] * px_per_mm_y
    label_w_px = label_w_mm * px_per_mm_x
    label_h_px = label_h_mm * px_per_mm_y

    painter = QPainter(paged_device)
    if not painter.isActive():
        raise RuntimeError("Gagal membuka QPainter untuk perangkat cetak/PDF.")

    total_pages = 0
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        for idx, item in enumerate(expanded_items):
            slot = idx % per_page
            if idx > 0 and slot == 0:
                paged_device.newPage()
            if slot == 0:
                total_pages += 1

            r = slot // cols
            c = slot % cols
            rect = QRectF(
                margin_x_px + c * (label_w_px + gap_x_px),
                margin_y_px + r * (label_h_px + gap_y_px),
                label_w_px,
                label_h_px,
            )
            draw_price_label(painter, rect, item, options=options)
    finally:
        painter.end()

    return total_pages


def export_labels_to_pdf(
    expanded_items: Sequence[dict],
    output_path: Union[str, Path],
    preset_key: str = "a4_3x8",
    options: Optional[dict] = None,
    dpi: int = 300,
) -> dict:
    """Menyimpan seluruh label harga & barcode menjadi file PDF vektor 300 DPI siap cetak."""
    if not expanded_items:
        raise ValueError("Antrean cetak label masih kosong.")

    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    writer = QPdfWriter(str(target))
    writer.setResolution(max(150, int(dpi)))
    writer.setTitle("Label Harga Rak & Barcode — Kasir Minimarket")
    configure_page_layout(writer, preset_key)

    total_pages = render_labels_to_device(
        writer,
        expanded_items=expanded_items,
        preset_key=preset_key,
        options=options,
    )
    return {
        "file_path": str(target),
        "total_labels": len(expanded_items),
        "total_pages": total_pages,
        "preset": preset_key,
    }
