"""Jendela Layar Pembeli (Customer Display / Dual Monitor) untuk Kasir Minimarket (v1.5.8)."""

from typing import Optional, Sequence

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from src.ui.styles import format_qty, format_rupiah


class CustomerDisplayWindow(QWidget):
    """Layar kedua menghadap pembeli: menampilkan daftar belanja real-time, total besar, & status QRIS."""

    def __init__(self, store_name: str = "MINIMARKET", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._store_name = store_name
        self.setWindowTitle(f"Layar Pembeli — {store_name}")
        self.setMinimumSize(680, 480)
        self.resize(820, 560)
        self._build_ui()

    def _build_ui(self) -> None:
        self.setStyleSheet("background-color: #0F172A; color: #F8FAFC;")
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(14)

        # Header Toko
        header = QFrame()
        header.setStyleSheet(
            "background-color: #1E3A8A; border-radius: 8px; padding: 8px 14px;"
        )
        h_lay = QHBoxLayout(header)
        self.store_label = QLabel(f"SELAMAT DATANG DI {self._store_name.upper()}")
        self.store_label.setWordWrap(True)
        self.store_label.setStyleSheet(
            "font-size: 18px; font-weight: 800; color: #FFFFFF; background: transparent;"
        )
        self.status_badge = QLabel("SIAP MELAYANI")
        self.status_badge.setStyleSheet(
            "background-color: #16A34A; color: #FFFFFF; font-size: 13px; "
            "font-weight: 800; padding: 5px 12px; border-radius: 12px;"
        )
        h_lay.addWidget(self.store_label, 1)
        h_lay.addWidget(self.status_badge)
        root.addWidget(header)

        # Tabel Item Belanja Pembeli
        self.items_table = QTableWidget(0, 4)
        self.items_table.setHorizontalHeaderLabels(["Nama Barang", "Qty", "Harga", "Subtotal"])
        self.items_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.items_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.items_table.verticalHeader().setVisible(False)
        self.items_table.verticalHeader().setDefaultSectionSize(36)
        self.items_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col, w in ((1, 100), (2, 130), (3, 150)):
            self.items_table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.Interactive
            )
            self.items_table.setColumnWidth(col, w)
        self.items_table.setStyleSheet(
            "QTableWidget { background-color: #1E293B; color: #F8FAFC; border: 1px solid #334155; "
            "font-size: 15px; gridline-color: #334155; }"
            "QHeaderView::section { background-color: #334155; color: #E2E8F0; "
            "font-size: 14px; font-weight: 800; padding: 6px; border: none; }"
        )
        root.addWidget(self.items_table, 1)

        # Banner Info / QRIS / Kembalian
        self.info_banner = QLabel("Silakan letakkan barang belanjaan Anda di meja kasir.")
        self.info_banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.info_banner.setWordWrap(True)
        self.info_banner.setStyleSheet(
            "background-color: #1E293B; color: #93C5FD; border: 1px solid #3B82F6; "
            "border-radius: 8px; padding: 10px 14px; font-size: 16px; font-weight: 700;"
        )
        root.addWidget(self.info_banner)

        # Panel Grand Total Jumbo
        total_box = QFrame()
        total_box.setObjectName("TotalBox")
        total_box.setStyleSheet(
            "QFrame#TotalBox { background-color: #020617; border: 2px solid #22C55E; border-radius: 10px; }"
        )
        t_lay = QHBoxLayout(total_box)
        t_lay.setContentsMargins(18, 12, 18, 12)

        left_meta = QVBoxLayout()
        self.total_title = QLabel("TOTAL BELANJA")
        self.total_title.setStyleSheet(
            "color: #94A3B8; font-size: 14px; font-weight: 800; background: transparent; border: none;"
        )
        self.discount_label = QLabel("")
        self.discount_label.setStyleSheet(
            "color: #4ADE80; font-size: 13px; font-weight: 700; background: transparent; border: none;"
        )
        left_meta.addWidget(self.total_title)
        left_meta.addWidget(self.discount_label)

        self.grand_total_label = QLabel("Rp 0")
        self.grand_total_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self.grand_total_label.setStyleSheet(
            "font-family: 'Consolas', monospace; font-size: 42px; "
            "font-weight: 900; color: #4ADE80; background: transparent; border: none;"
        )

        t_lay.addLayout(left_meta)
        t_lay.addWidget(self.grand_total_label, 1)
        root.addWidget(total_box)

    def set_store_name(self, name: str) -> None:
        self._store_name = name or "MINIMARKET"
        self.setWindowTitle(f"Layar Pembeli — {self._store_name}")
        self.store_label.setText(f"SELAMAT DATANG DI {self._store_name.upper()}")

    def update_cart(
        self,
        items: Sequence[dict],
        grand_total: float,
        diskon: float = 0.0,
        metode_bayar: str = "tunai",
    ) -> None:
        """Memperbarui daftar barang dan total di layar pembeli secara real-time."""
        self.items_table.setRowCount(len(items))
        bold = QFont()
        bold.setBold(True)
        for r, it in enumerate(items):
            unit_name = str(it.get("unit_name") or it.get("satuan") or "pcs")
            is_curah = int(it.get("is_curah", 0))
            qty_txt = f"{format_qty(it['qty'], 0 if float(it.get('unit_conversion', 1.0)) != 1.0 else is_curah)} {unit_name}"
            vals = (
                str(it.get("nama") or ""),
                qty_txt,
                format_rupiah(it.get("harga_satuan", 0.0)),
                format_rupiah(it.get("subtotal", 0.0)),
            )
            for c, txt in enumerate(vals):
                cell = QTableWidgetItem(txt)
                if c in (2, 3):
                    cell.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                elif c == 1:
                    cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if c == 3:
                    cell.setFont(bold)
                self.items_table.setItem(r, c, cell)
        if items:
            self.items_table.scrollToBottom()

        self.grand_total_label.setText(format_rupiah(grand_total))
        self.discount_label.setText(
            f"Hemat / Diskon: -{format_rupiah(diskon)}" if diskon > 0 else f"{len(items)} item"
        )
        if not items:
            self.status_badge.setText("SIAP MELAYANI")
            self.info_banner.setText("Silakan letakkan barang belanjaan Anda di meja kasir.")
        elif metode_bayar == "qris":
            self.status_badge.setText("PEMBAYARAN QRIS")
            self.info_banner.setText(
                f"Silakan scan QRIS Toko sebesar {format_rupiah(grand_total)} — Terima kasih!"
            )
        elif metode_bayar == "split":
            self.status_badge.setText("BAYAR GABUNGAN")
            self.info_banner.setText(f"Total tagihan gabungan: {format_rupiah(grand_total)}")
        else:
            self.status_badge.setText("SCAN BARANG")
            self.info_banner.setText(f"Total sementara: {format_rupiah(grand_total)}")

    def show_thank_you(self, trx: dict) -> None:
        """Menampilkan layar terima kasih + kembalian setelah pembayaran berhasil."""
        self.status_badge.setText("TRANSAKSI SELESAI")
        self.grand_total_label.setText(format_rupiah(trx.get("total_harga", 0.0)))
        kembalian = float(trx.get("kembalian", 0.0))
        if kembalian > 0:
            self.info_banner.setText(
                f"TERIMA KASIH! Pembayaran diterima • Kembalian Anda: {format_rupiah(kembalian)}"
            )
        else:
            self.info_banner.setText(
                f"TERIMA KASIH! Nota {trx.get('nomor_struk', '')} selesai. Selamat datang kembali!"
            )
