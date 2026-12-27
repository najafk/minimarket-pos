"""Tampilan Laporan Penjualan, Laba Kotor (Snapshot HPP), Produk Terlaris, & Backup Database."""

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDateEdit,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from src import database
from src.models import report_repo
from src.ui.styles import format_qty, format_rupiah


class _MetricCard(QFrame):
    """Kartu ringkasan KPI kontras tinggi untuk layar laporan."""

    def __init__(
        self,
        title: str,
        accent_color: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.setStyleSheet(
            f"QFrame#Card {{ background-color: #FFFFFF; border: 1px solid #CBD5E1; "
            f"border-left: 5px solid {accent_color}; border-radius: 8px; }}"
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(4)

        self.title_label = QLabel(title)
        self.title_label.setStyleSheet(
            "font-size: 12px; font-weight: 700; color: #475569;"
        )

        self.value_label = QLabel("Rp 0")
        self.value_label.setStyleSheet(
            "font-size: 20px; font-weight: 800; color: #0F172A;"
        )

        self.sub_label = QLabel("")
        self.sub_label.setStyleSheet("font-size: 11px; color: #64748B;")
        self.sub_label.setWordWrap(True)

        layout.addWidget(self.title_label)
        layout.addWidget(self.value_label)
        layout.addWidget(self.sub_label)

    def set_data(self, value_text: str, sub_text: str = "") -> None:
        self.value_label.setText(value_text)
        self.sub_label.setText(sub_text)


class ReportsView(QWidget):
    """Halaman Laporan Penjualan, Estimasi Laba Kotor, Produk Terlaris, dan Backup SQLite."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._build_ui()
        self.refresh_data()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(14)

        # === Header ===
        header_row = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel("Laporan Penjualan & Backup Database")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            "Ringkasan omzet, estimasi laba kotor berbasis snapshot HPP, "
            "kas masuk vs piutang baru, produk terlaris, dan backup 1-klik."
        )
        subtitle.setObjectName("MutedLabel")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        header_row.addLayout(title_box, 1)

        self.backup_btn = QPushButton("Backup Database Sekarang")
        self.backup_btn.setObjectName("WarningButton")
        self.backup_btn.setMinimumHeight(38)
        self.backup_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.backup_btn.clicked.connect(self._handle_backup_database)
        header_row.addWidget(self.backup_btn)
        layout.addLayout(header_row)

        # === Filter Rentang Tanggal ===
        filter_card = QFrame()
        filter_card.setObjectName("Card")
        filter_row = QHBoxLayout(filter_card)
        filter_row.setContentsMargins(14, 10, 14, 10)
        filter_row.setSpacing(10)

        today = QDate.currentDate()

        self.start_date_edit = QDateEdit(today)
        self.start_date_edit.setCalendarPopup(True)
        self.start_date_edit.setDisplayFormat("yyyy-MM-dd")

        self.end_date_edit = QDateEdit(today)
        self.end_date_edit.setCalendarPopup(True)
        self.end_date_edit.setDisplayFormat("yyyy-MM-dd")

        self.apply_btn = QPushButton("Tampilkan")
        self.apply_btn.setObjectName("PrimaryButton")
        self.apply_btn.clicked.connect(self.refresh_data)

        today_btn = QPushButton("Hari Ini")
        today_btn.clicked.connect(self._set_today)

        week_btn = QPushButton("7 Hari")
        week_btn.clicked.connect(self._set_last_7_days)

        month_btn = QPushButton("Bulan Ini")
        month_btn.clicked.connect(self._set_this_month)

        filter_row.addWidget(QLabel("Mulai:"))
        filter_row.addWidget(self.start_date_edit)
        filter_row.addWidget(QLabel("Sampai:"))
        filter_row.addWidget(self.end_date_edit)
        filter_row.addWidget(self.apply_btn)
        filter_row.addSpacing(12)
        filter_row.addWidget(today_btn)
        filter_row.addWidget(week_btn)
        filter_row.addWidget(month_btn)
        filter_row.addStretch(1)
        layout.addWidget(filter_card)

        # === Kartu Ringkasan KPI ===
        kpi_grid = QGridLayout()
        kpi_grid.setSpacing(12)

        self.card_transaksi = _MetricCard("TOTAL TRANSAKSI", "#2563EB")
        self.card_omzet = _MetricCard("TOTAL OMZET", "#0D9488")
        self.card_laba = _MetricCard("ESTIMASI LABA KOTOR", "#16A34A")
        self.card_kas_piutang = _MetricCard("KAS MASUK vs PIUTANG BARU", "#D97706")

        kpi_grid.addWidget(self.card_transaksi, 0, 0)
        kpi_grid.addWidget(self.card_omzet, 0, 1)
        kpi_grid.addWidget(self.card_laba, 0, 2)
        kpi_grid.addWidget(self.card_kas_piutang, 0, 3)
        layout.addLayout(kpi_grid)

        # === Tabel Produk Terlaris ===
        top_title = QLabel("Produk Terlaris (Berdasarkan Qty & Omzet)")
        top_title.setObjectName("SectionTitle")
        layout.addWidget(top_title)

        self.top_table = QTableWidget(0, 7)
        self.top_table.setHorizontalHeaderLabels(
            [
                "#",
                "Barcode",
                "Nama Produk",
                "Satuan",
                "Total Qty Terjual",
                "Total Omzet",
                "Estimasi Laba Kotor",
            ]
        )
        self.top_table.setAlternatingRowColors(True)
        self.top_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.top_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.top_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.top_table.verticalHeader().setVisible(False)
        self.top_table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.Stretch
        )
        for col in (0, 1, 3, 4, 5, 6):
            self.top_table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.ResizeToContents
            )
        layout.addWidget(self.top_table, 1)

        self.db_info_label = QLabel(f"Lokasi Database Aktif: {database.DB_PATH}")
        self.db_info_label.setObjectName("MutedLabel")
        layout.addWidget(self.db_info_label)

    def _set_today(self) -> None:
        today = QDate.currentDate()
        self.start_date_edit.setDate(today)
        self.end_date_edit.setDate(today)
        self.refresh_data()

    def _set_last_7_days(self) -> None:
        today = QDate.currentDate()
        self.start_date_edit.setDate(today.addDays(-6))
        self.end_date_edit.setDate(today)
        self.refresh_data()

    def _set_this_month(self) -> None:
        today = QDate.currentDate()
        first_day = QDate(today.year(), today.month(), 1)
        self.start_date_edit.setDate(first_day)
        self.end_date_edit.setDate(today)
        self.refresh_data()

    def refresh_data(self) -> None:
        """Memuat ulang ringkasan penjualan dan produk terlaris pada rentang terpilih."""
        start_str = self.start_date_edit.date().toString("yyyy-MM-dd")
        end_str = self.end_date_edit.date().toString("yyyy-MM-dd")

        if start_str > end_str:
            QMessageBox.warning(
                self,
                "Rentang Tanggal Tidak Valid",
                "Tanggal Mulai tidak boleh lebih besar dari Tanggal Sampai.",
            )
            return

        try:
            summary = report_repo.get_sales_summary(start_str, end_str)
            top_products = report_repo.get_top_products(start_str, end_str, limit=15)
        except Exception as exc:  # pragma: no cover
            QMessageBox.critical(self, "Gagal Memuat Laporan", str(exc))
            return

        self.card_transaksi.set_data(
            f"{summary['total_transaksi']} nota",
            f"Total Diskon: {format_rupiah(summary['total_diskon'])}",
        )
        self.card_omzet.set_data(
            format_rupiah(summary["total_omzet"]),
            f"Total HPP: {format_rupiah(summary['total_hpp'])}",
        )
        self.card_laba.set_data(
            format_rupiah(summary["estimasi_laba_kotor"]),
            "Dihitung dari snapshot HPP saat transaksi",
        )
        self.card_kas_piutang.set_data(
            format_rupiah(summary["kas_masuk"]),
            (
                f"Penjualan: {format_rupiah(summary['kas_masuk_penjualan'])}  |  "
                f"Bayar Bon: {format_rupiah(summary['kas_masuk_piutang'])}\n"
                f"Piutang Baru: {format_rupiah(summary['piutang_baru'])}  |  "
                f"Sisa Periode: {format_rupiah(summary['sisa_piutang_periode'])}"
            ),
        )

        self.top_table.setRowCount(len(top_products))
        bold_font = QFont()
        bold_font.setBold(True)

        for idx, prod in enumerate(top_products):
            qty_val = float(prod["total_qty"])
            qty_text = format_qty(qty_val, 0 if qty_val.is_integer() else 1)
            values = [
                str(idx + 1),
                prod.get("barcode") or "-",
                prod["nama"],
                prod["satuan"],
                qty_text,
                format_rupiah(prod["total_omzet"]),
                format_rupiah(prod["estimasi_laba_kotor"]),
            ]
            for col_idx, text in enumerate(values):
                item = QTableWidgetItem(text)
                if col_idx in (0, 3):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                elif col_idx in (4, 5, 6):
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                if col_idx in (0, 5):
                    item.setFont(bold_font)
                self.top_table.setItem(idx, col_idx, item)
            self.top_table.setRowHeight(idx, 32)

    def _handle_backup_database(self) -> None:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M")
        default_name = f"backup_supermarket_{timestamp}.db"
        default_dir = str(Path.home() / default_name)

        file_path, _selected_filter = QFileDialog.getSaveFileName(
            self,
            "Simpan Backup Database SQLite",
            default_dir,
            "SQLite Database (*.db);;All Files (*)",
        )
        if not file_path:
            return

        try:
            saved_path = database.backup_database(file_path)
            size_kb = saved_path.stat().st_size / 1024.0
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Backup Gagal",
                f"Gagal membuat backup database:\n{exc}",
            )
            return

        QMessageBox.information(
            self,
            "Backup Berhasil",
            f"Database berhasil di-backup ke:\n{saved_path}\nUkuran file: {size_kb:.1f} KB",
        )
