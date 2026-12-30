"""Widget Grafik Interaktif 100% Offline (QPainter) untuk Dashboard Beranda v1.6.0."""

from typing import Sequence

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from src.ui.styles import format_rupiah


def _compact_rp(val: float) -> str:
    v = abs(float(val))
    if v >= 1_000_000:
        return f"{v / 1_000_000:.1f}jt"
    if v >= 1_000:
        return f"{int(round(v / 1_000))}rb"
    return str(int(round(v)))


class SalesTrendChartWidget(QWidget):
    """Grafik Batang Tren Omzet & Estimasi Laba Kotor 7 Hari Terakhir (100% Offline)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._data: list[dict] = []
        self._dark = False
        self.setMinimumHeight(185)

    def set_data(self, rows: Sequence[dict], dark: bool = False) -> None:
        self._data = list(rows)
        self._dark = dark
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        h = float(self.height())

        bg = QColor("#1E293B" if self._dark else "#FFFFFF")
        fg = QColor("#F8FAFC" if self._dark else "#0F172A")
        muted = QColor("#94A3B8" if self._dark else "#64748B")
        grid_c = QColor("#334155" if self._dark else "#E2E8F0")

        p.fillRect(QRectF(0, 0, w, h), bg)

        # Header & Legend
        title_f = QFont("Segoe UI", 10)
        title_f.setBold(True)
        p.setFont(title_f)
        p.setPen(fg)
        p.drawText(QRectF(12, 8, w - 160, 20), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "Tren Omzet & Laba (7 Hari)")

        leg_f = QFont("Segoe UI", 8)
        leg_f.setBold(True)
        p.setFont(leg_f)
        p.fillRect(QRectF(w - 145, 13, 10, 10), QColor("#3B82F6"))
        p.setPen(muted)
        p.drawText(QRectF(w - 131, 8, 52, 20), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "Omzet")
        p.fillRect(QRectF(w - 76, 13, 10, 10), QColor("#10B981"))
        p.drawText(QRectF(w - 62, 8, 54, 20), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "Laba")

        if not self._data:
            p.setPen(muted)
            p.drawText(QRectF(0, 32, w, h - 40), Qt.AlignmentFlag.AlignCenter, "Belum ada data transaksi 7 hari terakhir")
            p.end()
            return

        left, right, top, bottom = 46.0, 14.0, 36.0, 28.0
        plot_w = max(40.0, w - left - right)
        plot_h = max(40.0, h - top - bottom)
        max_val = max(1000.0, max((float(d.get("omzet", 0.0)) for d in self._data), default=0.0))

        # Horizontal gridlines
        axis_f = QFont("Segoe UI", 8)
        p.setFont(axis_f)
        for step in range(4):
            frac = step / 3.0
            y_pos = top + plot_h * (1.0 - frac)
            p.setPen(QPen(grid_c, 1.0, Qt.PenStyle.DashLine))
            p.drawLine(int(left), int(y_pos), int(w - right), int(y_pos))
            p.setPen(muted)
            p.drawText(
                QRectF(2, y_pos - 8, left - 6, 16),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                _compact_rp(max_val * frac),
            )

        n = len(self._data)
        slot_w = plot_w / max(1, n)
        bar_w = min(20.0, max(6.0, slot_w * 0.32))

        for i, d in enumerate(self._data):
            cx = left + (i + 0.5) * slot_w
            omzet = float(d.get("omzet", 0.0))
            laba = float(d.get("laba", 0.0))
            h_omz = (omzet / max_val) * plot_h if max_val > 0 else 0.0
            h_lab = (laba / max_val) * plot_h if max_val > 0 else 0.0

            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#3B82F6"))
            if h_omz > 0:
                p.drawRoundedRect(QRectF(cx - bar_w - 1.5, top + plot_h - h_omz, bar_w, h_omz), 2, 2)
            p.setBrush(QColor("#10B981"))
            if h_lab > 0:
                p.drawRoundedRect(QRectF(cx + 1.5, top + plot_h - h_lab, bar_w, h_lab), 2, 2)

            p.setPen(muted)
            p.drawText(
                QRectF(cx - slot_w * 0.5, top + plot_h + 4, slot_w, 18),
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                str(d.get("label", "")),
            )

        p.end()


class PaymentRatioChartWidget(QWidget):
    """Grafik Donut Rasio Pembayaran (Tunai vs QRIS vs Bon) 100% Offline."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._breakdown: dict[str, float] = {"tunai": 0.0, "qris": 0.0, "bon": 0.0}
        self._dark = False
        self.setMinimumHeight(185)

    def set_data(self, breakdown: dict[str, float], dark: bool = False) -> None:
        self._breakdown = dict(breakdown)
        self._dark = dark
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        h = float(self.height())

        bg = QColor("#1E293B" if self._dark else "#FFFFFF")
        fg = QColor("#F8FAFC" if self._dark else "#0F172A")
        muted = QColor("#94A3B8" if self._dark else "#64748B")
        p.fillRect(QRectF(0, 0, w, h), bg)

        title_f = QFont("Segoe UI", 10)
        title_f.setBold(True)
        p.setFont(title_f)
        p.setPen(fg)
        p.drawText(QRectF(12, 8, w - 24, 20), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "Rasio Metode Bayar (7 Hari)")

        items = [
            ("Tunai", float(self._breakdown.get("tunai", 0.0)), QColor("#10B981")),
            ("QRIS", float(self._breakdown.get("qris", 0.0)), QColor("#3B82F6")),
            ("Bon", float(self._breakdown.get("bon", 0.0)), QColor("#F59E0B")),
        ]
        total = sum(v for _, v, _ in items)

        diameter = min(h - 52.0, w * 0.42, 124.0)
        cx = 16.0 + diameter / 2.0
        cy = 34.0 + (h - 42.0) / 2.0
        pie_rect = QRectF(cx - diameter / 2.0, cy - diameter / 2.0, diameter, diameter)

        if total <= 0:
            p.setPen(QPen(QColor("#475569" if self._dark else "#CBD5E1"), 10.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(pie_rect.adjusted(6, 6, -6, -6))
        else:
            start_angle = 90 * 16
            p.setPen(Qt.PenStyle.NoPen)
            for _lbl, val, color in items:
                if val <= 0:
                    continue
                span = int(round((val / total) * 360 * 16))
                p.setBrush(color)
                p.drawPie(pie_rect, start_angle, -span)
                start_angle -= span
            # Lubang tengah donut
            hole = diameter * 0.54
            p.setBrush(bg)
            p.drawEllipse(QRectF(cx - hole / 2.0, cy - hole / 2.0, hole, hole))

        # Legend kanan
        leg_x = 16.0 + diameter + 18.0
        leg_y = 44.0
        leg_f = QFont("Segoe UI", 9)
        leg_f.setBold(True)
        sub_f = QFont("Segoe UI", 8)
        for lbl, val, color in items:
            pct = (val / total * 100.0) if total > 0 else 0.0
            p.fillRect(QRectF(leg_x, leg_y + 4, 10, 10), color)
            p.setFont(leg_f)
            p.setPen(fg)
            p.drawText(QRectF(leg_x + 16, leg_y, w - leg_x - 22, 18), Qt.AlignmentFlag.AlignLeft, f"{lbl} ({pct:.0f}%)")
            p.setFont(sub_f)
            p.setPen(muted)
            p.drawText(QRectF(leg_x + 16, leg_y + 16, w - leg_x - 22, 16), Qt.AlignmentFlag.AlignLeft, format_rupiah(val))
            leg_y += 40.0

        p.end()


class PeakHoursChartWidget(QWidget):
    """Grafik Jam Ramai Penjualan (Peak Hours 06:00–22:00)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._hours: list[dict] = []
        self._dark = False
        self.setMinimumHeight(140)

    def set_data(self, hours: Sequence[dict], dark: bool = False) -> None:
        # Fokuskan tampilan pada jam operasional utama 06..23 (atau seluruh jam yang ada transaksi)
        self._hours = [h for h in hours if 6 <= int(h["hour"]) <= 23]
        self._dark = dark
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        h = float(self.height())

        bg = QColor("#1E293B" if self._dark else "#FFFFFF")
        fg = QColor("#F8FAFC" if self._dark else "#0F172A")
        muted = QColor("#94A3B8" if self._dark else "#64748B")
        p.fillRect(QRectF(0, 0, w, h), bg)

        title_f = QFont("Segoe UI", 10)
        title_f.setBold(True)
        p.setFont(title_f)
        p.setPen(fg)
        p.drawText(QRectF(12, 6, w - 24, 20), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "Jam Ramai Penjualan (06:00 – 23:00)")

        if not self._hours:
            p.end()
            return

        left, right, top, bottom = 14.0, 14.0, 30.0, 22.0
        plot_w = max(40.0, w - left - right)
        plot_h = max(30.0, h - top - bottom)
        max_cnt = max(1, max(int(x.get("transaksi", 0)) for x in self._hours))

        n = len(self._hours)
        slot_w = plot_w / max(1, n)
        bar_w = max(4.0, slot_w * 0.62)
        lbl_f = QFont("Segoe UI", 7)
        p.setFont(lbl_f)

        for i, item in enumerate(self._hours):
            cnt = int(item.get("transaksi", 0))
            bh = (cnt / max_cnt) * plot_h if cnt > 0 else 2.0
            bx = left + i * slot_w + (slot_w - bar_w) / 2.0
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#8B5CF6" if cnt > 0 else ("#334155" if self._dark else "#E2E8F0")))
            p.drawRoundedRect(QRectF(bx, top + plot_h - bh, bar_w, bh), 2, 2)
            if i % 2 == 0:
                p.setPen(muted)
                p.drawText(
                    QRectF(left + i * slot_w - 4, top + plot_h + 2, slot_w + 8, 16),
                    Qt.AlignmentFlag.AlignHCenter,
                    str(item["label"]),
                )

        p.end()
