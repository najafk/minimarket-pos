"""Tampilan Laporan Penjualan, Laba Kotor (Snapshot HPP), Produk Terlaris, & Backup Database."""

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDateEdit,
    QDialog,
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
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from src import database
from src.models import audit_repo, report_repo, transaction_repo
from src.services import config_service, report_export_service
from src.ui.return_dialogs import (
    ReturnItemsDialog,
    VoidTransactionDialog,
    require_admin_authorization,
)
from src.ui.styles import (
    COLOR_STOCK_LOW_BG,
    COLOR_STOCK_LOW_FG,
    COLOR_STOCK_OUT_BG,
    COLOR_STOCK_OUT_FG,
    format_qty,
    format_rupiah,
)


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
            f"QFrame#Card {{ border-left: 5px solid {accent_color}; }}"
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(4)

        self.title_label = QLabel(title)
        self.title_label.setObjectName("MutedLabel")
        self.title_label.setStyleSheet("font-size: 11px; font-weight: 800;")

        self.value_label = QLabel("Rp 0")
        self.value_label.setStyleSheet(
            "font-family: 'Consolas', monospace; font-size: 19px; font-weight: 800; background: transparent;"
        )

        self.sub_label = QLabel("")
        self.sub_label.setObjectName("MutedLabel")
        self.sub_label.setWordWrap(True)

        layout.addWidget(self.title_label)
        layout.addWidget(self.value_label)
        layout.addWidget(self.sub_label)

    def set_data(self, value_text: str, sub_text: str = "") -> None:
        self.value_label.setText(value_text)
        self.sub_label.setText(sub_text)


class ReportsView(QWidget):
    """Halaman Laporan Penjualan, Estimasi Laba Kotor, Ekspor Excel/PDF, Audit Log, & Backup."""

    reprint_transaction_requested = Signal(dict)
    transactions_changed = Signal()

    def __init__(
        self,
        current_user: dict | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.current_user = current_user or {"id": 1, "role": "admin", "nama": "Admin"}
        self._trx_rows: list[dict] = []
        self._return_rows: list[dict] = []
        self._build_ui()
        self.refresh_data()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        # === Header ===
        header_row = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel("Laporan Penjualan, Ekspor Excel/PDF, Audit Log & Backup")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            "Ringkasan omzet bersih, estimasi laba kotor berbasis snapshot HPP, "
            "ekspor Excel (.xlsx) & PDF siap kirim, riwayat nota/retur/audit, dan backup 1-klik."
        )
        subtitle.setObjectName("MutedLabel")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        header_row.addLayout(title_box, 1)

        self.export_excel_btn = QPushButton("Ekspor Excel (.xlsx)")
        self.export_excel_btn.setObjectName("SuccessButton")
        self.export_excel_btn.setMinimumHeight(34)
        self.export_excel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.export_excel_btn.clicked.connect(self._handle_export_excel)

        self.export_pdf_btn = QPushButton("Ekspor PDF")
        self.export_pdf_btn.setObjectName("PrimaryButton")
        self.export_pdf_btn.setMinimumHeight(34)
        self.export_pdf_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.export_pdf_btn.clicked.connect(self._handle_export_pdf)

        self.backup_btn = QPushButton("Backup Database")
        self.backup_btn.setObjectName("WarningButton")
        self.backup_btn.setMinimumHeight(34)
        self.backup_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.backup_btn.clicked.connect(self._handle_backup_database)

        header_row.addWidget(self.export_excel_btn)
        header_row.addWidget(self.export_pdf_btn)
        header_row.addWidget(self.backup_btn)
        layout.addLayout(header_row)

        # === Filter Rentang Tanggal ===
        filter_card = QFrame()
        filter_card.setObjectName("Card")
        filter_row = QHBoxLayout(filter_card)
        filter_row.setContentsMargins(12, 8, 12, 8)
        filter_row.setSpacing(8)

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
        filter_row.addSpacing(10)
        filter_row.addWidget(today_btn)
        filter_row.addWidget(week_btn)
        filter_row.addWidget(month_btn)
        filter_row.addStretch(1)
        layout.addWidget(filter_card)

        # === Kartu Ringkasan KPI ===
        kpi_grid = QGridLayout()
        kpi_grid.setSpacing(10)

        self.card_transaksi = _MetricCard("TOTAL TRANSAKSI", "#2563EB")
        self.card_omzet = _MetricCard("TOTAL OMZET BERSIH", "#0D9488")
        self.card_laba = _MetricCard("ESTIMASI LABA KOTOR", "#16A34A")
        self.card_kas_piutang = _MetricCard("KAS MASUK vs PIUTANG BARU", "#D97706")

        kpi_grid.addWidget(self.card_transaksi, 0, 0)
        kpi_grid.addWidget(self.card_omzet, 0, 1)
        kpi_grid.addWidget(self.card_laba, 0, 2)
        kpi_grid.addWidget(self.card_kas_piutang, 0, 3)
        layout.addLayout(kpi_grid)

        # === Tab Produk Terlaris, Riwayat Transaksi, & Riwayat Retur/Void ===
        self.tabs = QTabWidget()

        # Tab 1: Produk Terlaris
        top_tab = QWidget()
        top_layout = QVBoxLayout(top_tab)
        top_layout.setContentsMargins(10, 10, 10, 10)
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
        self.top_table.verticalHeader().setDefaultSectionSize(30)
        self.top_table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.Stretch
        )
        for col, w in ((0, 42), (1, 118), (3, 68), (4, 110), (5, 115), (6, 125)):
            self.top_table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.Interactive
            )
            self.top_table.setColumnWidth(col, w)
        top_layout.addWidget(self.top_table, 1)

        # Tab 2: Riwayat Transaksi, Cetak Ulang, Retur & Void
        trx_tab = QWidget()
        trx_layout = QVBoxLayout(trx_tab)
        trx_layout.setContentsMargins(10, 10, 10, 10)
        trx_layout.setSpacing(8)

        trx_bar = QHBoxLayout()
        trx_hint = QLabel("Pilih nota transaksi untuk cetak ulang struk, retur barang, atau batal nota (void).")
        trx_hint.setObjectName("MutedLabel")
        self.retur_trx_btn = QPushButton("Retur Barang")
        self.retur_trx_btn.setObjectName("WarningButton")
        self.retur_trx_btn.clicked.connect(self._handle_return_selected)

        self.void_trx_btn = QPushButton("Batal Nota (Void)")
        self.void_trx_btn.setObjectName("DangerButton")
        self.void_trx_btn.clicked.connect(self._handle_void_selected)

        self.reprint_trx_btn = QPushButton("Cetak Ulang Struk")
        self.reprint_trx_btn.setObjectName("PrimaryButton")
        self.reprint_trx_btn.clicked.connect(self._handle_reprint_selected)

        trx_bar.addWidget(trx_hint, 1)
        trx_bar.addWidget(self.retur_trx_btn)
        trx_bar.addWidget(self.void_trx_btn)
        trx_bar.addWidget(self.reprint_trx_btn)
        trx_layout.addLayout(trx_bar)

        self.trx_table = QTableWidget(0, 8)
        self.trx_table.setHorizontalHeaderLabels(
            [
                "No. Struk",
                "Waktu",
                "Kasir",
                "Pelanggan",
                "Metode",
                "Status",
                "Total Belanja",
                "Sisa Utang",
            ]
        )
        self.trx_table.setAlternatingRowColors(True)
        self.trx_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.trx_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.trx_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.trx_table.verticalHeader().setVisible(False)
        self.trx_table.verticalHeader().setDefaultSectionSize(30)
        self.trx_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )
        for col, w in ((1, 138), (2, 100), (3, 125), (4, 72), (5, 115), (6, 110), (7, 100)):
            self.trx_table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.Interactive
            )
            self.trx_table.setColumnWidth(col, w)
        trx_layout.addWidget(self.trx_table, 1)

        # Tab 3: Riwayat Retur & Void
        ret_tab = QWidget()
        ret_layout = QVBoxLayout(ret_tab)
        ret_layout.setContentsMargins(10, 10, 10, 10)
        self.returns_table = QTableWidget(0, 8)
        self.returns_table.setHorizontalHeaderLabels(
            [
                "No. Retur / Void",
                "Tipe",
                "No. Struk Asal",
                "Waktu",
                "Alasan",
                "Total Refund",
                "Potong Utang",
                "Refund Kas",
            ]
        )
        self.returns_table.setAlternatingRowColors(True)
        self.returns_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.returns_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.returns_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.returns_table.verticalHeader().setVisible(False)
        self.returns_table.verticalHeader().setDefaultSectionSize(30)
        self.returns_table.horizontalHeader().setSectionResizeMode(
            4, QHeaderView.ResizeMode.Stretch
        )
        for col, w in ((0, 135), (1, 68), (2, 135), (3, 132), (5, 105), (6, 100), (7, 100)):
            self.returns_table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.Interactive
            )
            self.returns_table.setColumnWidth(col, w)
        ret_layout.addWidget(self.returns_table, 1)

        # Tab 4: Audit Log Keamanan (v1.5.9)
        audit_tab = QWidget()
        audit_layout = QVBoxLayout(audit_tab)
        audit_layout.setContentsMargins(10, 10, 10, 10)
        self.audit_table = QTableWidget(0, 5)
        self.audit_table.setHorizontalHeaderLabels(
            ["Waktu", "Operator", "Aksi", "Entitas", "Detail Aktivitas"]
        )
        self.audit_table.setAlternatingRowColors(True)
        self.audit_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.audit_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.audit_table.verticalHeader().setVisible(False)
        self.audit_table.verticalHeader().setDefaultSectionSize(28)
        self.audit_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        for col, w in ((0, 138), (1, 105), (2, 145), (3, 100)):
            self.audit_table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.Interactive
            )
            self.audit_table.setColumnWidth(col, w)
        audit_layout.addWidget(self.audit_table, 1)

        self.tabs.addTab(top_tab, "Produk Terlaris")
        self.tabs.addTab(trx_tab, "Riwayat Transaksi (0)")
        self.tabs.addTab(ret_tab, "Riwayat Retur & Void (0)")
        self.tabs.addTab(audit_tab, "Audit Log Keamanan (0)")
        layout.addWidget(self.tabs, 1)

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
        """Memuat ulang ringkasan penjualan, produk terlaris, riwayat nota, retur/void, & audit log."""
        self.db_info_label.setText(f"Lokasi Database Aktif: {database.DB_PATH}")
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
            transactions = report_repo.list_transactions(start_str, end_str, limit=200)
            returns_rows = transaction_repo.list_returns(start_str, end_str, limit=200)
            self._load_audit_table()
        except Exception as exc:  # pragma: no cover
            QMessageBox.critical(self, "Gagal Memuat Laporan", str(exc))
            return

        void_note = f"  |  Void: {summary['total_void']}" if summary.get("total_void", 0) > 0 else ""
        retur_note = (
            f"  |  Retur: {format_rupiah(summary['total_retur'])}"
            if summary.get("total_retur", 0.0) > 0
            else ""
        )
        self.card_transaksi.set_data(
            f"{summary['total_transaksi']} nota",
            f"Diskon: {format_rupiah(summary['total_diskon'])}{void_note}",
        )
        self.card_omzet.set_data(
            format_rupiah(summary["total_omzet"]),
            f"Total HPP: {format_rupiah(summary['total_hpp'])}{retur_note}",
        )
        self.card_laba.set_data(
            format_rupiah(summary["estimasi_laba_kotor"]),
            "Dihitung dari snapshot HPP (setelah retur & tanpa void)",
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

        bold_font = QFont()
        bold_font.setBold(True)
        bg_out, fg_out = QColor(COLOR_STOCK_OUT_BG), QColor(COLOR_STOCK_OUT_FG)
        bg_low, fg_low = QColor(COLOR_STOCK_LOW_BG), QColor(COLOR_STOCK_LOW_FG)

        self.top_table.setUpdatesEnabled(False)
        try:
            self.top_table.setRowCount(len(top_products))
            for idx, prod in enumerate(top_products):
                qty_val = float(prod["total_qty"])
                qty_text = format_qty(qty_val, 0 if qty_val.is_integer() else 1)
                values = (
                    str(idx + 1),
                    prod.get("barcode") or "-",
                    prod["nama"],
                    prod["satuan"],
                    qty_text,
                    format_rupiah(prod["total_omzet"]),
                    format_rupiah(prod["estimasi_laba_kotor"]),
                )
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
        finally:
            self.top_table.setUpdatesEnabled(True)

        self._trx_rows = transactions
        self.tabs.setTabText(1, f"Riwayat Transaksi ({len(transactions)})")
        self.trx_table.setUpdatesEnabled(False)
        try:
            self.trx_table.setRowCount(len(transactions))
            for idx, trx in enumerate(transactions):
                is_void = int(trx.get("is_void", 0)) == 1
                total_ret = float(trx.get("total_retur", 0.0))
                if is_void:
                    status_display = "VOID"
                elif total_ret > 0:
                    status_display = f"RETUR ({format_rupiah(total_ret)})"
                else:
                    status_display = str(trx["status_bayar"]).upper()

                values = (
                    trx["nomor_struk"],
                    trx["created_at"],
                    trx.get("kasir_nama") or "-",
                    trx.get("customer_nama") or "Pelanggan Umum",
                    str(trx["metode_bayar"]).upper(),
                    status_display,
                    format_rupiah(trx["total_harga"]),
                    format_rupiah(trx["sisa_utang"]),
                )
                for col_idx, text in enumerate(values):
                    item = QTableWidgetItem(text)
                    if col_idx in (4, 5):
                        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    elif col_idx in (6, 7):
                        item.setTextAlignment(
                            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                        )
                    if col_idx in (0, 6):
                        item.setFont(bold_font)
                    if is_void:
                        item.setBackground(bg_out)
                        item.setForeground(fg_out)
                    elif total_ret > 0:
                        item.setBackground(bg_low)
                        item.setForeground(fg_low)
                    self.trx_table.setItem(idx, col_idx, item)
        finally:
            self.trx_table.setUpdatesEnabled(True)

        self._return_rows = returns_rows
        self.tabs.setTabText(2, f"Riwayat Retur && Void ({len(returns_rows)})")
        self.returns_table.setUpdatesEnabled(False)
        try:
            self.returns_table.setRowCount(len(returns_rows))
            for idx, ret in enumerate(returns_rows):
                is_void_ret = str(ret["tipe"]) == "void"
                values = (
                    ret["nomor_retur"],
                    str(ret["tipe"]).upper(),
                    ret["nomor_struk"],
                    ret["created_at"],
                    ret["alasan"],
                    format_rupiah(ret["total_refund"]),
                    format_rupiah(ret["potong_utang"]),
                    format_rupiah(ret["refund_tunai"]),
                )
                for col_idx, text in enumerate(values):
                    item = QTableWidgetItem(text)
                    if col_idx == 1:
                        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                        item.setFont(bold_font)
                    elif col_idx in (5, 6, 7):
                        item.setTextAlignment(
                            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                        )
                    if is_void_ret:
                        item.setBackground(bg_out)
                        item.setForeground(fg_out)
                    else:
                        item.setBackground(bg_low)
                        item.setForeground(fg_low)
                    self.returns_table.setItem(idx, col_idx, item)
        finally:
            self.returns_table.setUpdatesEnabled(True)

    def _selected_transaction_summary(self) -> dict | None:
        row = self.trx_table.currentRow()
        if 0 <= row < len(self._trx_rows):
            return self._trx_rows[row]
        return None

    def _handle_return_selected(self) -> None:
        trx_summary = self._selected_transaction_summary()
        if trx_summary is None:
            QMessageBox.information(
                self,
                "Pilih Transaksi",
                "Pilih salah satu nota pada tabel Riwayat Transaksi terlebih dahulu.",
            )
            return
        if int(trx_summary.get("is_void", 0)) == 1:
            QMessageBox.warning(
                self,
                "Nota Sudah Void",
                f"Nota {trx_summary['nomor_struk']} sudah dibatalkan (VOID) dan tidak dapat diretur.",
            )
            return
        auth_uid = require_admin_authorization(
            self.current_user, f"Retur Nota {trx_summary['nomor_struk']}", parent=self
        )
        if auth_uid is None:
            return
        dlg = ReturnItemsDialog(
            transaction_id=int(trx_summary["id"]),
            current_user=self.current_user,
            authorized_by=auth_uid,
            parent=self,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh_data()
            self.transactions_changed.emit()

    def _handle_void_selected(self) -> None:
        trx_summary = self._selected_transaction_summary()
        if trx_summary is None:
            QMessageBox.information(
                self,
                "Pilih Transaksi",
                "Pilih salah satu nota pada tabel Riwayat Transaksi terlebih dahulu.",
            )
            return
        if int(trx_summary.get("is_void", 0)) == 1:
            QMessageBox.warning(
                self,
                "Nota Sudah Void",
                f"Nota {trx_summary['nomor_struk']} sudah dibatalkan (VOID).",
            )
            return
        auth_uid = require_admin_authorization(
            self.current_user, f"Batal Nota (Void) {trx_summary['nomor_struk']}", parent=self
        )
        if auth_uid is None:
            return
        dlg = VoidTransactionDialog(
            transaction_id=int(trx_summary["id"]),
            current_user=self.current_user,
            authorized_by=auth_uid,
            parent=self,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh_data()
            self.transactions_changed.emit()

    def _handle_reprint_selected(self) -> None:
        trx_summary = self._selected_transaction_summary()
        if trx_summary is None:
            QMessageBox.information(
                self,
                "Pilih Transaksi",
                "Pilih salah satu nota pada tabel Riwayat Transaksi terlebih dahulu.",
            )
            return
        full_trx = transaction_repo.get_transaction(int(trx_summary["id"]))
        if full_trx is None:
            QMessageBox.warning(self, "Tidak Ditemukan", "Detail nota tidak ditemukan.")
            return
        full_trx["kasir_nama"] = trx_summary.get("kasir_nama")
        full_trx["customer_nama"] = trx_summary.get("customer_nama")
        self.reprint_transaction_requested.emit(full_trx)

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

    def _load_audit_table(self) -> None:
        logs = audit_repo.list_audit_logs(limit=200)
        self.tabs.setTabText(3, f"Audit Log Keamanan ({len(logs)})")
        self.audit_table.setUpdatesEnabled(False)
        try:
            self.audit_table.setRowCount(len(logs))
            for r, row in enumerate(logs):
                vals = (
                    str(row.get("created_at") or "-"),
                    str(row.get("username") or "-"),
                    str(row.get("aksi") or "-"),
                    str(row.get("entitas") or "-"),
                    str(row.get("detail") or "-"),
                )
                for c, txt in enumerate(vals):
                    self.audit_table.setItem(r, c, QTableWidgetItem(txt))
        finally:
            self.audit_table.setUpdatesEnabled(True)

    def _handle_export_excel(self) -> None:
        start_str = self.start_date_edit.date().toString("yyyy-MM-dd")
        end_str = self.end_date_edit.date().toString("yyyy-MM-dd")
        default_file = str(Path.home() / f"laporan_kasir_{start_str}_sd_{end_str}.xlsx")
        target, _ = QFileDialog.getSaveFileName(
            self,
            "Ekspor Laporan ke Excel (.xlsx)",
            default_file,
            "Excel Workbook (*.xlsx)",
        )
        if not target:
            return
        if not target.lower().endswith(".xlsx"):
            target += ".xlsx"
        cfg = config_service.load_config()
        store_name = str((cfg.get("store_info") or {}).get("nama") or "MINIMARKET")
        try:
            res = report_export_service.export_sales_report_excel(
                start_str, end_str, target, store_name=store_name
            )
        except Exception as exc:
            QMessageBox.critical(self, "Ekspor Excel Gagal", str(exc))
            return
        QMessageBox.information(
            self,
            "Ekspor Excel Berhasil",
            f"Laporan lengkap (4 sheet) disimpan ke:\n{res['file_path']}",
        )

    def _handle_export_pdf(self) -> None:
        start_str = self.start_date_edit.date().toString("yyyy-MM-dd")
        end_str = self.end_date_edit.date().toString("yyyy-MM-dd")
        default_file = str(Path.home() / f"laporan_kasir_{start_str}_sd_{end_str}.pdf")
        target, _ = QFileDialog.getSaveFileName(
            self,
            "Ekspor Laporan ke PDF",
            default_file,
            "PDF Files (*.pdf)",
        )
        if not target:
            return
        if not target.lower().endswith(".pdf"):
            target += ".pdf"
        cfg = config_service.load_config()
        store_name = str((cfg.get("store_info") or {}).get("nama") or "MINIMARKET")
        try:
            res = report_export_service.export_sales_report_pdf(
                start_str, end_str, target, store_name=store_name
            )
        except Exception as exc:
            QMessageBox.critical(self, "Ekspor PDF Gagal", str(exc))
            return
        QMessageBox.information(
            self,
            "Ekspor PDF Berhasil",
            f"Laporan PDF siap kirim disimpan ke:\n{res['file_path']}",
        )
