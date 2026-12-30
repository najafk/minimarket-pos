"""Tampilan Inventaris & Stok (Restok barang masuk + update HPP, opname, rusak, alert & riwayat)."""

from typing import Optional

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDoubleSpinBox,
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

from src.models import audit_repo, inventory_repo, product_repo
from src.ui.pos_dialogs import SearchProductDialog
from src.ui.styles import (
    COLOR_MOVE_KELUAR_FG,
    COLOR_MOVE_MASUK_FG,
    COLOR_MOVE_OPNAME_FG,
    COLOR_MOVE_RUSAK_FG,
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

_MAX_COMBO_PRODUCTS = 200
_MAX_LOW_STOCK_ROWS = 200


class StockView(QWidget):
    """Halaman manajemen stok: restok supplier, opname cepat, expired date, alert menipis, & riwayat mutasi."""

    stock_changed = Signal()

    def __init__(self, current_user: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.current_user = current_user
        self._products_cache: dict[int, dict] = {}
        self._low_stock_rows: list[dict] = []
        self._expired_rows: list[dict] = []
        self._opname_items: list[dict] = []
        self._build_ui()
        self.refresh_data()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        # === Header ===
        header_row = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel("Inventaris & Mutasi Stok")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            "Input barang masuk dari supplier (otomatis update stok & HPP), stok opname, "
            "catat barang rusak, serta pantau alert stok menipis."
        )
        subtitle.setObjectName("MutedLabel")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        header_row.addLayout(title_box, 1)

        self.refresh_btn = QPushButton("Refresh Data")
        self.refresh_btn.clicked.connect(self.refresh_data)
        header_row.addWidget(self.refresh_btn)
        layout.addLayout(header_row)

        # === Form Restok / Mutasi Stok ===
        form_group = QGroupBox("Form Restok && Penyesuaian Stok")
        form_layout = QFormLayout(form_group)
        form_layout.setSpacing(8)

        scan_row = QHBoxLayout()
        self.barcode_input = QLineEdit()
        self.barcode_input.setPlaceholderText(
            "Scan barcode atau ketik nama barang lalu tekan Enter..."
        )
        self.barcode_input.returnPressed.connect(self._handle_barcode_lookup)
        self.find_btn = QPushButton("Cari")
        self.find_btn.setFixedWidth(80)
        self.find_btn.clicked.connect(self._handle_barcode_lookup)
        self.browse_product_btn = QPushButton("Pilih dari Daftar...")
        self.browse_product_btn.clicked.connect(self._open_product_picker)
        scan_row.addWidget(self.barcode_input, 1)
        scan_row.addWidget(self.find_btn)
        scan_row.addWidget(self.browse_product_btn)

        self.product_combo = QComboBox()
        self.product_combo.currentIndexChanged.connect(self._on_product_changed)

        self.product_info_label = QLabel("Pilih produk untuk melihat stok & HPP saat ini.")
        self.product_info_label.setObjectName("MutedLabel")

        self.tipe_combo = QComboBox()
        self.tipe_combo.addItem("Barang Masuk / Restok Supplier", "masuk")
        self.tipe_combo.addItem("Stok Opname (Set Stok Fisik Terbaru)", "opname")
        self.tipe_combo.addItem("Barang Rusak / Kedaluwarsa", "rusak")
        self.tipe_combo.addItem("Stok Keluar Manual", "keluar")
        self.tipe_combo.currentIndexChanged.connect(self._on_tipe_changed)

        self.qty_label = QLabel("Jumlah Masuk (Qty) *:")
        qty_row = QHBoxLayout()
        self.qty_spin = FlexDoubleSpinBox()
        self.qty_spin.setRange(0.0, 1_000_000.0)
        self.qty_spin.setValue(1.0)
        self.qty_spin.valueChanged.connect(self._update_conversion_preview)

        self.unit_combo = QComboBox()
        self.unit_combo.setMinimumWidth(170)
        self.unit_combo.currentIndexChanged.connect(self._on_unit_changed)
        qty_row.addWidget(self.qty_spin, 1)
        qty_row.addWidget(QLabel("Satuan:"))
        qty_row.addWidget(self.unit_combo)

        self.unit_conversion_label = QLabel("")
        self.unit_conversion_label.setObjectName("MutedLabel")
        self.unit_conversion_label.setVisible(False)

        hpp_row = QHBoxLayout()
        self.update_hpp_cb = QCheckBox("Perbarui HPP (Harga Beli Baru):")
        self.update_hpp_cb.toggled.connect(self._on_update_hpp_toggled)
        self.new_hpp_spin = FlexDoubleSpinBox()
        self.new_hpp_spin.setRange(0.0, 100_000_000.0)
        self.new_hpp_spin.setDecimals(0)
        self.new_hpp_spin.setSingleStep(500.0)
        self.new_hpp_spin.setPrefix("Rp ")
        self.new_hpp_spin.setGroupSeparatorShown(True)
        self.new_hpp_spin.setEnabled(False)
        self.new_hpp_spin.valueChanged.connect(self._update_conversion_preview)
        hpp_row.addWidget(self.update_hpp_cb)
        hpp_row.addWidget(self.new_hpp_spin, 1)

        self.keterangan_input = QLineEdit()
        self.keterangan_input.setPlaceholderText(
            "Contoh: Restok dari Supplier Jaya / Opname akhir pekan / Kemasan sobek"
        )

        submit_row = QHBoxLayout()
        self.submit_btn = QPushButton("Simpan Mutasi Stok")
        self.submit_btn.setObjectName("SuccessButton")
        self.submit_btn.setMinimumHeight(34)
        self.submit_btn.setMinimumWidth(180)
        self.submit_btn.clicked.connect(self._handle_submit)
        submit_row.addWidget(self.submit_btn)
        submit_row.addStretch(1)

        form_layout.addRow("Scan / Cari Cepat:", scan_row)
        form_layout.addRow("Pilih Produk *:", self.product_combo)
        form_layout.addRow("Info Produk:", self.product_info_label)
        form_layout.addRow("Jenis Mutasi *:", self.tipe_combo)
        form_layout.addRow(self.qty_label, qty_row)
        form_layout.addRow("", self.unit_conversion_label)
        form_layout.addRow("Update HPP:", hpp_row)
        form_layout.addRow("Keterangan:", self.keterangan_input)
        form_layout.addRow("", submit_row)

        layout.addWidget(form_group)

        # === Tab Alert Stok Menipis & Riwayat Mutasi ===
        self.tabs = QTabWidget()

        # Tab 1: Alert Stok Menipis
        low_tab = QWidget()
        low_layout = QVBoxLayout(low_tab)
        low_layout.setContentsMargins(12, 12, 12, 12)
        low_layout.setSpacing(8)

        low_top = QHBoxLayout()
        self.low_stock_info = QLabel("Daftar produk aktif dengan stok ≤ stok minimum.")
        self.low_stock_info.setObjectName("MutedLabel")
        self.select_for_restock_btn = QPushButton("Pilih untuk Restok")
        self.select_for_restock_btn.setObjectName("WarningButton")
        self.select_for_restock_btn.clicked.connect(self._select_low_stock_product)
        low_top.addWidget(self.low_stock_info, 1)
        low_top.addWidget(self.select_for_restock_btn)
        low_layout.addLayout(low_top)

        self.low_stock_table = QTableWidget(0, 7)
        self.low_stock_table.setHorizontalHeaderLabels(
            ["Barcode", "Nama Produk", "Kategori", "Satuan", "Stok", "Stok Min", "Status"]
        )
        self.low_stock_table.setAlternatingRowColors(True)
        self.low_stock_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.low_stock_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.low_stock_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.low_stock_table.verticalHeader().setVisible(False)
        self.low_stock_table.verticalHeader().setDefaultSectionSize(30)
        self.low_stock_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch
        )
        low_widths = {0: 120, 2: 120, 3: 65, 4: 75, 5: 75, 6: 82}
        for col, width in low_widths.items():
            self.low_stock_table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.Interactive
            )
            self.low_stock_table.setColumnWidth(col, width)
        self.low_stock_table.doubleClicked.connect(self._select_low_stock_product)
        low_layout.addWidget(self.low_stock_table, 1)

        # Tab 2: Riwayat Mutasi Stok
        history_tab = QWidget()
        history_layout = QVBoxLayout(history_tab)
        history_layout.setContentsMargins(12, 12, 12, 12)
        history_layout.setSpacing(8)

        history_filter_row = QHBoxLayout()
        history_filter_row.addWidget(QLabel("Filter Tipe Mutasi:"))
        self.history_tipe_filter = QComboBox()
        self.history_tipe_filter.addItem("Semua Mutasi", None)
        self.history_tipe_filter.addItem("Masuk (Restok)", "masuk")
        self.history_tipe_filter.addItem("Keluar (Penjualan/Manual)", "keluar")
        self.history_tipe_filter.addItem("Opname", "opname")
        self.history_tipe_filter.addItem("Rusak", "rusak")
        self.history_tipe_filter.currentIndexChanged.connect(self._load_history_table)
        history_filter_row.addWidget(self.history_tipe_filter)
        history_filter_row.addStretch(1)
        history_layout.addLayout(history_filter_row)

        self.history_table = QTableWidget(0, 7)
        self.history_table.setHorizontalHeaderLabels(
            ["Waktu", "Barcode", "Produk", "Tipe", "Qty", "Keterangan", "Operator"]
        )
        self.history_table.setAlternatingRowColors(True)
        self.history_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.history_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.history_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.history_table.verticalHeader().setVisible(False)
        self.history_table.verticalHeader().setDefaultSectionSize(30)
        self.history_table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.Stretch
        )
        self.history_table.horizontalHeader().setSectionResizeMode(
            5, QHeaderView.ResizeMode.Stretch
        )
        hist_widths = {0: 138, 1: 115, 3: 75, 4: 90, 6: 105}
        for col, width in hist_widths.items():
            self.history_table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.Interactive
            )
            self.history_table.setColumnWidth(col, width)
        history_layout.addWidget(self.history_table, 1)

        self.tabs.addTab(low_tab, "Alert Stok Menipis")
        self.tabs.addTab(history_tab, "Riwayat Mutasi Stok")
        self.tabs.addTab(self._build_expired_tab(), "Expired Date (Kadaluwarsa)")
        self.tabs.addTab(self._build_opname_tab(), "Stok Opname Cepat")
        layout.addWidget(self.tabs, 1)

    @staticmethod
    def _format_combo_label(prod: dict) -> str:
        barcode = prod.get("barcode") or "-"
        stok_str = format_qty(prod["stok"], prod["is_curah"])
        return f"{prod['nama']} [{barcode}] — Stok: {stok_str} {prod['satuan']}"

    def _select_or_add_product_in_combo(self, product: dict) -> None:
        pid = int(product["id"])
        self._products_cache[pid] = product
        idx = self.product_combo.findData(pid)
        if idx < 0:
            self.product_combo.addItem(self._format_combo_label(product), pid)
            idx = self.product_combo.count() - 1
        else:
            self.product_combo.setItemText(idx, self._format_combo_label(product))
        self.product_combo.setCurrentIndex(idx)

    def refresh_data(self) -> None:
        """Memuat ulang daftar produk (dibatasi agar cepat), alert stok, expired date, dan riwayat mutasi."""
        selected_pid = self.product_combo.currentData()
        products = product_repo.list_products(active_only=True, limit=_MAX_COMBO_PRODUCTS)
        self._products_cache = {int(p["id"]): p for p in products}

        if selected_pid is not None and int(selected_pid) not in self._products_cache:
            fresh_selected = product_repo.get_product(int(selected_pid))
            if fresh_selected is not None and int(fresh_selected.get("is_active", 1)) == 1:
                products.insert(0, fresh_selected)
                self._products_cache[int(fresh_selected["id"])] = fresh_selected

        self.product_combo.blockSignals(True)
        self.product_combo.clear()
        for prod in products:
            self.product_combo.addItem(self._format_combo_label(prod), int(prod["id"]))
        if selected_pid is not None:
            idx = self.product_combo.findData(selected_pid)
            if idx >= 0:
                self.product_combo.setCurrentIndex(idx)
        self.product_combo.blockSignals(False)

        self._on_product_changed()
        self._on_tipe_changed()
        self._load_low_stock_table()
        self._load_history_table()
        self._load_expired_table()

    def _current_product(self) -> Optional[dict]:
        pid = self.product_combo.currentData()
        if pid is None:
            return None
        return self._products_cache.get(int(pid))

    def _current_unit_info(self) -> tuple[Optional[int], float, str]:
        data = self.unit_combo.currentData()
        if isinstance(data, tuple) and len(data) == 3:
            return data[0], float(data[1]), str(data[2])
        prod = self._current_product()
        return None, 1.0, str(prod["satuan"]) if prod else "pcs"

    def _populate_unit_combo(
        self,
        prod: dict,
        select_unit_id: Optional[int] = None,
    ) -> None:
        base_satuan = str(prod["satuan"])
        units = product_repo.get_product_units(int(prod["id"]))

        self.unit_combo.blockSignals(True)
        self.unit_combo.clear()
        self.unit_combo.addItem(f"{base_satuan} (satuan dasar)", (None, 1.0, base_satuan))
        select_idx = 0
        for u in units:
            conv = float(u["konversi"])
            conv_str = format_qty(conv, prod["is_curah"])
            label = f"{u['nama_satuan']} (×{conv_str} {base_satuan})"
            self.unit_combo.addItem(label, (int(u["id"]), conv, str(u["nama_satuan"])))
            if select_unit_id is not None and int(u["id"]) == int(select_unit_id):
                select_idx = self.unit_combo.count() - 1
        self.unit_combo.setCurrentIndex(select_idx)
        self.unit_combo.setEnabled(self.unit_combo.count() > 1)
        self.unit_combo.blockSignals(False)

    def _open_product_picker(self) -> None:
        dialog = SearchProductDialog(
            initial_keyword=self.barcode_input.text().strip(),
            parent=self,
            allow_out_of_stock=True,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.selected_product is not None:
            self._select_or_add_product_in_combo(dialog.selected_product)
            self.barcode_input.clear()
            self.qty_spin.setFocus()
            self.qty_spin.selectAll()

    def _handle_barcode_lookup(self) -> None:
        keyword = self.barcode_input.text().strip()
        if not keyword:
            self._open_product_picker()
            return
        product = product_repo.get_by_barcode(keyword, active_only=True)
        matched_unit = product.get("matched_unit") if product is not None else None
        if product is None:
            matches = product_repo.search_products(keyword, active_only=True, limit=1)
            product = matches[0] if matches else None

        if product is None:
            QMessageBox.information(
                self,
                "Produk Tidak Ditemukan",
                f"Tidak ditemukan produk aktif untuk '{keyword}'.",
            )
            self.barcode_input.selectAll()
            return

        self._select_or_add_product_in_combo(product)
        if matched_unit is not None:
            self._populate_unit_combo(product, select_unit_id=int(matched_unit["id"]))
            self._on_unit_changed()
        self.qty_spin.setFocus()
        self.qty_spin.selectAll()
        self.barcode_input.clear()

    def _on_product_changed(self) -> None:
        prod = self._current_product()
        has_prod = prod is not None
        self.submit_btn.setEnabled(has_prod)
        self.qty_spin.setEnabled(has_prod)
        self.tipe_combo.setEnabled(has_prod)
        self.keterangan_input.setEnabled(has_prod)
        if not has_prod:
            self.unit_combo.clear()
            self.unit_combo.setEnabled(False)
            self.unit_conversion_label.setVisible(False)
            self.update_hpp_cb.setChecked(False)
            self.update_hpp_cb.setEnabled(False)
            self.new_hpp_spin.setEnabled(False)
            self.product_info_label.setText(
                "Belum ada produk aktif. Tambahkan barang terlebih dahulu di menu Master Barang atau Import Excel/PDF."
            )
            return

        is_curah = int(prod["is_curah"]) == 1
        decimals = 3 if is_curah else 0
        step = 0.5 if is_curah else 1.0
        self.qty_spin.setDecimals(decimals)
        self.qty_spin.setSingleStep(step)

        self._populate_unit_combo(prod)

        stok_str = format_qty(prod["stok"], prod["is_curah"])
        min_str = format_qty(prod["stok_minimum"], prod["is_curah"])
        hpp_str = format_rupiah(prod["harga_beli"])
        tipe_str = "Barang Curah (Desimal)" if is_curah else "Barang Satuan (Bulat)"
        self.product_info_label.setText(
            f"Stok: {stok_str} {prod['satuan']} (Min: {min_str})  |  "
            f"HPP: {hpp_str}/{prod['satuan']}  |  {tipe_str}"
        )
        self.new_hpp_spin.setValue(float(prod["harga_beli"]))

        if self.tipe_combo.currentData() == "opname":
            self.qty_spin.setValue(float(prod["stok"]))
        self._update_conversion_preview()

    def _on_unit_changed(self) -> None:
        prod = self._current_product()
        if prod is None:
            return
        _uid, konversi, unit_name = self._current_unit_info()
        if not self.update_hpp_cb.isChecked():
            self.new_hpp_spin.setValue(round(float(prod["harga_beli"]) * konversi, 0))
        self.update_hpp_cb.setText(f"Perbarui HPP (Harga Beli per {unit_name}):")
        self._update_conversion_preview()

    def _update_conversion_preview(self) -> None:
        prod = self._current_product()
        if prod is None:
            self.unit_conversion_label.setVisible(False)
            return
        _uid, konversi, unit_name = self._current_unit_info()
        if konversi == 1.0:
            self.unit_conversion_label.setVisible(False)
            return

        qty = float(self.qty_spin.value())
        base_qty = round(qty * konversi, 4)
        base_satuan = str(prod["satuan"])
        msg = (
            f"Konversi otomatis: {format_qty(qty, prod['is_curah'])} {unit_name} "
            f"× {format_qty(konversi, prod['is_curah'])} = "
            f"{format_qty(base_qty, prod['is_curah'])} {base_satuan}"
        )
        if self.update_hpp_cb.isEnabled() and self.update_hpp_cb.isChecked():
            base_hpp = round(float(self.new_hpp_spin.value()) / konversi, 2)
            msg += f"  |  HPP dasar tersimpan: {format_rupiah(base_hpp)}/{base_satuan}"
        self.unit_conversion_label.setText(msg)
        self.unit_conversion_label.setVisible(True)

    def _on_tipe_changed(self) -> None:
        tipe = self.tipe_combo.currentData()
        prod = self._current_product()
        if tipe == "masuk":
            self.qty_label.setText("Jumlah Masuk (Qty) *:")
            self.update_hpp_cb.setEnabled(True)
        elif tipe == "opname":
            self.qty_label.setText("Stok Fisik Baru *:")
            self.update_hpp_cb.setChecked(False)
            self.update_hpp_cb.setEnabled(False)
            if self.unit_combo.count() > 0:
                self.unit_combo.setCurrentIndex(0)
            if prod is not None:
                self.qty_spin.setValue(float(prod["stok"]))
        elif tipe == "rusak":
            self.qty_label.setText("Jumlah Rusak (Qty) *:")
            self.update_hpp_cb.setChecked(False)
            self.update_hpp_cb.setEnabled(False)
        else:
            self.qty_label.setText("Jumlah Keluar (Qty) *:")
            self.update_hpp_cb.setChecked(False)
            self.update_hpp_cb.setEnabled(False)

        self._on_update_hpp_toggled(self.update_hpp_cb.isChecked())

    def _on_update_hpp_toggled(self, checked: bool) -> None:
        self.new_hpp_spin.setEnabled(checked and self.update_hpp_cb.isEnabled())
        self._update_conversion_preview()

    def _handle_submit(self) -> None:
        prod = self._current_product()
        if prod is None:
            QMessageBox.warning(self, "Validasi", "Pilih produk terlebih dahulu.")
            return

        tipe = str(self.tipe_combo.currentData())
        raw_qty = float(self.qty_spin.value())
        _uid, konversi, unit_name = self._current_unit_info()
        base_qty = round(raw_qty * konversi, 4)

        keterangan = self.keterangan_input.text().strip() or f"Mutasi stok ({tipe})"
        if konversi != 1.0:
            qty_str = format_qty(raw_qty, prod["is_curah"])
            conv_str = format_qty(konversi, prod["is_curah"])
            keterangan = f"{keterangan} ({qty_str} {unit_name} × {conv_str} {prod['satuan']})"

        new_hpp: Optional[float] = None
        if self.update_hpp_cb.isEnabled() and self.update_hpp_cb.isChecked():
            entered_hpp = float(self.new_hpp_spin.value())
            new_hpp = round(entered_hpp / konversi, 2) if konversi != 1.0 else entered_hpp

        try:
            result = product_repo.adjust_stock(
                product_id=int(prod["id"]),
                tipe=tipe,
                qty=base_qty,
                keterangan=keterangan,
                user_id=int(self.current_user["id"]),
                new_harga_beli=new_hpp,
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Validasi Mutasi Stok", str(exc))
            return
        except Exception as exc:  # pragma: no cover
            QMessageBox.critical(self, "Kesalahan Database", str(exc))
            return

        self.keterangan_input.clear()
        self.update_hpp_cb.setChecked(False)
        self.refresh_data()
        self.stock_changed.emit()

        extra_unit_note = ""
        if konversi != 1.0:
            extra_unit_note = (
                f"Input: {format_qty(raw_qty, prod['is_curah'])} {unit_name} "
                f"= {format_qty(base_qty, prod['is_curah'])} {prod['satuan']}\n"
            )
        QMessageBox.information(
            self,
            "Mutasi Stok Tersimpan",
            (
                f"Produk: {prod['nama']}\n"
                f"Tipe: {tipe.upper()}\n"
                f"{extra_unit_note}"
                f"Stok: {format_qty(result['stok_sebelum'], prod['is_curah'])} → "
                f"{format_qty(result['stok_sesudah'], prod['is_curah'])} {prod['satuan']}\n"
                f"HPP Dasar: {format_rupiah(result['harga_beli'])}/{prod['satuan']}"
            ),
        )

    def _load_low_stock_table(self) -> None:
        summary = product_repo.get_low_stock_summary(sample_limit=1)
        total_low = int(summary["low_count"])
        rows = product_repo.get_low_stock_products(limit=_MAX_LOW_STOCK_ROWS)
        self._low_stock_rows = rows
        self.tabs.setTabText(0, f"Alert Stok Menipis ({total_low:,})")
        if total_low > len(rows):
            self.low_stock_info.setText(
                f"Menampilkan {len(rows):,} prioritas teratas dari {total_low:,} produk stok ≤ minimum. "
                "Gunakan 'Scan / Cari Cepat' atau 'Pilih dari Daftar...' untuk produk lainnya."
            )
        else:
            self.low_stock_info.setText("Daftar produk aktif dengan stok ≤ stok minimum.")

        bold_font = QFont()
        bold_font.setBold(True)
        bg_out, fg_out = QColor(COLOR_STOCK_OUT_BG), QColor(COLOR_STOCK_OUT_FG)
        bg_low, fg_low = QColor(COLOR_STOCK_LOW_BG), QColor(COLOR_STOCK_LOW_FG)

        self.low_stock_table.setUpdatesEnabled(False)
        try:
            self.low_stock_table.setRowCount(len(rows))
            for idx, prod in enumerate(rows):
                stok = float(prod["stok"])
                stok_min = float(prod["stok_minimum"])
                is_curah = int(prod["is_curah"])
                is_out = stok <= 0

                bg, fg = (bg_out, fg_out) if is_out else (bg_low, fg_low)
                status = "HABIS" if is_out else "MENIPIS"

                values = (
                    prod.get("barcode") or "-",
                    prod["nama"],
                    prod.get("nama_kategori") or "-",
                    prod["satuan"],
                    format_qty(stok, is_curah),
                    format_qty(stok_min, is_curah),
                    status,
                )
                for col_idx, text in enumerate(values):
                    item = QTableWidgetItem(text)
                    if col_idx in (4, 5):
                        item.setTextAlignment(
                            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                        )
                    elif col_idx in (3, 6):
                        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    if col_idx in (4, 6):
                        item.setFont(bold_font)
                    item.setBackground(bg)
                    item.setForeground(fg)
                    self.low_stock_table.setItem(idx, col_idx, item)
        finally:
            self.low_stock_table.setUpdatesEnabled(True)

    def _select_low_stock_product(self) -> None:
        row = self.low_stock_table.currentRow()
        if not (0 <= row < len(self._low_stock_rows)):
            QMessageBox.information(
                self,
                "Pilih Produk",
                "Pilih salah satu produk pada tabel Alert Stok Menipis terlebih dahulu.",
            )
            return
        prod = self._low_stock_rows[row]
        self._select_or_add_product_in_combo(prod)
        masuk_idx = self.tipe_combo.findData("masuk")
        if masuk_idx >= 0:
            self.tipe_combo.setCurrentIndex(masuk_idx)
        self.qty_spin.setFocus()
        self.qty_spin.selectAll()

    def _load_history_table(self) -> None:
        selected_tipe = self.history_tipe_filter.currentData()
        rows = product_repo.list_stock_movements(tipe=selected_tipe, limit=150)
        self.history_table.setRowCount(len(rows))

        color_map = {
            "masuk": COLOR_MOVE_MASUK_FG,
            "keluar": COLOR_MOVE_KELUAR_FG,
            "opname": COLOR_MOVE_OPNAME_FG,
            "rusak": COLOR_MOVE_RUSAK_FG,
        }
        bold_font = QFont()
        bold_font.setBold(True)

        for idx, move in enumerate(rows):
            tipe = move["tipe"]
            qty_str = format_qty(move["qty"], move["is_curah"])
            if tipe == "masuk":
                qty_display = f"+{qty_str} {move['satuan']}"
            elif tipe in ("keluar", "rusak"):
                qty_display = f"-{qty_str} {move['satuan']}"
            else:
                prefix = "+" if float(move["qty"]) > 0 else ""
                qty_display = f"{prefix}{qty_str} {move['satuan']}"

            values = [
                move["created_at"],
                move.get("barcode") or "-",
                move["nama_produk"],
                tipe.upper(),
                qty_display,
                move.get("keterangan") or "-",
                move["nama_user"],
            ]
            for col_idx, text in enumerate(values):
                item = QTableWidgetItem(text)
                if col_idx == 3:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    item.setFont(bold_font)
                    item.setForeground(QColor(color_map.get(tipe, "#0F172A")))
                elif col_idx == 4:
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                    item.setFont(bold_font)
                self.history_table.setItem(idx, col_idx, item)
            self.history_table.setRowHeight(idx, 32)

    # =========================================================================
    # Tab 3: Pelacakan Tanggal Kedaluwarsa / Expired Date (v1.5.6)
    # =========================================================================
    def _build_expired_tab(self) -> QWidget:
        tab = QWidget()
        vbox = QVBoxLayout(tab)
        vbox.setContentsMargins(10, 10, 10, 10)
        vbox.setSpacing(8)

        bar = QHBoxLayout()
        bar.setSpacing(6)
        self.exp_filter_combo = QComboBox()
        self.exp_filter_combo.addItem("Akan Expired ≤ 30 Hari", 30)
        self.exp_filter_combo.addItem("Kritis ≤ 7 Hari", 7)
        self.exp_filter_combo.addItem("Sudah Kedaluwarsa", -1)
        self.exp_filter_combo.addItem("Semua Batch", None)
        self.exp_filter_combo.currentIndexChanged.connect(self._load_expired_table)

        self.exp_date_input = QDateEdit(QDate.currentDate().addDays(30))
        self.exp_date_input.setCalendarPopup(True)
        self.exp_date_input.setDisplayFormat("yyyy-MM-dd")

        self.exp_qty_spin = FlexDoubleSpinBox()
        self.exp_qty_spin.setRange(0.001, 100_000.0)
        self.exp_qty_spin.setDecimals(0)
        self.exp_qty_spin.setValue(10.0)
        self.exp_qty_spin.setFixedWidth(85)

        self.exp_batch_input = QLineEdit()
        self.exp_batch_input.setPlaceholderText("Kode batch (opsional)")
        self.exp_batch_input.setFixedWidth(130)

        self.add_batch_btn = QPushButton("+ Catat Expired Produk Terpilih")
        self.add_batch_btn.setObjectName("PrimaryButton")
        self.add_batch_btn.clicked.connect(self._handle_add_batch)

        self.del_batch_btn = QPushButton("Hapus Batch")
        self.del_batch_btn.setObjectName("DangerButton")
        self.del_batch_btn.clicked.connect(self._handle_delete_batch)

        bar.addWidget(QLabel("Filter:"))
        bar.addWidget(self.exp_filter_combo)
        bar.addStretch(1)
        bar.addWidget(QLabel("Tgl Exp:"))
        bar.addWidget(self.exp_date_input)
        bar.addWidget(QLabel("Qty:"))
        bar.addWidget(self.exp_qty_spin)
        bar.addWidget(self.exp_batch_input)
        bar.addWidget(self.add_batch_btn)
        bar.addWidget(self.del_batch_btn)
        vbox.addLayout(bar)

        self.expired_table = QTableWidget(0, 7)
        self.expired_table.setHorizontalHeaderLabels(
            ["Barcode", "Nama Produk", "Batch", "Tgl Kedaluwarsa", "Sisa Hari", "Qty Batch", "Status"]
        )
        self.expired_table.setAlternatingRowColors(True)
        self.expired_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.expired_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.expired_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.expired_table.verticalHeader().setVisible(False)
        self.expired_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for col, w in ((0, 115), (2, 100), (3, 110), (4, 80), (5, 85), (6, 125)):
            self.expired_table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.Interactive
            )
            self.expired_table.setColumnWidth(col, w)
        vbox.addWidget(self.expired_table, 1)
        return tab

    def _load_expired_table(self) -> None:
        summary = inventory_repo.get_expiring_summary(days=30)
        self.tabs.setTabText(2, f"Expired Date ({summary['total_alert']})")
        days_opt = self.exp_filter_combo.currentData()
        rows = inventory_repo.list_expiring_batches(within_days=days_opt)
        self._expired_rows = rows
        bold = QFont()
        bold.setBold(True)

        self.expired_table.setUpdatesEnabled(False)
        try:
            self.expired_table.setRowCount(len(rows))
            for r, b in enumerate(rows):
                days_left = int(b["days_left"])
                vals = (
                    b.get("barcode") or "-",
                    b["produk_nama"],
                    b.get("batch_code") or "-",
                    b["expired_date"],
                    f"{days_left} hari" if days_left >= 0 else f"Lewat {abs(days_left)} hr",
                    f"{format_qty(b['qty'], b['is_curah'])} {b['satuan']}",
                    b["status_expired"],
                )
                for c, txt in enumerate(vals):
                    cell = QTableWidgetItem(txt)
                    if c in (3, 4, 6):
                        cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    elif c == 5:
                        cell.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    if days_left <= 7:
                        cell.setBackground(QColor(COLOR_STOCK_OUT_BG))
                        cell.setForeground(QColor(COLOR_STOCK_OUT_FG))
                        if c in (4, 6):
                            cell.setFont(bold)
                    elif days_left <= 30:
                        cell.setBackground(QColor(COLOR_STOCK_LOW_BG))
                        cell.setForeground(QColor(COLOR_STOCK_LOW_FG))
                    elif c == 6:
                        cell.setForeground(QColor(COLOR_STOCK_OK_FG))
                    self.expired_table.setItem(r, c, cell)
        finally:
            self.expired_table.setUpdatesEnabled(True)

    def _handle_add_batch(self) -> None:
        prod = self._current_product()
        if prod is None:
            QMessageBox.warning(self, "Pilih Produk", "Pilih produk pada form bagian atas terlebih dahulu.")
            return
        try:
            inventory_repo.add_product_batch(
                product_id=int(prod["id"]),
                expired_date=self.exp_date_input.date().toString("yyyy-MM-dd"),
                qty=float(self.exp_qty_spin.value()),
                batch_code=self.exp_batch_input.text().strip(),
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Validasi Batch", str(exc))
            return
        self.exp_batch_input.clear()
        self._load_expired_table()
        self.stock_changed.emit()

    def _handle_delete_batch(self) -> None:
        row = self.expired_table.currentRow()
        if not (0 <= row < len(self._expired_rows)):
            return
        batch = self._expired_rows[row]
        inventory_repo.delete_product_batch(int(batch["id"]))
        self._load_expired_table()
        self.stock_changed.emit()

    # =========================================================================
    # Tab 4: Mode Stok Opname Cepat Massal (v1.5.6)
    # =========================================================================
    def _build_opname_tab(self) -> QWidget:
        tab = QWidget()
        vbox = QVBoxLayout(tab)
        vbox.setContentsMargins(10, 10, 10, 10)
        vbox.setSpacing(8)

        scan_row = QHBoxLayout()
        self.opname_scan_input = QLineEdit()
        self.opname_scan_input.setPlaceholderText(
            "Scan barcode barang beruntun untuk menghitung stok fisik (+1 tiap scan), lalu tekan Enter..."
        )
        self.opname_scan_input.returnPressed.connect(self._handle_opname_scan)

        self.opname_pick_btn = QPushButton("+ Tambah Barang")
        self.opname_pick_btn.clicked.connect(self._handle_opname_pick)

        self.opname_clear_btn = QPushButton("Reset Daftar")
        self.opname_clear_btn.setObjectName("DangerButton")
        self.opname_clear_btn.clicked.connect(self._handle_opname_clear)

        scan_row.addWidget(self.opname_scan_input, 1)
        scan_row.addWidget(self.opname_pick_btn)
        scan_row.addWidget(self.opname_clear_btn)
        vbox.addLayout(scan_row)

        self.opname_table = QTableWidget(0, 7)
        self.opname_table.setHorizontalHeaderLabels(
            ["Barcode", "Nama Produk", "Stok Sistem", "Stok Fisik (Edit)", "Selisih Qty", "Selisih Nilai (HPP)", "Aksi"]
        )
        self.opname_table.setAlternatingRowColors(True)
        self.opname_table.verticalHeader().setVisible(False)
        self.opname_table.verticalHeader().setDefaultSectionSize(34)
        self.opname_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for col, w in ((0, 115), (2, 90), (3, 110), (4, 90), (5, 125), (6, 65)):
            self.opname_table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.Interactive
            )
            self.opname_table.setColumnWidth(col, w)
        vbox.addWidget(self.opname_table, 1)

        foot = QHBoxLayout()
        self.opname_summary_label = QLabel("Scan atau tambahkan barang untuk memulai stok opname.")
        self.opname_summary_label.setStyleSheet("font-weight: 700;")

        self.opname_apply_btn = QPushButton("Terapkan Semua Opname (1-Klik)")
        self.opname_apply_btn.setObjectName("SuccessButton")
        self.opname_apply_btn.setMinimumHeight(34)
        self.opname_apply_btn.setEnabled(False)
        self.opname_apply_btn.clicked.connect(self._handle_apply_opname)

        foot.addWidget(self.opname_summary_label, 1)
        foot.addWidget(self.opname_apply_btn)
        vbox.addLayout(foot)
        return tab

    def _handle_opname_scan(self) -> None:
        kw = self.opname_scan_input.text().strip()
        self.opname_scan_input.clear()
        if not kw:
            return
        prod = product_repo.get_by_barcode(kw, active_only=True)
        if prod is None:
            matches = product_repo.search_products(kw, active_only=True, limit=1)
            prod = matches[0] if matches else None
        if prod is None:
            QMessageBox.information(self, "Tidak Ditemukan", f"Produk '{kw}' tidak ditemukan.")
            return
        matched_u = prod.get("matched_unit")
        inc = float(matched_u["konversi"]) if matched_u is not None else 1.0
        self._add_or_increment_opname(prod, inc_qty=inc)

    def _handle_opname_pick(self) -> None:
        dlg = SearchProductDialog(initial_keyword="", parent=self, allow_out_of_stock=True)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.selected_product is not None:
            self._add_or_increment_opname(dlg.selected_product, inc_qty=None)

    def _add_or_increment_opname(self, prod: dict, inc_qty: Optional[float]) -> None:
        pid = int(prod["id"])
        for it in self._opname_items:
            if int(it["product_id"]) == pid:
                if inc_qty is not None:
                    it["stok_fisik"] = round(float(it["stok_fisik"]) + inc_qty, 3)
                self._render_opname_table()
                return
        fresh = product_repo.get_product(pid)
        if fresh is None:
            return
        start_fisik = float(inc_qty) if inc_qty is not None else float(fresh["stok"])
        self._opname_items.append(
            {
                "product_id": pid,
                "barcode": fresh.get("barcode") or "-",
                "nama": fresh["nama"],
                "satuan": fresh["satuan"],
                "is_curah": int(fresh["is_curah"]),
                "harga_beli": float(fresh["harga_beli"]),
                "stok_sistem": float(fresh["stok"]),
                "stok_fisik": start_fisik,
            }
        )
        self._render_opname_table()

    def _render_opname_table(self) -> None:
        self.opname_table.setUpdatesEnabled(False)
        try:
            self.opname_table.setRowCount(len(self._opname_items))
            for r, it in enumerate(self._opname_items):
                self.opname_table.setItem(r, 0, QTableWidgetItem(str(it["barcode"])))
                self.opname_table.setItem(r, 1, QTableWidgetItem(str(it["nama"])))
                sys_cell = QTableWidgetItem(
                    f"{format_qty(it['stok_sistem'], it['is_curah'])} {it['satuan']}"
                )
                sys_cell.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.opname_table.setItem(r, 2, sys_cell)

                spin = FlexDoubleSpinBox()
                spin.setRange(0.0, 1_000_000.0)
                spin.setDecimals(3 if it["is_curah"] else 0)
                spin.setValue(float(it["stok_fisik"]))
                spin.valueChanged.connect(lambda v, row=r: self._on_opname_qty_changed(row, v))
                self.opname_table.setCellWidget(r, 3, spin)

                self._update_opname_diff_cells(r)

                del_btn = QPushButton("Hapus")
                del_btn.setObjectName("DangerButton")
                del_btn.clicked.connect(lambda _c=False, row=r: self._remove_opname_row(row))
                self.opname_table.setCellWidget(r, 6, del_btn)
        finally:
            self.opname_table.setUpdatesEnabled(True)
        self._update_opname_summary()

    def _update_opname_diff_cells(self, row: int) -> None:
        it = self._opname_items[row]
        diff_q = round(float(it["stok_fisik"]) - float(it["stok_sistem"]), 4)
        diff_val = round(diff_q * float(it["harga_beli"]), 2)
        prefix = "+" if diff_q > 0 else ""
        q_cell = QTableWidgetItem(f"{prefix}{format_qty(diff_q, it['is_curah'])}")
        q_cell.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        v_cell = QTableWidgetItem(
            f"+{format_rupiah(diff_val)}" if diff_val > 0 else format_rupiah(diff_val)
        )
        v_cell.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        if diff_q < 0:
            q_cell.setForeground(QColor(COLOR_STOCK_OUT_FG))
            v_cell.setForeground(QColor(COLOR_STOCK_OUT_FG))
        elif diff_q > 0:
            q_cell.setForeground(QColor(COLOR_STOCK_OK_FG))
            v_cell.setForeground(QColor(COLOR_STOCK_OK_FG))
        self.opname_table.setItem(row, 4, q_cell)
        self.opname_table.setItem(row, 5, v_cell)

    def _on_opname_qty_changed(self, row: int, val: float) -> None:
        if 0 <= row < len(self._opname_items):
            self._opname_items[row]["stok_fisik"] = float(val)
            self._update_opname_diff_cells(row)
            self._update_opname_summary()

    def _remove_opname_row(self, row: int) -> None:
        if 0 <= row < len(self._opname_items):
            self._opname_items.pop(row)
            self._render_opname_table()

    def _handle_opname_clear(self) -> None:
        self._opname_items.clear()
        self._render_opname_table()

    def _update_opname_summary(self) -> None:
        n = len(self._opname_items)
        self.opname_apply_btn.setEnabled(n > 0)
        if n == 0:
            self.opname_summary_label.setText("Scan atau tambahkan barang untuk memulai stok opname.")
            return
        changed = sum(
            1 for it in self._opname_items
            if abs(float(it["stok_fisik"]) - float(it["stok_sistem"])) > 1e-9
        )
        total_val = sum(
            round((float(it["stok_fisik"]) - float(it["stok_sistem"])) * float(it["harga_beli"]), 2)
            for it in self._opname_items
        )
        sign = "+" if total_val > 0 else ""
        self.opname_summary_label.setText(
            f"{n} barang dicek ({changed} ada selisih)  |  Total Selisih Nilai HPP: {sign}{format_rupiah(total_val)}"
        )

    def _handle_apply_opname(self) -> None:
        if not self._opname_items:
            return
        try:
            res = inventory_repo.apply_stock_opname(
                opname_items=[
                    {"product_id": it["product_id"], "stok_fisik": it["stok_fisik"]}
                    for it in self._opname_items
                ],
                user_id=int(self.current_user["id"]),
            )
            audit_repo.log_action(
                aksi="STOK_OPNAME_MASSAL",
                entitas="products",
                detail=(
                    f"{res['adjusted_count']}/{res['total_checked']} barang disesuaikan, "
                    f"selisih nilai HPP {format_rupiah(res['total_selisih_nilai'])}"
                ),
                user=self.current_user,
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Validasi Opname", str(exc))
            return

        self._opname_items.clear()
        self._render_opname_table()
        self.refresh_data()
        self.stock_changed.emit()
        QMessageBox.information(
            self,
            "Stok Opname Diterapkan",
            (
                f"Barang diperiksa: {res['total_checked']}\n"
                f"Barang disesuaikan: {res['adjusted_count']}\n"
                f"Total Selisih Nilai HPP: {format_rupiah(res['total_selisih_nilai'])}"
            ),
        )

