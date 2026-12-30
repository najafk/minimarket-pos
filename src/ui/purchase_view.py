"""Tampilan Pembelian / Kulakan Supplier, HPP Cerdas, Utang Dagang, & Master Supplier (v1.5.5)."""

from datetime import date, timedelta
from typing import Optional

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDateEdit,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from src.models import audit_repo, product_repo, purchase_repo
from src.ui.pos_dialogs import SearchProductDialog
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


class SupplierDialog(QDialog):
    """Dialog Tambah / Edit Master Supplier."""

    def __init__(self, supplier: Optional[dict] = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.supplier = supplier
        self.setWindowTitle("Edit Supplier" if supplier else "Tambah Supplier Baru")
        self.setMinimumWidth(420)
        self._build_ui()
        if supplier:
            self.nama_input.setText(supplier.get("nama") or "")
            self.sales_input.setText(supplier.get("sales_nama") or "")
            self.hp_input.setText(supplier.get("no_hp") or "")
            self.alamat_input.setText(supplier.get("alamat") or "")
            self.catatan_input.setText(supplier.get("catatan") or "")

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(8)

        self.nama_input = QLineEdit()
        self.nama_input.setPlaceholderText("Contoh: PT Indomarco / Agen Sembako Jaya")
        self.sales_input = QLineEdit()
        self.sales_input.setPlaceholderText("Nama sales / kontak (opsional)")
        self.hp_input = QLineEdit()
        self.hp_input.setPlaceholderText("Nomor WA / Telepon")
        self.alamat_input = QLineEdit()
        self.alamat_input.setPlaceholderText("Alamat distributor")
        self.catatan_input = QLineEdit()
        self.catatan_input.setPlaceholderText("Barang pasokan utama / jadwal kirim")

        form.addRow("Nama Supplier *:", self.nama_input)
        form.addRow("Nama Sales:", self.sales_input)
        form.addRow("No. WA / HP:", self.hp_input)
        form.addRow("Alamat:", self.alamat_input)
        form.addRow("Catatan:", self.catatan_input)
        layout.addLayout(form)

        row = QHBoxLayout()
        row.addStretch(1)
        btn_cancel = QPushButton("Batal")
        btn_cancel.clicked.connect(self.reject)
        btn_save = QPushButton("Simpan Supplier")
        btn_save.setObjectName("PrimaryButton")
        btn_save.clicked.connect(self._save)
        row.addWidget(btn_cancel)
        row.addWidget(btn_save)
        layout.addLayout(row)

    def _save(self) -> None:
        nama = self.nama_input.text().strip()
        if not nama:
            QMessageBox.warning(self, "Validasi", "Nama supplier wajib diisi.")
            return
        try:
            if self.supplier:
                purchase_repo.update_supplier(
                    int(self.supplier["id"]),
                    nama=nama,
                    sales_nama=self.sales_input.text(),
                    no_hp=self.hp_input.text(),
                    alamat=self.alamat_input.text(),
                    catatan=self.catatan_input.text(),
                )
            else:
                purchase_repo.create_supplier(
                    nama=nama,
                    sales_nama=self.sales_input.text(),
                    no_hp=self.hp_input.text(),
                    alamat=self.alamat_input.text(),
                    catatan=self.catatan_input.text(),
                )
        except Exception as exc:
            QMessageBox.warning(self, "Gagal Menyimpan", str(exc))
            return
        self.accept()


class PaySupplierDebtDialog(QDialog):
    """Dialog Bayar Cicilan / Pelunasan Utang Supplier."""

    def __init__(self, purchase: dict, current_user: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.purchase = purchase
        self.current_user = current_user
        self.setWindowTitle(f"Bayar Utang Supplier — {purchase['nomor_faktur']}")
        self.setMinimumWidth(420)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        sisa = float(self.purchase["sisa_utang"])
        info = QLabel(
            f"Supplier: {self.purchase['supplier_nama']}\n"
            f"No. Faktur: {self.purchase['nomor_faktur']}  |  Jatuh Tempo: {self.purchase.get('jatuh_tempo') or '-'}\n"
            f"Sisa Utang Faktur: {format_rupiah(sisa)}"
        )
        info.setStyleSheet("font-weight: 700; padding: 6px;")
        layout.addWidget(info)

        form = QFormLayout()
        self.amount_spin = FlexDoubleSpinBox()
        self.amount_spin.setRange(1.0, max(1.0, sisa))
        self.amount_spin.setDecimals(0)
        self.amount_spin.setPrefix("Rp ")
        self.amount_spin.setGroupSeparatorShown(True)
        self.amount_spin.setValue(sisa)

        self.note_input = QLineEdit()
        self.note_input.setPlaceholderText("Transfer BCA / Tunai ke Sales")
        form.addRow("Nominal Bayar *:", self.amount_spin)
        form.addRow("Catatan:", self.note_input)
        layout.addLayout(form)

        row = QHBoxLayout()
        row.addStretch(1)
        b_cancel = QPushButton("Batal")
        b_cancel.clicked.connect(self.reject)
        b_pay = QPushButton("Simpan Pembayaran")
        b_pay.setObjectName("SuccessButton")
        b_pay.clicked.connect(self._submit)
        row.addWidget(b_cancel)
        row.addWidget(b_pay)
        layout.addLayout(row)

    def _submit(self) -> None:
        try:
            res = purchase_repo.record_supplier_payment(
                supplier_id=int(self.purchase["supplier_id"]),
                purchase_id=int(self.purchase["id"]),
                jumlah_bayar=float(self.amount_spin.value()),
                user_id=int(self.current_user["id"]),
                catatan=self.note_input.text().strip(),
            )
            audit_repo.log_action(
                aksi="BAYAR_UTANG_SUPPLIER",
                entitas="purchases",
                entitas_id=self.purchase["id"],
                detail=(
                    f"Bayar {format_rupiah(res['jumlah_bayar'])} untuk "
                    f"{self.purchase['nomor_faktur']} ({self.purchase['supplier_nama']})"
                ),
                user=self.current_user,
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Validasi", str(exc))
            return
        self.accept()


class PurchaseView(QWidget):
    """Halaman Pembelian (Kulakan Multi-Item), Utang Supplier, & Master Supplier (v1.5.5)."""

    purchase_completed = Signal()

    def __init__(self, current_user: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.current_user = current_user
        self._po_items: list[dict] = []
        self._purchases_cache: list[dict] = []
        self._suppliers_cache: list[dict] = []
        self._build_ui()
        self.refresh_data()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        header = QHBoxLayout()
        tbox = QVBoxLayout()
        title = QLabel("Pembelian (Kulakan) & Master Supplier")
        title.setObjectName("PageTitle")
        sub = QLabel(
            "Input faktur kulakan banyak barang sekaligus (mendukung multi-satuan & HPP rata-rata), "
            "pantau utang dagang tempo, dan kelola data distributor."
        )
        sub.setObjectName("MutedLabel")
        tbox.addWidget(title)
        tbox.addWidget(sub)
        header.addLayout(tbox, 1)

        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.clicked.connect(self.refresh_data)
        header.addWidget(self.refresh_btn)
        layout.addLayout(header)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_po_tab(), "Input Faktur Kulakan")
        self.tabs.addTab(self._build_history_tab(), "Riwayat && Utang Supplier")
        self.tabs.addTab(self._build_suppliers_tab(), "Master Supplier")
        layout.addWidget(self.tabs, 1)

    def _build_po_tab(self) -> QWidget:
        tab = QWidget()
        vbox = QVBoxLayout(tab)
        vbox.setContentsMargins(10, 10, 10, 10)
        vbox.setSpacing(8)

        # Info Faktur (Atas)
        top_group = QGroupBox("Informasi Faktur Pembelian")
        grid = QHBoxLayout(top_group)
        grid.setSpacing(14)

        left_f = QFormLayout()
        sup_row = QHBoxLayout()
        self.supplier_combo = QComboBox()
        self.quick_add_sup_btn = QPushButton("+ Supplier")
        self.quick_add_sup_btn.setFixedWidth(92)
        self.quick_add_sup_btn.clicked.connect(self._open_add_supplier)
        sup_row.addWidget(self.supplier_combo, 1)
        sup_row.addWidget(self.quick_add_sup_btn)

        self.faktur_input = QLineEdit()
        self.faktur_input.setPlaceholderText("Kosongkan untuk nomor PO otomatis")

        self.hpp_mode_combo = QComboBox()
        self.hpp_mode_combo.addItem("HPP Rata-Rata Tertimbang (Moving Average)", "moving_average")
        self.hpp_mode_combo.addItem("Harga Beli Terakhir (Last Cost)", "last_cost")
        self.hpp_mode_combo.addItem("Jangan Ubah HPP Saat Ini", "keep")

        left_f.addRow("Supplier *:", sup_row)
        left_f.addRow("No. Faktur Supplier:", self.faktur_input)
        left_f.addRow("Perhitungan HPP:", self.hpp_mode_combo)

        right_f = QFormLayout()
        self.po_date = QDateEdit(QDate.currentDate())
        self.po_date.setCalendarPopup(True)
        self.po_date.setDisplayFormat("yyyy-MM-dd")

        self.po_method_combo = QComboBox()
        self.po_method_combo.addItem("Lunas (Tunai / Transfer)", "lunas")
        self.po_method_combo.addItem("Tempo (Utang Dagang)", "tempo")
        self.po_method_combo.currentIndexChanged.connect(self._on_po_method_changed)

        self.tempo_date = QDateEdit(QDate.currentDate().addDays(14))
        self.tempo_date.setCalendarPopup(True)
        self.tempo_date.setDisplayFormat("yyyy-MM-dd")
        self.tempo_date.setEnabled(False)

        right_f.addRow("Tanggal Faktur:", self.po_date)
        right_f.addRow("Metode Pembayaran:", self.po_method_combo)
        right_f.addRow("Jatuh Tempo:", self.tempo_date)

        grid.addLayout(left_f, 1)
        grid.addLayout(right_f, 1)
        vbox.addWidget(top_group)

        # Bar Tambah Barang ke Faktur
        add_row = QHBoxLayout()
        self.po_scan_input = QLineEdit()
        self.po_scan_input.setPlaceholderText("Scan barcode barang/dus lalu Enter, atau klik '+ Pilih Barang'...")
        self.po_scan_input.returnPressed.connect(self._handle_po_scan)
        self.po_pick_btn = QPushButton("+ Pilih Barang...")
        self.po_pick_btn.setObjectName("PrimaryButton")
        self.po_pick_btn.clicked.connect(self._handle_po_pick)
        self.po_clear_btn = QPushButton("Kosongkan Daftar")
        self.po_clear_btn.setObjectName("DangerButton")
        self.po_clear_btn.clicked.connect(self._handle_po_clear)
        add_row.addWidget(self.po_scan_input, 1)
        add_row.addWidget(self.po_pick_btn)
        add_row.addWidget(self.po_clear_btn)
        vbox.addLayout(add_row)

        # Tabel Item Pembelian
        self.po_table = QTableWidget(0, 7)
        self.po_table.setHorizontalHeaderLabels(
            ["Barcode", "Nama Produk", "Satuan Kulakan", "Qty", "Harga Beli / Satuan", "Subtotal", "Aksi"]
        )
        self.po_table.setAlternatingRowColors(True)
        self.po_table.verticalHeader().setVisible(False)
        self.po_table.verticalHeader().setDefaultSectionSize(34)
        self.po_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for col, w in ((0, 120), (2, 140), (3, 85), (4, 140), (5, 115), (6, 65)):
            self.po_table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.Interactive
            )
            self.po_table.setColumnWidth(col, w)
        vbox.addWidget(self.po_table, 1)

        # Ringkasan & Simpan
        foot = QHBoxLayout()
        foot.setSpacing(10)

        self.po_diskon_spin = FlexDoubleSpinBox()
        self.po_diskon_spin.setRange(0.0, 1_000_000_000.0)
        self.po_diskon_spin.setDecimals(0)
        self.po_diskon_spin.setPrefix("Rp ")
        self.po_diskon_spin.setGroupSeparatorShown(True)
        self.po_diskon_spin.valueChanged.connect(self._recalc_po_totals)

        self.po_ongkir_spin = FlexDoubleSpinBox()
        self.po_ongkir_spin.setRange(0.0, 1_000_000_000.0)
        self.po_ongkir_spin.setDecimals(0)
        self.po_ongkir_spin.setPrefix("Rp ")
        self.po_ongkir_spin.setGroupSeparatorShown(True)
        self.po_ongkir_spin.valueChanged.connect(self._recalc_po_totals)

        self.po_bayar_spin = FlexDoubleSpinBox()
        self.po_bayar_spin.setRange(0.0, 1_000_000_000.0)
        self.po_bayar_spin.setDecimals(0)
        self.po_bayar_spin.setPrefix("Rp ")
        self.po_bayar_spin.setGroupSeparatorShown(True)
        self.po_bayar_spin.setEnabled(False)

        self.po_total_label = QLabel("TOTAL: Rp 0")
        self.po_total_label.setStyleSheet("font-size: 16px; font-weight: 800; color: #1D4ED8;")

        self.po_save_btn = QPushButton("Simpan Faktur & Tambah Stok")
        self.po_save_btn.setObjectName("SuccessButton")
        self.po_save_btn.setMinimumHeight(38)
        self.po_save_btn.clicked.connect(self._handle_save_purchase)

        foot.addWidget(QLabel("Diskon:"))
        foot.addWidget(self.po_diskon_spin)
        foot.addWidget(QLabel("Ongkir:"))
        foot.addWidget(self.po_ongkir_spin)
        foot.addWidget(QLabel("DP/Bayar:"))
        foot.addWidget(self.po_bayar_spin)
        foot.addStretch(1)
        foot.addWidget(self.po_total_label)
        foot.addWidget(self.po_save_btn)
        vbox.addLayout(foot)
        return tab

    def _build_history_tab(self) -> QWidget:
        tab = QWidget()
        vbox = QVBoxLayout(tab)
        vbox.setContentsMargins(10, 10, 10, 10)
        vbox.setSpacing(8)

        bar = QHBoxLayout()
        self.hist_filter_combo = QComboBox()
        self.hist_filter_combo.addItem("Semua Faktur Pembelian", False)
        self.hist_filter_combo.addItem("Hanya Belum Lunas (Utang Tempo)", True)
        self.hist_filter_combo.currentIndexChanged.connect(self._load_history_table)

        self.pay_po_btn = QPushButton("Bayar / Lunasi Faktur Terpilih")
        self.pay_po_btn.setObjectName("SuccessButton")
        self.pay_po_btn.clicked.connect(self._handle_pay_selected_po)

        bar.addWidget(QLabel("Filter:"))
        bar.addWidget(self.hist_filter_combo)
        bar.addStretch(1)
        bar.addWidget(self.pay_po_btn)
        vbox.addLayout(bar)

        self.po_history_table = QTableWidget(0, 9)
        self.po_history_table.setHorizontalHeaderLabels(
            [
                "No. Faktur",
                "Tanggal",
                "Supplier",
                "Total",
                "Dibayar",
                "Sisa Utang",
                "Jatuh Tempo",
                "Status",
                "HPP Mode",
            ]
        )
        self.po_history_table.setAlternatingRowColors(True)
        self.po_history_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.po_history_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.po_history_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.po_history_table.verticalHeader().setVisible(False)
        self.po_history_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        for col, w in ((0, 155), (1, 95), (3, 105), (4, 100), (5, 105), (6, 110), (7, 88), (8, 125)):
            self.po_history_table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.Interactive
            )
            self.po_history_table.setColumnWidth(col, w)
        vbox.addWidget(self.po_history_table, 1)
        return tab

    def _build_suppliers_tab(self) -> QWidget:
        tab = QWidget()
        vbox = QVBoxLayout(tab)
        vbox.setContentsMargins(10, 10, 10, 10)
        vbox.setSpacing(8)

        bar = QHBoxLayout()
        btn_add = QPushButton("+ Tambah Supplier")
        btn_add.setObjectName("PrimaryButton")
        btn_add.clicked.connect(self._open_add_supplier)
        btn_edit = QPushButton("Edit Supplier")
        btn_edit.clicked.connect(self._open_edit_supplier)
        btn_del = QPushButton("Hapus Supplier")
        btn_del.setObjectName("DangerButton")
        btn_del.clicked.connect(self._handle_delete_supplier)
        bar.addWidget(btn_add)
        bar.addWidget(btn_edit)
        bar.addWidget(btn_del)
        bar.addStretch(1)
        vbox.addLayout(bar)

        self.sup_table = QTableWidget(0, 6)
        self.sup_table.setHorizontalHeaderLabels(
            ["Nama Supplier", "Sales", "No. WA / HP", "Alamat", "Catatan", "Total Utang"]
        )
        self.sup_table.setAlternatingRowColors(True)
        self.sup_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.sup_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.sup_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.sup_table.verticalHeader().setVisible(False)
        self.sup_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.sup_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        for col, w in ((1, 110), (2, 120), (4, 140), (5, 115)):
            self.sup_table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.Interactive
            )
            self.sup_table.setColumnWidth(col, w)
        vbox.addWidget(self.sup_table, 1)
        return tab

    def refresh_data(self) -> None:
        selected_sup = self.supplier_combo.currentData()
        self._suppliers_cache = purchase_repo.list_suppliers()
        self.supplier_combo.blockSignals(True)
        self.supplier_combo.clear()
        for s in self._suppliers_cache:
            self.supplier_combo.addItem(
                f"{s['nama']} (Utang: {format_rupiah(s['total_utang'])})",
                int(s["id"]),
            )
        if selected_sup is not None:
            idx = self.supplier_combo.findData(selected_sup)
            if idx >= 0:
                self.supplier_combo.setCurrentIndex(idx)
        self.supplier_combo.blockSignals(False)

        self._load_suppliers_table()
        self._load_history_table()
        self._recalc_po_totals()

    def _on_po_method_changed(self) -> None:
        is_tempo = self.po_method_combo.currentData() == "tempo"
        self.tempo_date.setEnabled(is_tempo)
        self.po_bayar_spin.setEnabled(is_tempo)
        if not is_tempo:
            self.po_bayar_spin.setValue(0.0)

    def _handle_po_scan(self) -> None:
        kw = self.po_scan_input.text().strip()
        self.po_scan_input.clear()
        if not kw:
            self._handle_po_pick()
            return
        prod = product_repo.get_by_barcode(kw, active_only=True)
        if prod is None:
            matches = product_repo.search_products(kw, active_only=True, limit=1)
            prod = matches[0] if matches else None
        if prod is None:
            QMessageBox.information(self, "Tidak Ditemukan", f"Barang '{kw}' tidak ditemukan.")
            return
        matched_u = prod.get("matched_unit")
        self._add_po_item(prod, unit_id=int(matched_u["id"]) if matched_u else None)

    def _handle_po_pick(self) -> None:
        dlg = SearchProductDialog(initial_keyword="", parent=self, allow_out_of_stock=True)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.selected_product is not None:
            self._add_po_item(dlg.selected_product)

    def _add_po_item(self, prod: dict, unit_id: Optional[int] = None) -> None:
        pid = int(prod["id"])
        fresh = product_repo.get_product(pid)
        if fresh is None:
            return
        units = product_repo.get_product_units(pid)
        conv = 1.0
        if unit_id is not None:
            for u in units:
                if int(u["id"]) == int(unit_id):
                    conv = float(u["konversi"])
                    break
        default_hpp = round(float(fresh["harga_beli"]) * conv, 0)
        self._po_items.append(
            {
                "product_id": pid,
                "barcode": fresh.get("barcode") or "-",
                "nama": fresh["nama"],
                "satuan": fresh["satuan"],
                "is_curah": int(fresh["is_curah"]),
                "base_hpp": float(fresh["harga_beli"]),
                "units": units,
                "unit_id": unit_id,
                "qty": 1.0,
                "harga_beli": default_hpp,
            }
        )
        self._render_po_table()

    def _render_po_table(self) -> None:
        self.po_table.setUpdatesEnabled(False)
        try:
            self.po_table.setRowCount(len(self._po_items))
            for r, it in enumerate(self._po_items):
                self.po_table.setItem(r, 0, QTableWidgetItem(str(it["barcode"])))
                self.po_table.setItem(r, 1, QTableWidgetItem(str(it["nama"])))

                # Satuan combo
                u_combo = QComboBox()
                u_combo.addItem(f"{it['satuan']} (dasar)", (None, 1.0))
                sel_idx = 0
                for u in it["units"]:
                    u_combo.addItem(
                        f"{u['nama_satuan']} (×{format_qty(u['konversi'], it['is_curah'])})",
                        (int(u["id"]), float(u["konversi"])),
                    )
                    if it.get("unit_id") == int(u["id"]):
                        sel_idx = u_combo.count() - 1
                u_combo.setCurrentIndex(sel_idx)
                u_combo.currentIndexChanged.connect(
                    lambda _i, row=r, cb=u_combo: self._on_po_unit_changed(row, cb.currentData())
                )
                self.po_table.setCellWidget(r, 2, u_combo)

                q_spin = FlexDoubleSpinBox()
                q_spin.setRange(0.001 if it["is_curah"] else 1.0, 100_000.0)
                q_spin.setDecimals(3 if (it["is_curah"] and it["unit_id"] is None) else 0)
                q_spin.setValue(float(it["qty"]))
                q_spin.valueChanged.connect(lambda v, row=r: self._on_po_qty_changed(row, v))
                self.po_table.setCellWidget(r, 3, q_spin)

                p_spin = FlexDoubleSpinBox()
                p_spin.setRange(0.0, 100_000_000.0)
                p_spin.setDecimals(0)
                p_spin.setPrefix("Rp ")
                p_spin.setGroupSeparatorShown(True)
                p_spin.setValue(float(it["harga_beli"]))
                p_spin.valueChanged.connect(lambda v, row=r: self._on_po_price_changed(row, v))
                self.po_table.setCellWidget(r, 4, p_spin)

                sub = round(float(it["qty"]) * float(it["harga_beli"]), 2)
                sub_cell = QTableWidgetItem(format_rupiah(sub))
                sub_cell.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.po_table.setItem(r, 5, sub_cell)

                del_btn = QPushButton("Hapus")
                del_btn.setObjectName("DangerButton")
                del_btn.clicked.connect(lambda _c=False, row=r: self._remove_po_row(row))
                self.po_table.setCellWidget(r, 6, del_btn)
        finally:
            self.po_table.setUpdatesEnabled(True)
        self._recalc_po_totals()

    def _on_po_unit_changed(self, row: int, data) -> None:
        if not (0 <= row < len(self._po_items)) or not isinstance(data, tuple):
            return
        uid, conv = data
        self._po_items[row]["unit_id"] = uid
        self._po_items[row]["harga_beli"] = round(self._po_items[row]["base_hpp"] * float(conv), 0)
        self._render_po_table()

    def _on_po_qty_changed(self, row: int, val: float) -> None:
        if 0 <= row < len(self._po_items):
            self._po_items[row]["qty"] = float(val)
            sub = round(float(val) * float(self._po_items[row]["harga_beli"]), 2)
            cell = self.po_table.item(row, 5)
            if cell is not None:
                cell.setText(format_rupiah(sub))
            self._recalc_po_totals()

    def _on_po_price_changed(self, row: int, val: float) -> None:
        if 0 <= row < len(self._po_items):
            self._po_items[row]["harga_beli"] = float(val)
            sub = round(float(self._po_items[row]["qty"]) * float(val), 2)
            cell = self.po_table.item(row, 5)
            if cell is not None:
                cell.setText(format_rupiah(sub))
            self._recalc_po_totals()

    def _remove_po_row(self, row: int) -> None:
        if 0 <= row < len(self._po_items):
            self._po_items.pop(row)
            self._render_po_table()

    def _handle_po_clear(self) -> None:
        self._po_items.clear()
        self._render_po_table()

    def _recalc_po_totals(self) -> None:
        subtotal = sum(round(float(i["qty"]) * float(i["harga_beli"]), 2) for i in self._po_items)
        diskon = min(subtotal, float(self.po_diskon_spin.value()))
        ongkir = float(self.po_ongkir_spin.value())
        total = round(max(0.0, subtotal - diskon + ongkir), 2)
        self.po_total_label.setText(f"TOTAL: {format_rupiah(total)}")
        self.po_save_btn.setEnabled(len(self._po_items) > 0 and self.supplier_combo.currentData() is not None)

    def _handle_save_purchase(self) -> None:
        sup_id = self.supplier_combo.currentData()
        if sup_id is None:
            QMessageBox.warning(self, "Supplier Kosong", "Tambahkan dan pilih supplier terlebih dahulu.")
            return
        if not self._po_items:
            QMessageBox.warning(self, "Daftar Kosong", "Tambahkan minimal 1 barang pembelian.")
            return

        metode = str(self.po_method_combo.currentData())
        payload = [
            {
                "product_id": int(it["product_id"]),
                "qty": float(it["qty"]),
                "harga_beli": float(it["harga_beli"]),
                "unit_id": it.get("unit_id"),
            }
            for it in self._po_items
        ]
        try:
            po = purchase_repo.create_purchase(
                supplier_id=int(sup_id),
                user_id=int(self.current_user["id"]),
                items=payload,
                metode_bayar=metode,
                bayar=float(self.po_bayar_spin.value()) if metode == "tempo" else 0.0,
                diskon=float(self.po_diskon_spin.value()),
                ongkir=float(self.po_ongkir_spin.value()),
                tanggal=self.po_date.date().toString("yyyy-MM-dd"),
                jatuh_tempo=self.tempo_date.date().toString("yyyy-MM-dd") if metode == "tempo" else None,
                hpp_mode=str(self.hpp_mode_combo.currentData()),
                nomor_faktur=self.faktur_input.text().strip() or None,
            )
            audit_repo.log_action(
                aksi="KULAKAN_SUPPLIER",
                entitas="purchases",
                entitas_id=po["id"],
                detail=f"{po['nomor_faktur']} • {po['supplier_nama']} • {format_rupiah(po['total_harga'])}",
                user=self.current_user,
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Validasi Pembelian", str(exc))
            return
        except Exception as exc:
            QMessageBox.critical(self, "Gagal Menyimpan", str(exc))
            return

        self._po_items.clear()
        self.faktur_input.clear()
        self.po_diskon_spin.setValue(0.0)
        self.po_ongkir_spin.setValue(0.0)
        self.po_bayar_spin.setValue(0.0)
        self._render_po_table()
        self.refresh_data()
        self.purchase_completed.emit()

        QMessageBox.information(
            self,
            "Faktur Kulakan Tersimpan",
            (
                f"No. Faktur: {po['nomor_faktur']}\n"
                f"Supplier: {po['supplier_nama']}\n"
                f"Total: {format_rupiah(po['total_harga'])} ({str(po['status_bayar']).upper()})\n"
                f"Sisa Utang: {format_rupiah(po['sisa_utang'])}\n\n"
                "Stok barang & HPP telah diperbarui otomatis."
            ),
        )

    def _load_history_table(self) -> None:
        unpaid_only = bool(self.hist_filter_combo.currentData())
        self._purchases_cache = purchase_repo.list_purchases(unpaid_only=unpaid_only)
        today_str = date.today().isoformat()
        bold = QFont()
        bold.setBold(True)

        self.po_history_table.setUpdatesEnabled(False)
        try:
            self.po_history_table.setRowCount(len(self._purchases_cache))
            for r, po in enumerate(self._purchases_cache):
                sisa = float(po["sisa_utang"])
                tempo = str(po.get("jatuh_tempo") or "-")
                overdue = sisa > 0 and tempo != "-" and tempo < today_str
                vals = (
                    po["nomor_faktur"],
                    po["tanggal"],
                    po["supplier_nama"],
                    format_rupiah(po["total_harga"]),
                    format_rupiah(po["bayar"]),
                    format_rupiah(sisa),
                    f"{tempo} (LEWAT)" if overdue else tempo,
                    str(po["status_bayar"]).upper(),
                    str(po.get("hpp_mode") or "-"),
                )
                for c, txt in enumerate(vals):
                    cell = QTableWidgetItem(txt)
                    if c in (3, 4, 5):
                        cell.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    elif c in (1, 6, 7):
                        cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    if overdue:
                        cell.setBackground(QColor(COLOR_STOCK_OUT_BG))
                        cell.setForeground(QColor(COLOR_STOCK_OUT_FG))
                        if c in (5, 6):
                            cell.setFont(bold)
                    elif sisa > 0:
                        cell.setBackground(QColor(COLOR_STOCK_LOW_BG))
                        cell.setForeground(QColor(COLOR_STOCK_LOW_FG))
                    elif c == 7:
                        cell.setForeground(QColor(COLOR_STOCK_OK_FG))
                        cell.setFont(bold)
                    self.po_history_table.setItem(r, c, cell)
        finally:
            self.po_history_table.setUpdatesEnabled(True)

    def _handle_pay_selected_po(self) -> None:
        row = self.po_history_table.currentRow()
        if not (0 <= row < len(self._purchases_cache)):
            QMessageBox.information(self, "Pilih Faktur", "Pilih faktur yang akan dibayar.")
            return
        po = self._purchases_cache[row]
        if float(po["sisa_utang"]) <= 0:
            QMessageBox.information(self, "Sudah Lunas", "Faktur ini sudah lunas.")
            return
        dlg = PaySupplierDebtDialog(po, self.current_user, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh_data()

    def _load_suppliers_table(self) -> None:
        self.sup_table.setUpdatesEnabled(False)
        try:
            self.sup_table.setRowCount(len(self._suppliers_cache))
            for r, sup in enumerate(self._suppliers_cache):
                vals = (
                    sup["nama"],
                    sup.get("sales_nama") or "-",
                    sup.get("no_hp") or "-",
                    sup.get("alamat") or "-",
                    sup.get("catatan") or "-",
                    format_rupiah(sup["total_utang"]),
                )
                for c, txt in enumerate(vals):
                    cell = QTableWidgetItem(txt)
                    if c == 5:
                        cell.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    self.sup_table.setItem(r, c, cell)
        finally:
            self.sup_table.setUpdatesEnabled(True)

    def _open_add_supplier(self) -> None:
        dlg = SupplierDialog(parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh_data()

    def _open_edit_supplier(self) -> None:
        row = self.sup_table.currentRow()
        if not (0 <= row < len(self._suppliers_cache)):
            QMessageBox.information(self, "Pilih Supplier", "Pilih supplier pada tabel terlebih dahulu.")
            return
        dlg = SupplierDialog(supplier=self._suppliers_cache[row], parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh_data()

    def _handle_delete_supplier(self) -> None:
        row = self.sup_table.currentRow()
        if not (0 <= row < len(self._suppliers_cache)):
            return
        sup = self._suppliers_cache[row]
        reply = QMessageBox.question(
            self,
            "Hapus Supplier?",
            f"Hapus supplier '{sup['nama']}'?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            purchase_repo.delete_supplier(int(sup["id"]))
        except ValueError as exc:
            QMessageBox.warning(self, "Tidak Dapat Dihapus", str(exc))
            return
        self.refresh_data()
