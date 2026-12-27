"""Tampilan Manajemen Bon / Piutang Pelanggan (CRUD pelanggan, nota belum lunas, cicilan/pelunasan)."""

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from src.models import customer_repo
from src.ui.styles import (
    COLOR_STOCK_LOW_BG,
    COLOR_STOCK_LOW_FG,
    COLOR_STOCK_OK_BG,
    COLOR_STOCK_OK_FG,
    COLOR_STOCK_OUT_BG,
    COLOR_STOCK_OUT_FG,
    format_rupiah,
)


class CustomerDialog(QDialog):
    """Dialog Tambah / Edit data pelanggan beserta batas maksimal utang (limit_utang)."""

    def __init__(
        self,
        customer: Optional[dict] = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.customer = customer
        self.is_edit = customer is not None
        self.setWindowTitle(
            f"Edit Pelanggan — {customer['nama']}"
            if self.is_edit
            else "Tambah Pelanggan Baru"
        )
        self.setMinimumWidth(440)
        self._build_ui()
        if self.is_edit:
            self._populate()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        form = QFormLayout()
        form.setSpacing(10)

        self.nama_input = QLineEdit()
        self.nama_input.setPlaceholderText("Contoh: Warung Bu Siti / Pak Budi")

        self.hp_input = QLineEdit()
        self.hp_input.setPlaceholderText("Nomor HP / WhatsApp (opsional)")

        self.alamat_input = QLineEdit()
        self.alamat_input.setPlaceholderText("Alamat pelanggan (opsional)")

        self.limit_spin = QDoubleSpinBox()
        self.limit_spin.setRange(0.0, 1_000_000_000.0)
        self.limit_spin.setDecimals(0)
        self.limit_spin.setSingleStep(50000.0)
        self.limit_spin.setPrefix("Rp ")
        self.limit_spin.setGroupSeparatorShown(True)

        form.addRow("Nama Pelanggan *:", self.nama_input)
        form.addRow("No. HP:", self.hp_input)
        form.addRow("Alamat:", self.alamat_input)
        form.addRow("Limit Utang (Rp):", self.limit_spin)
        layout.addLayout(form)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel_btn = QPushButton("Batal")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Simpan Pelanggan")
        save_btn.setObjectName("PrimaryButton")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self._handle_save)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(save_btn)
        layout.addLayout(btn_row)

    def _populate(self) -> None:
        assert self.customer is not None
        self.nama_input.setText(self.customer.get("nama") or "")
        self.hp_input.setText(self.customer.get("no_hp") or "")
        self.alamat_input.setText(self.customer.get("alamat") or "")
        self.limit_spin.setValue(float(self.customer.get("limit_utang", 0.0)))

    def _handle_save(self) -> None:
        nama = self.nama_input.text().strip()
        if not nama:
            QMessageBox.warning(self, "Validasi", "Nama pelanggan wajib diisi.")
            self.nama_input.setFocus()
            return

        no_hp = self.hp_input.text().strip() or None
        alamat = self.alamat_input.text().strip() or None
        limit_utang = float(self.limit_spin.value())

        try:
            if self.is_edit and self.customer is not None:
                customer_repo.update_customer(
                    int(self.customer["id"]),
                    nama=nama,
                    no_hp=no_hp,
                    alamat=alamat,
                    limit_utang=limit_utang,
                )
            else:
                customer_repo.create_customer(
                    nama=nama,
                    no_hp=no_hp,
                    alamat=alamat,
                    limit_utang=limit_utang,
                )
        except ValueError as exc:
            QMessageBox.warning(self, "Validasi", str(exc))
            return
        except Exception as exc:  # pragma: no cover
            QMessageBox.critical(self, "Kesalahan Database", str(exc))
            return

        self.accept()


class DebtPaymentDialog(QDialog):
    """Dialog pencatatan cicilan / pelunasan bon pelanggan secara atomik."""

    def __init__(
        self,
        customer: dict,
        current_user: dict,
        transaction: Optional[dict] = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.customer = customer
        self.current_user = current_user
        self.transaction = transaction
        self.payment_result: Optional[dict] = None

        self.max_payable = (
            round(float(transaction["sisa_utang"]), 2)
            if transaction is not None
            else round(float(customer["total_utang"]), 2)
        )

        self.setWindowTitle("Bayar Cicilan / Pelunasan Bon")
        self.setMinimumWidth(460)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        info_card = QFrame()
        info_card.setObjectName("Card")
        info_layout = QVBoxLayout(info_card)
        info_layout.setContentsMargins(14, 12, 14, 12)
        info_layout.setSpacing(4)

        cust_lbl = QLabel(f"Pelanggan: {self.customer['nama']}")
        cust_lbl.setObjectName("SectionTitle")
        info_layout.addWidget(cust_lbl)

        detail_lines = [
            f"Total Utang Pelanggan: {format_rupiah(self.customer['total_utang'])}"
        ]
        if self.transaction is not None:
            detail_lines.append(
                f"Nota Terpilih: {self.transaction['nomor_struk']} "
                f"(Total: {format_rupiah(self.transaction['total_harga'])})"
            )
            detail_lines.append(
                f"Sisa Utang Nota: {format_rupiah(self.transaction['sisa_utang'])}"
            )
        detail_lbl = QLabel("\n".join(detail_lines))
        detail_lbl.setObjectName("MutedLabel")
        info_layout.addWidget(detail_lbl)
        layout.addWidget(info_card)

        form = QFormLayout()
        form.setSpacing(10)

        self.amount_spin = QDoubleSpinBox()
        self.amount_spin.setRange(1.0, max(1.0, self.max_payable))
        self.amount_spin.setDecimals(0)
        self.amount_spin.setSingleStep(5000.0)
        self.amount_spin.setPrefix("Rp ")
        self.amount_spin.setGroupSeparatorShown(True)
        self.amount_spin.setMinimumHeight(38)
        self.amount_spin.setValue(self.max_payable)
        self.amount_spin.valueChanged.connect(self._update_remaining_preview)

        quick_row = QHBoxLayout()
        lunas_btn = QPushButton("Bayar Lunas")
        lunas_btn.clicked.connect(lambda: self.amount_spin.setValue(self.max_payable))
        half_val = max(1.0, round(self.max_payable / 2.0))
        half_btn = QPushButton("Bayar 50%")
        half_btn.clicked.connect(lambda: self.amount_spin.setValue(half_val))
        quick_row.addWidget(lunas_btn)
        quick_row.addWidget(half_btn)
        quick_row.addStretch(1)

        self.catatan_input = QLineEdit()
        self.catatan_input.setPlaceholderText("Contoh: Cicilan tunai / Pelunasan bon")

        form.addRow("Nominal Bayar *:", self.amount_spin)
        form.addRow("", quick_row)
        form.addRow("Catatan:", self.catatan_input)
        layout.addLayout(form)

        self.preview_label = QLabel("")
        self.preview_label.setStyleSheet(
            f"background-color: {COLOR_STOCK_OK_BG}; color: {COLOR_STOCK_OK_FG}; "
            "border-radius: 6px; padding: 8px 10px; font-weight: 700;"
        )
        layout.addWidget(self.preview_label)
        self._update_remaining_preview()

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel_btn = QPushButton("Batal")
        cancel_btn.clicked.connect(self.reject)
        confirm_btn = QPushButton("Simpan Pembayaran")
        confirm_btn.setObjectName("SuccessButton")
        confirm_btn.setDefault(True)
        confirm_btn.clicked.connect(self._handle_confirm)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(confirm_btn)
        layout.addLayout(btn_row)

    def _update_remaining_preview(self) -> None:
        bayar = round(float(self.amount_spin.value()), 2)
        sisa_baru = max(0.0, round(self.max_payable - bayar, 2))
        status_text = "LUNAS" if sisa_baru == 0.0 else f"SEBAGIAN (Sisa {format_rupiah(sisa_baru)})"
        self.preview_label.setText(f"Status setelah bayar: {status_text}")

    def _handle_confirm(self) -> None:
        bayar = round(float(self.amount_spin.value()), 2)
        catatan = self.catatan_input.text().strip()
        trx_id = int(self.transaction["id"]) if self.transaction is not None else None

        try:
            result = customer_repo.record_debt_payment(
                customer_id=int(self.customer["id"]),
                transaction_id=trx_id,
                jumlah_bayar=bayar,
                user_id=int(self.current_user["id"]),
                catatan=catatan,
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Validasi Pembayaran", str(exc))
            return
        except Exception as exc:  # pragma: no cover
            QMessageBox.critical(self, "Kesalahan Database", str(exc))
            return

        self.payment_result = result
        self.accept()


class DebtView(QWidget):
    """Halaman Manajemen Bon / Piutang Pelanggan."""

    debt_changed = Signal()

    def __init__(self, current_user: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.current_user = current_user
        self._customers_rows: list[dict] = []
        self._unpaid_rows: list[dict] = []
        self._selected_customer_id: Optional[int] = None
        self._build_ui()
        self.refresh_data()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        # === Header ===
        header_row = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel("Manajemen Bon / Piutang Pelanggan")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            "Kelola data pelanggan, batas limit utang, nota bon belum lunas, "
            "serta pencatatan cicilan dan pelunasan."
        )
        subtitle.setObjectName("MutedLabel")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        header_row.addLayout(title_box, 1)

        self.add_customer_btn = QPushButton("+ Tambah Pelanggan")
        self.add_customer_btn.setObjectName("PrimaryButton")
        self.add_customer_btn.clicked.connect(self._open_add_customer)

        self.edit_customer_btn = QPushButton("Edit Pelanggan")
        self.edit_customer_btn.clicked.connect(self._open_edit_customer)

        self.delete_customer_btn = QPushButton("Hapus Pelanggan")
        self.delete_customer_btn.setObjectName("DangerButton")
        self.delete_customer_btn.clicked.connect(self._handle_delete_customer)

        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.clicked.connect(self.refresh_data)

        header_row.addWidget(self.add_customer_btn)
        header_row.addWidget(self.edit_customer_btn)
        header_row.addWidget(self.delete_customer_btn)
        header_row.addWidget(self.refresh_btn)
        layout.addLayout(header_row)

        # === Filter Bar ===
        filter_row = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Cari nama pelanggan atau nomor HP...")
        self.search_input.textChanged.connect(self._load_customers_table)

        self.only_debt_cb = QCheckBox("Hanya Pelanggan dengan Utang (> Rp 0)")
        self.only_debt_cb.toggled.connect(self._load_customers_table)

        filter_row.addWidget(self.search_input, 1)
        filter_row.addWidget(self.only_debt_cb)
        layout.addLayout(filter_row)

        # === Splitter Atas (Pelanggan) & Bawah (Nota Belum Lunas + Riwayat) ===
        splitter = QSplitter(Qt.Orientation.Vertical)

        # Panel Pelanggan
        cust_widget = QWidget()
        cust_layout = QVBoxLayout(cust_widget)
        cust_layout.setContentsMargins(0, 0, 0, 0)
        cust_layout.setSpacing(6)

        cust_title = QLabel("Daftar Pelanggan")
        cust_title.setObjectName("SectionTitle")
        cust_layout.addWidget(cust_title)

        self.customers_table = QTableWidget(0, 6)
        self.customers_table.setHorizontalHeaderLabels(
            ["Nama Pelanggan", "No. HP", "Alamat", "Limit Utang", "Total Utang", "Sisa Plafon"]
        )
        self.customers_table.setAlternatingRowColors(True)
        self.customers_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.customers_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.customers_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.customers_table.verticalHeader().setVisible(False)
        self.customers_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )
        self.customers_table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.Stretch
        )
        for col in (1, 3, 4, 5):
            self.customers_table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.ResizeToContents
            )
        self.customers_table.itemSelectionChanged.connect(self._on_customer_selected)
        self.customers_table.doubleClicked.connect(self._open_edit_customer)
        cust_layout.addWidget(self.customers_table)
        splitter.addWidget(cust_widget)

        # Panel Detail Piutang Pelanggan
        detail_widget = QWidget()
        detail_layout = QVBoxLayout(detail_widget)
        detail_layout.setContentsMargins(0, 8, 0, 0)
        detail_layout.setSpacing(8)

        detail_header = QHBoxLayout()
        self.selected_customer_label = QLabel(
            "Pilih salah satu pelanggan di atas untuk melihat nota bon belum lunas."
        )
        self.selected_customer_label.setObjectName("SectionTitle")

        self.pay_debt_btn = QPushButton("Bayar Cicilan / Pelunasan Bon")
        self.pay_debt_btn.setObjectName("SuccessButton")
        self.pay_debt_btn.setEnabled(False)
        self.pay_debt_btn.clicked.connect(self._open_payment_dialog)

        detail_header.addWidget(self.selected_customer_label, 1)
        detail_header.addWidget(self.pay_debt_btn)
        detail_layout.addLayout(detail_header)

        self.detail_tabs = QTabWidget()

        # Tab Nota Belum Lunas
        self.unpaid_table = QTableWidget(0, 6)
        self.unpaid_table.setHorizontalHeaderLabels(
            ["No. Struk", "Tanggal", "Total Belanja", "DP / Bayar Awal", "Sisa Utang", "Status"]
        )
        self.unpaid_table.setAlternatingRowColors(True)
        self.unpaid_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.unpaid_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.unpaid_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.unpaid_table.verticalHeader().setVisible(False)
        self.unpaid_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )
        for col in (1, 2, 3, 4, 5):
            self.unpaid_table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.ResizeToContents
            )
        self.unpaid_table.doubleClicked.connect(self._open_payment_dialog)
        self.detail_tabs.addTab(self.unpaid_table, "Nota Belum Lunas")

        # Tab Riwayat Pembayaran
        self.payments_table = QTableWidget(0, 4)
        self.payments_table.setHorizontalHeaderLabels(
            ["Waktu Pembayaran", "ID Nota", "Jumlah Bayar", "Catatan"]
        )
        self.payments_table.setAlternatingRowColors(True)
        self.payments_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.payments_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.payments_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.payments_table.verticalHeader().setVisible(False)
        self.payments_table.horizontalHeader().setSectionResizeMode(
            3, QHeaderView.ResizeMode.Stretch
        )
        for col in (0, 1, 2):
            self.payments_table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.ResizeToContents
            )
        self.detail_tabs.addTab(self.payments_table, "Riwayat Pembayaran Bon")

        detail_layout.addWidget(self.detail_tabs)
        splitter.addWidget(detail_widget)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)

        layout.addWidget(splitter, 1)

    def refresh_data(self) -> None:
        """Memuat ulang daftar pelanggan dan detail piutang pelanggan terpilih."""
        self._load_customers_table()

    def _load_customers_table(self) -> None:
        keyword = self.search_input.text().strip() or None
        customers = customer_repo.list_customers(keyword=keyword)
        if self.only_debt_cb.isChecked():
            customers = [c for c in customers if float(c["total_utang"]) > 0]

        self._customers_rows = customers
        self.customers_table.blockSignals(True)
        self.customers_table.setRowCount(len(customers))

        bold_font = QFont()
        bold_font.setBold(True)
        reselect_row: Optional[int] = None

        for idx, cust in enumerate(customers):
            limit_utang = float(cust["limit_utang"])
            total_utang = float(cust["total_utang"])
            sisa_plafon = max(0.0, round(limit_utang - total_utang, 2))

            if self._selected_customer_id is not None and int(cust["id"]) == self._selected_customer_id:
                reselect_row = idx

            values = [
                cust["nama"],
                cust.get("no_hp") or "-",
                cust.get("alamat") or "-",
                format_rupiah(limit_utang),
                format_rupiah(total_utang),
                format_rupiah(sisa_plafon),
            ]

            row_bg: Optional[QColor] = None
            row_fg: Optional[QColor] = None
            if total_utang > 0 and limit_utang > 0 and total_utang >= limit_utang:
                row_bg = QColor(COLOR_STOCK_OUT_BG)
                row_fg = QColor(COLOR_STOCK_OUT_FG)
            elif total_utang > 0:
                row_bg = QColor(COLOR_STOCK_LOW_BG)
                row_fg = QColor(COLOR_STOCK_LOW_FG)

            for col_idx, text in enumerate(values):
                item = QTableWidgetItem(text)
                if col_idx in (3, 4, 5):
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                if col_idx == 4 and total_utang > 0:
                    item.setFont(bold_font)
                if row_bg is not None:
                    item.setBackground(row_bg)
                if row_fg is not None:
                    item.setForeground(row_fg)
                self.customers_table.setItem(idx, col_idx, item)
            self.customers_table.setRowHeight(idx, 33)

        self.customers_table.blockSignals(False)

        if reselect_row is not None:
            self.customers_table.selectRow(reselect_row)
            self._load_customer_details(self._customers_rows[reselect_row])
        elif customers:
            self.customers_table.selectRow(0)
            self._load_customer_details(customers[0])
        else:
            self._selected_customer_id = None
            self._clear_customer_details()

    def _get_selected_customer(self) -> Optional[dict]:
        row = self.customers_table.currentRow()
        if 0 <= row < len(self._customers_rows):
            return self._customers_rows[row]
        return None

    def _on_customer_selected(self) -> None:
        cust = self._get_selected_customer()
        if cust is None:
            self._selected_customer_id = None
            self._clear_customer_details()
            return
        self._load_customer_details(cust)

    def _clear_customer_details(self) -> None:
        self._unpaid_rows = []
        self.unpaid_table.setRowCount(0)
        self.payments_table.setRowCount(0)
        self.selected_customer_label.setText(
            "Pilih salah satu pelanggan di atas untuk melihat nota bon belum lunas."
        )
        self.pay_debt_btn.setEnabled(False)
        self.detail_tabs.setTabText(0, "Nota Belum Lunas (0)")

    def _load_customer_details(self, customer: dict) -> None:
        cid = int(customer["id"])
        self._selected_customer_id = cid
        total_utang = float(customer["total_utang"])

        self.selected_customer_label.setText(
            f"Detail Piutang: {customer['nama']}  •  "
            f"Total Utang: {format_rupiah(total_utang)}"
        )
        self.pay_debt_btn.setEnabled(total_utang > 0)

        # Nota belum lunas
        unpaid = customer_repo.get_unpaid_transactions(cid)
        self._unpaid_rows = unpaid
        self.detail_tabs.setTabText(0, f"Nota Belum Lunas ({len(unpaid)})")
        self.unpaid_table.setRowCount(len(unpaid))

        bold_font = QFont()
        bold_font.setBold(True)
        for idx, trx in enumerate(unpaid):
            values = [
                trx["nomor_struk"],
                trx["created_at"],
                format_rupiah(trx["total_harga"]),
                format_rupiah(trx["bayar"]),
                format_rupiah(trx["sisa_utang"]),
                str(trx["status_bayar"]).upper(),
            ]
            for col_idx, text in enumerate(values):
                item = QTableWidgetItem(text)
                if col_idx in (2, 3, 4):
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                elif col_idx == 5:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if col_idx == 4:
                    item.setFont(bold_font)
                    item.setForeground(QColor(COLOR_STOCK_OUT_FG))
                self.unpaid_table.setItem(idx, col_idx, item)
            self.unpaid_table.setRowHeight(idx, 32)
        if unpaid:
            self.unpaid_table.selectRow(0)

        # Riwayat pembayaran bon
        payments = customer_repo.get_debt_payments(cid)
        self.detail_tabs.setTabText(1, f"Riwayat Pembayaran ({len(payments)})")
        self.payments_table.setRowCount(len(payments))
        for idx, pay in enumerate(payments):
            trx_ref = (
                str(pay["nomor_struk"])
                if pay.get("nomor_struk")
                else (f"#{pay['transaction_id']}" if pay.get("transaction_id") else "Umum")
            )
            values = [
                pay["created_at"],
                trx_ref,
                format_rupiah(pay["jumlah_bayar"]),
                pay.get("catatan") or "-",
            ]
            for col_idx, text in enumerate(values):
                item = QTableWidgetItem(text)
                if col_idx == 2:
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                    item.setFont(bold_font)
                    item.setForeground(QColor(COLOR_STOCK_OK_FG))
                elif col_idx == 1:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.payments_table.setItem(idx, col_idx, item)
            self.payments_table.setRowHeight(idx, 30)

    def _open_add_customer(self) -> None:
        dialog = CustomerDialog(customer=None, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh_data()
            self.debt_changed.emit()

    def _open_edit_customer(self) -> None:
        cust = self._get_selected_customer()
        if cust is None:
            QMessageBox.information(
                self,
                "Pilih Pelanggan",
                "Pilih salah satu pelanggan terlebih dahulu untuk diedit.",
            )
            return
        fresh = customer_repo.get_customer(int(cust["id"]))
        if fresh is None:
            self.refresh_data()
            return
        dialog = CustomerDialog(customer=fresh, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh_data()
            self.debt_changed.emit()

    def _handle_delete_customer(self) -> None:
        cust = self._get_selected_customer()
        if cust is None:
            QMessageBox.information(
                self,
                "Pilih Pelanggan",
                "Pilih salah satu pelanggan terlebih dahulu untuk dihapus.",
            )
            return
        reply = QMessageBox.question(
            self,
            "Hapus Pelanggan?",
            f"Hapus pelanggan '{cust['nama']}' dari database?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            customer_repo.delete_customer(int(cust["id"]))
        except ValueError as exc:
            QMessageBox.warning(self, "Tidak Dapat Menghapus", str(exc))
            return
        self.refresh_data()
        self.debt_changed.emit()

    def _open_payment_dialog(self) -> None:
        cust = self._get_selected_customer()
        if cust is None:
            return
        fresh_cust = customer_repo.get_customer(int(cust["id"]))
        if fresh_cust is None or float(fresh_cust["total_utang"]) <= 0:
            QMessageBox.information(
                self,
                "Tidak Ada Utang",
                "Pelanggan ini tidak memiliki sisa utang.",
            )
            self.refresh_data()
            return

        selected_trx: Optional[dict] = None
        unpaid_row = self.unpaid_table.currentRow()
        if 0 <= unpaid_row < len(self._unpaid_rows):
            selected_trx = self._unpaid_rows[unpaid_row]

        dialog = DebtPaymentDialog(
            customer=fresh_cust,
            current_user=self.current_user,
            transaction=selected_trx,
            parent=self,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.payment_result is not None:
            res = dialog.payment_result
            self.refresh_data()
            self.debt_changed.emit()

            status_info = (
                f"\nStatus Nota: {str(res['status_bayar_nota']).upper()} "
                f"(Sisa Nota: {format_rupiah(res['sisa_utang_nota'])})"
                if res["status_bayar_nota"] is not None
                else ""
            )
            QMessageBox.information(
                self,
                "Pembayaran Bon Tercatat",
                (
                    f"Pelanggan: {fresh_cust['nama']}\n"
                    f"Jumlah Dibayar: {format_rupiah(res['jumlah_bayar'])}"
                    f"{status_info}\n"
                    f"Sisa Total Utang Pelanggan: "
                    f"{format_rupiah(res['total_utang_pelanggan'])}"
                ),
            )
