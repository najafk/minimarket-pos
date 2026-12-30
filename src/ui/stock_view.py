"""Tampilan Inventaris & Stok (Restok barang masuk + update HPP, opname, rusak, alert & riwayat)."""

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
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

from src.models import product_repo
from src.ui.pos_dialogs import SearchProductDialog
from src.ui.styles import (
    COLOR_MOVE_KELUAR_FG,
    COLOR_MOVE_MASUK_FG,
    COLOR_MOVE_OPNAME_FG,
    COLOR_MOVE_RUSAK_FG,
    COLOR_STOCK_LOW_BG,
    COLOR_STOCK_LOW_FG,
    COLOR_STOCK_OUT_BG,
    COLOR_STOCK_OUT_FG,
    format_qty,
    format_rupiah,
)
from src.ui.widgets import FlexDoubleSpinBox

_MAX_COMBO_PRODUCTS = 200
_MAX_LOW_STOCK_ROWS = 200


class StockView(QWidget):
    """Halaman manajemen stok: restok supplier, opname, rusak, alert menipis, & riwayat mutasi."""

    stock_changed = Signal()

    def __init__(self, current_user: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.current_user = current_user
        self._products_cache: dict[int, dict] = {}
        self._low_stock_rows: list[dict] = []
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
        """Memuat ulang daftar produk (dibatasi agar cepat), alert stok menipis, dan riwayat mutasi."""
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
