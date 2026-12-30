"""Dialog Retur Barang, Pembatalan Nota (Void), Pencarian Nota, & Otorisasi Admin (v1.5.1)."""

from datetime import date, timedelta
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from src.models import report_repo, transaction_repo, user_repo
from src.ui.styles import (
    COLOR_STOCK_LOW_BG,
    COLOR_STOCK_LOW_FG,
    COLOR_STOCK_OK_BG,
    COLOR_STOCK_OK_FG,
    COLOR_STOCK_OUT_BG,
    COLOR_STOCK_OUT_FG,
    format_qty,
    format_rupiah,
)
from src.ui.widgets import FlexDoubleSpinBox


class AdminAuthDialog(QDialog):
    """Dialog otorisasi akun Admin sebelum kasir memproses Retur Barang atau Batal Nota (Void)."""

    def __init__(
        self,
        action_label: str = "Retur / Batal Nota",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.authorized_admin: Optional[dict] = None
        self.setWindowTitle(f"Otorisasi Admin — {action_label}")
        self.setMinimumWidth(400)
        self._build_ui(action_label)

    def _build_ui(self, action_label: str) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        info = QLabel(
            f"Aksi '{action_label}' memerlukan persetujuan akun Admin / Pemilik Toko.\n"
            "Masukkan username dan password Admin untuk melanjutkan."
        )
        info.setObjectName("MutedLabel")
        info.setWordWrap(True)
        layout.addWidget(info)

        self.error_label = QLabel("")
        self.error_label.setObjectName("ErrorLabel")
        self.error_label.setWordWrap(True)
        self.error_label.setVisible(False)
        layout.addWidget(self.error_label)

        form = QFormLayout()
        form.setSpacing(8)
        self.username_input = QLineEdit()
        self.username_input.setPlaceholderText("Username Admin")
        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("Password Admin")
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.username_input.returnPressed.connect(self.password_input.setFocus)
        self.password_input.returnPressed.connect(self._handle_verify)

        form.addRow("Username Admin *:", self.username_input)
        form.addRow("Password Admin *:", self.password_input)
        layout.addLayout(form)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel_btn = QPushButton("Batal")
        cancel_btn.clicked.connect(self.reject)
        ok_btn = QPushButton("Verifikasi && Lanjutkan")
        ok_btn.setObjectName("PrimaryButton")
        ok_btn.setDefault(True)
        ok_btn.clicked.connect(self._handle_verify)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(ok_btn)
        layout.addLayout(btn_row)

        self.username_input.setFocus()

    def _handle_verify(self) -> None:
        username = self.username_input.text().strip()
        password = self.password_input.text()
        if not username or not password:
            self.error_label.setText("Username dan password Admin wajib diisi.")
            self.error_label.setVisible(True)
            return

        user = user_repo.authenticate_user(username, password)
        if user is None or user.get("role") != "admin":
            self.error_label.setText("Username/password salah atau akun bukan Admin.")
            self.error_label.setVisible(True)
            self.password_input.clear()
            self.password_input.setFocus()
            return

        self.authorized_admin = user
        self.accept()


def require_admin_authorization(
    current_user: dict,
    action_label: str,
    parent: QWidget | None = None,
) -> Optional[int]:
    """Mengembalikan user_id Admin yang menyetujui, atau None jika dibatalkan."""
    if current_user.get("role") == "admin":
        return int(current_user["id"])
    dlg = AdminAuthDialog(action_label=action_label, parent=parent)
    if dlg.exec() == QDialog.DialogCode.Accepted and dlg.authorized_admin is not None:
        return int(dlg.authorized_admin["id"])
    return None


class VoidTransactionDialog(QDialog):
    """Dialog pembatalan seluruh nota (Void) yang mengembalikan stok & mengoreksi utang/kas."""

    def __init__(
        self,
        transaction_id: int,
        current_user: dict,
        authorized_by: int,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.transaction_id = int(transaction_id)
        self.current_user = current_user
        self.authorized_by = int(authorized_by)
        self.void_result: Optional[dict] = None
        self._trx = transaction_repo.get_transaction_returnable_items(self.transaction_id)

        self.setWindowTitle("Batal Nota (Void Transaksi)")
        self.setMinimumSize(620, 440)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        if self._trx is None:
            layout.addWidget(QLabel("Transaksi tidak ditemukan."))
            return

        warn_box = QLabel(
            f"PERHATIAN: Membatalkan nota {self._trx['nomor_struk']} akan:\n"
            "• Mengembalikan seluruh stok barang pada nota ini ke inventaris.\n"
            "• Mengeluarkan nota dari laporan omzet & laba kotor.\n"
            "• Menghapus sisa utang nota (jika Bon) dan mencatat refund kas bila sudah dibayar."
        )
        warn_box.setWordWrap(True)
        warn_box.setStyleSheet(
            f"background-color: {COLOR_STOCK_OUT_BG}; color: {COLOR_STOCK_OUT_FG}; "
            "border: 1px solid #FCA5A5; border-radius: 6px; padding: 10px; font-weight: 600;"
        )
        layout.addWidget(warn_box)

        meta = QLabel(
            f"No. Struk: {self._trx['nomor_struk']}  |  "
            f"Waktu: {self._trx['created_at']}  |  "
            f"Metode: {str(self._trx['metode_bayar']).upper()}  |  "
            f"Total: {format_rupiah(self._trx['total_harga'])}"
        )
        meta.setStyleSheet("font-weight: 700;")
        layout.addWidget(meta)

        self.items_table = QTableWidget(0, 4)
        self.items_table.setHorizontalHeaderLabels(
            ["Nama Barang", "Qty Dikembalikan", "Harga Satuan", "Subtotal"]
        )
        self.items_table.setAlternatingRowColors(True)
        self.items_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.items_table.verticalHeader().setVisible(False)
        self.items_table.verticalHeader().setDefaultSectionSize(28)
        self.items_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )
        for col, w in ((1, 115), (2, 105), (3, 110)):
            self.items_table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.Interactive
            )
            self.items_table.setColumnWidth(col, w)

        items = self._trx.get("items", [])
        self.items_table.setRowCount(len(items))
        for idx, it in enumerate(items):
            vals = (
                str(it["nama"]),
                f"{format_qty(it['qty'], it.get('is_curah', 0))} {it['satuan']}",
                format_rupiah(it["harga_jual_saat_itu"]),
                format_rupiah(it["subtotal"]),
            )
            for c_idx, txt in enumerate(vals):
                cell = QTableWidgetItem(txt)
                if c_idx in (1, 2, 3):
                    cell.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                self.items_table.setItem(idx, c_idx, cell)
        layout.addWidget(self.items_table, 1)

        form = QFormLayout()
        self.reason_input = QLineEdit()
        self.reason_input.setPlaceholderText(
            "Contoh: Salah scan barang / Pelanggan batal beli / Dobel input"
        )
        form.addRow("Alasan Pembatalan *:", self.reason_input)
        layout.addLayout(form)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel_btn = QPushButton("Tutup")
        cancel_btn.clicked.connect(self.reject)
        self.confirm_btn = QPushButton("Batalkan Nota Sekarang (VOID)")
        self.confirm_btn.setObjectName("DangerButton")
        self.confirm_btn.clicked.connect(self._handle_void)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(self.confirm_btn)
        layout.addLayout(btn_row)

        self.reason_input.setFocus()

    def _handle_void(self) -> None:
        alasan = self.reason_input.text().strip()
        if not alasan:
            QMessageBox.warning(self, "Validasi", "Alasan pembatalan (void) wajib diisi.")
            self.reason_input.setFocus()
            return
        try:
            res = transaction_repo.void_transaction(
                transaction_id=self.transaction_id,
                alasan=alasan,
                user_id=int(self.current_user["id"]),
                authorized_by=self.authorized_by,
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Gagal Membatalkan Nota", str(exc))
            return
        except Exception as exc:  # pragma: no cover
            QMessageBox.critical(self, "Kesalahan Database", str(exc))
            return

        self.void_result = res
        QMessageBox.information(
            self,
            "Nota Berhasil Dibatalkan (VOID)",
            (
                f"Nomor Void: {res['nomor_retur']}\n"
                f"Nota Asal: {res['nomor_struk']}\n"
                f"Item stok dikembalikan: {res['items_restored']} item\n"
                f"Pengurangan Piutang: {format_rupiah(res['potong_utang'])}\n"
                f"Refund Tunai/Kas: {format_rupiah(res['refund_tunai'])}"
            ),
        )
        self.accept()


class ReturnItemsDialog(QDialog):
    """Dialog retur sebagian atau seluruh item pada sebuah nota transaksi."""

    def __init__(
        self,
        transaction_id: int,
        current_user: dict,
        authorized_by: int,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.transaction_id = int(transaction_id)
        self.current_user = current_user
        self.authorized_by = int(authorized_by)
        self.return_result: Optional[dict] = None
        self._trx = transaction_repo.get_transaction_returnable_items(self.transaction_id)
        self._row_spins: list[tuple[dict, FlexDoubleSpinBox]] = []

        self.setWindowTitle("Retur Barang Transaksi")
        self.setMinimumSize(760, 490)
        self._build_ui()
        self._recalculate_preview()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        if self._trx is None:
            layout.addWidget(QLabel("Transaksi tidak ditemukan."))
            return

        header_lbl = QLabel(
            f"Retur Nota: {self._trx['nomor_struk']}  •  "
            f"Total Nota: {format_rupiah(self._trx['total_harga'])}  •  "
            f"Sisa Utang: {format_rupiah(self._trx['sisa_utang'])}"
        )
        header_lbl.setStyleSheet("font-size: 13px; font-weight: 800; color: #1E3A8A;")
        layout.addWidget(header_lbl)

        hint = QLabel(
            "Isi kolom 'Qty Retur' pada barang yang dikembalikan pelanggan. "
            "Stok akan otomatis bertambah kembali dan sisa utang (jika Bon) akan dipotong terlebih dahulu."
        )
        hint.setObjectName("MutedLabel")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(
            [
                "Nama Barang",
                "Qty Beli",
                "Sudah Retur",
                "Sisa",
                "Qty Retur",
                "Harga Satuan",
                "Subtotal Retur",
            ]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )
        for col, w in ((1, 72), (2, 82), (3, 72), (4, 105), (5, 95), (6, 105)):
            self.table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.Interactive
            )
            self.table.setColumnWidth(col, w)

        items = self._trx.get("items", [])
        self.table.setRowCount(len(items))
        self._row_spins.clear()

        for row_idx, item in enumerate(items):
            is_curah = int(item.get("is_curah", 0))
            qty_rem = float(item["qty_remaining"])

            vals = (
                str(item["nama"]),
                f"{format_qty(item['qty'], is_curah)} {item['satuan']}",
                format_qty(item["qty_returned"], is_curah),
                format_qty(qty_rem, is_curah),
            )
            for c_idx, txt in enumerate(vals):
                cell = QTableWidgetItem(txt)
                if c_idx in (1, 2, 3):
                    cell.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                self.table.setItem(row_idx, c_idx, cell)

            spin = FlexDoubleSpinBox()
            spin.setDecimals(3 if is_curah else 0)
            spin.setSingleStep(0.25 if is_curah else 1.0)
            spin.setRange(0.0, max(0.0, qty_rem))
            spin.setValue(0.0)
            spin.setEnabled(qty_rem > 0)
            spin.valueChanged.connect(self._recalculate_preview)
            self.table.setCellWidget(row_idx, 4, spin)
            self._row_spins.append((item, spin))

            price_cell = QTableWidgetItem(format_rupiah(item["harga_jual_saat_itu"]))
            price_cell.setTextAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            self.table.setItem(row_idx, 5, price_cell)

            sub_cell = QTableWidgetItem("Rp 0")
            sub_cell.setTextAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            self.table.setItem(row_idx, 6, sub_cell)

        layout.addWidget(self.table, 1)

        summary_card = QFrame()
        summary_card.setStyleSheet(
            f"background-color: {COLOR_STOCK_LOW_BG}; border: 1px solid #FCD34D; "
            "border-radius: 6px; padding: 8px;"
        )
        sum_layout = QHBoxLayout(summary_card)
        sum_layout.setContentsMargins(10, 6, 10, 6)
        self.summary_label = QLabel("Total Retur: Rp 0")
        self.summary_label.setStyleSheet(
            f"font-size: 13px; font-weight: 800; color: {COLOR_STOCK_LOW_FG}; border: none;"
        )
        sum_layout.addWidget(self.summary_label)
        layout.addWidget(summary_card)

        form = QFormLayout()
        self.reason_input = QLineEdit()
        self.reason_input.setPlaceholderText(
            "Contoh: Kemasan rusak / Barang tidak sesuai / Tukar barang"
        )
        form.addRow("Alasan Retur *:", self.reason_input)
        layout.addLayout(form)

        btn_row = QHBoxLayout()
        fill_all_btn = QPushButton("Retur Semua Sisa")
        fill_all_btn.clicked.connect(self._fill_all_remaining)
        btn_row.addWidget(fill_all_btn)
        btn_row.addStretch(1)

        cancel_btn = QPushButton("Batal")
        cancel_btn.clicked.connect(self.reject)
        self.confirm_btn = QPushButton("Proses Retur Barang")
        self.confirm_btn.setObjectName("WarningButton")
        self.confirm_btn.setEnabled(False)
        self.confirm_btn.clicked.connect(self._handle_confirm)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(self.confirm_btn)
        layout.addLayout(btn_row)

    def _fill_all_remaining(self) -> None:
        for item, spin in self._row_spins:
            if spin.isEnabled():
                spin.setValue(float(item["qty_remaining"]))

    def _recalculate_preview(self) -> None:
        if self._trx is None:
            return
        raw_sum = 0.0
        has_qty = False
        for row_idx, (item, spin) in enumerate(self._row_spins):
            qty = round(float(spin.value()), 4)
            if qty > 0:
                has_qty = True
            sub = round(qty * float(item["harga_jual_saat_itu"]), 2)
            raw_sum = round(raw_sum + sub, 2)
            cell = self.table.item(row_idx, 6)
            if cell is not None:
                cell.setText(format_rupiah(sub))

        max_ref = float(self._trx.get("max_refundable_amount", 0.0))
        total_refund = round(min(raw_sum, max_ref), 2)
        sisa_utang = float(self._trx.get("sisa_utang", 0.0))
        potong_utang = (
            round(min(sisa_utang, total_refund), 2)
            if (self._trx.get("customer_id") is not None and sisa_utang > 0)
            else 0.0
        )
        refund_tunai = round(max(0.0, total_refund - potong_utang), 2)

        self.summary_label.setText(
            f"Total Retur: {format_rupiah(total_refund)}   |   "
            f"Potong Piutang: {format_rupiah(potong_utang)}   |   "
            f"Uang Kembali (Refund Kas): {format_rupiah(refund_tunai)}"
        )
        self.confirm_btn.setEnabled(has_qty)

    def _handle_confirm(self) -> None:
        alasan = self.reason_input.text().strip()
        if not alasan:
            QMessageBox.warning(self, "Validasi", "Alasan retur wajib diisi.")
            self.reason_input.setFocus()
            return

        payload: list[dict] = []
        for item, spin in self._row_spins:
            spin.interpretText()
            qty = round(float(spin.value()), 4)
            if qty > 0:
                payload.append(
                    {
                        "transaction_item_id": int(item["id"]),
                        "qty": qty,
                    }
                )

        if not payload:
            QMessageBox.warning(
                self,
                "Validasi",
                "Isi minimal 1 barang dengan Qty Retur lebih besar dari 0.",
            )
            return

        try:
            res = transaction_repo.create_return(
                transaction_id=self.transaction_id,
                items_to_return=payload,
                alasan=alasan,
                user_id=int(self.current_user["id"]),
                authorized_by=self.authorized_by,
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Gagal Memproses Retur", str(exc))
            return
        except Exception as exc:  # pragma: no cover
            QMessageBox.critical(self, "Kesalahan Database", str(exc))
            return

        self.return_result = res
        QMessageBox.information(
            self,
            "Retur Barang Berhasil",
            (
                f"Nomor Retur: {res['nomor_retur']}\n"
                f"Nota Asal: {res['nomor_struk']}\n"
                f"Total Retur: {format_rupiah(res['total_refund'])}\n"
                f"Potong Piutang: {format_rupiah(res['potong_utang'])}\n"
                f"Refund Tunai/Kas: {format_rupiah(res['refund_tunai'])}\n\n"
                "Stok barang yang diretur telah dikembalikan ke inventaris."
            ),
        )
        self.accept()


class FindTransactionForReturnDialog(QDialog):
    """Dialog pencarian cepat nota (7 hari terakhir / nomor struk) untuk Retur atau Void dari layar Kasir."""

    def __init__(self, current_user: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.current_user = current_user
        self.changed: bool = False
        self._rows: list[dict] = []

        self.setWindowTitle("Retur Barang / Batal Nota (F6)")
        self.setMinimumSize(820, 480)
        self._build_ui()
        self._load_transactions()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        hint = QLabel(
            "Cari nomor struk atau pilih nota dari 7 hari terakhir untuk melakukan "
            "Retur Barang sebagian maupun Batal Nota (Void)."
        )
        hint.setObjectName("MutedLabel")
        layout.addWidget(hint)

        search_row = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Ketik / scan nomor struk (mis. TRX-2026...)...")
        self.search_input.textChanged.connect(self._load_transactions)
        search_btn = QPushButton("Refresh")
        search_btn.clicked.connect(self._load_transactions)
        search_row.addWidget(self.search_input, 1)
        search_row.addWidget(search_btn)
        layout.addLayout(search_row)

        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(
            ["No. Struk", "Waktu", "Kasir", "Pelanggan", "Metode", "Total", "Status"]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col, w in ((1, 135), (2, 100), (3, 120), (4, 72), (5, 105), (6, 110)):
            self.table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.Interactive
            )
            self.table.setColumnWidth(col, w)
        layout.addWidget(self.table, 1)

        btn_row = QHBoxLayout()
        self.retur_btn = QPushButton("Retur Barang Terpilih")
        self.retur_btn.setObjectName("WarningButton")
        self.retur_btn.clicked.connect(self._handle_retur)

        self.void_btn = QPushButton("Batal Nota (Void)")
        self.void_btn.setObjectName("DangerButton")
        self.void_btn.clicked.connect(self._handle_void)

        close_btn = QPushButton("Tutup")
        close_btn.clicked.connect(self.accept)

        btn_row.addWidget(self.retur_btn)
        btn_row.addWidget(self.void_btn)
        btn_row.addStretch(1)
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)

    def _load_transactions(self) -> None:
        today = date.today()
        start = (today - timedelta(days=7)).isoformat()
        end = today.isoformat()
        keyword = self.search_input.text().strip().lower()

        rows = report_repo.list_transactions(start, end, limit=100)
        if keyword:
            rows = [
                r
                for r in rows
                if keyword in str(r["nomor_struk"]).lower()
                or keyword in str(r.get("customer_nama") or "").lower()
            ]
        self._rows = rows

        bold_font = QFont()
        bold_font.setBold(True)
        bg_out, fg_out = QColor(COLOR_STOCK_OUT_BG), QColor(COLOR_STOCK_OUT_FG)
        bg_low, fg_low = QColor(COLOR_STOCK_LOW_BG), QColor(COLOR_STOCK_LOW_FG)
        bg_ok, fg_ok = QColor(COLOR_STOCK_OK_BG), QColor(COLOR_STOCK_OK_FG)

        self.table.setUpdatesEnabled(False)
        try:
            self.table.setRowCount(len(rows))
            for idx, trx in enumerate(rows):
                is_void = int(trx.get("is_void", 0)) == 1
                total_ret = float(trx.get("total_retur", 0.0))
                if is_void:
                    status = "VOID"
                elif total_ret > 0:
                    status = f"RETUR ({format_rupiah(total_ret)})"
                else:
                    status = str(trx["status_bayar"]).upper()

                vals = (
                    trx["nomor_struk"],
                    trx["created_at"],
                    trx.get("kasir_nama") or "-",
                    trx.get("customer_nama") or "Pelanggan Umum",
                    str(trx["metode_bayar"]).upper(),
                    format_rupiah(trx["total_harga"]),
                    status,
                )
                for c_idx, txt in enumerate(vals):
                    cell = QTableWidgetItem(txt)
                    if c_idx == 5:
                        cell.setTextAlignment(
                            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                        )
                    elif c_idx in (4, 6):
                        cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    if is_void:
                        cell.setBackground(bg_out)
                        cell.setForeground(fg_out)
                        if c_idx == 6:
                            cell.setFont(bold_font)
                    elif total_ret > 0:
                        cell.setBackground(bg_low)
                        cell.setForeground(fg_low)
                    elif c_idx == 6 and status == "LUNAS":
                        cell.setBackground(bg_ok)
                        cell.setForeground(fg_ok)
                    self.table.setItem(idx, c_idx, cell)
        finally:
            self.table.setUpdatesEnabled(True)

        if rows:
            self.table.selectRow(0)

    def _selected_trx(self) -> Optional[dict]:
        row = self.table.currentRow()
        if 0 <= row < len(self._rows):
            return self._rows[row]
        return None

    def _handle_retur(self) -> None:
        trx = self._selected_trx()
        if trx is None:
            QMessageBox.information(self, "Pilih Nota", "Pilih salah satu nota terlebih dahulu.")
            return
        if int(trx.get("is_void", 0)) == 1:
            QMessageBox.warning(self, "Nota Void", "Nota yang sudah VOID tidak dapat diretur.")
            return
        auth_uid = require_admin_authorization(
            self.current_user, f"Retur Nota {trx['nomor_struk']}", parent=self
        )
        if auth_uid is None:
            return
        dlg = ReturnItemsDialog(
            transaction_id=int(trx["id"]),
            current_user=self.current_user,
            authorized_by=auth_uid,
            parent=self,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.changed = True
            self._load_transactions()

    def _handle_void(self) -> None:
        trx = self._selected_trx()
        if trx is None:
            QMessageBox.information(self, "Pilih Nota", "Pilih salah satu nota terlebih dahulu.")
            return
        if int(trx.get("is_void", 0)) == 1:
            QMessageBox.warning(self, "Nota Void", "Nota ini sudah dibatalkan (VOID).")
            return
        auth_uid = require_admin_authorization(
            self.current_user, f"Batal Nota (Void) {trx['nomor_struk']}", parent=self
        )
        if auth_uid is None:
            return
        dlg = VoidTransactionDialog(
            transaction_id=int(trx["id"]),
            current_user=self.current_user,
            authorized_by=auth_uid,
            parent=self,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.changed = True
            self._load_transactions()
