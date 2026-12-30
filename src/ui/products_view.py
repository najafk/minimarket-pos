"""Tampilan Master Produk (CRUD barang, kategori, barang curah, & harga grosir bertingkat)."""

from pathlib import Path
import sqlite3
import threading
from typing import Callable, Optional

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from src.models import product_repo
from src.services import barcode_service, excel_import_service
from src.ui.label_print_dialog import LabelPrintDialog
from src.ui.styles import (
    COLOR_INACTIVE_BG,
    COLOR_INACTIVE_FG,
    COLOR_STOCK_LOW_BG,
    COLOR_STOCK_LOW_FG,
    COLOR_STOCK_OUT_BG,
    COLOR_STOCK_OUT_FG,
    format_qty,
    format_rupiah,
)
from src.ui.widgets import FlexDoubleSpinBox


class ProductDialog(QDialog):
    """Dialog Tambah / Edit Produk beserta pengaturan Harga Grosir Bertingkat."""

    def __init__(
        self,
        product: Optional[dict] = None,
        current_user: Optional[dict] = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.product = product
        self.current_user = current_user
        self.is_edit = product is not None
        self.setWindowTitle(
            f"Edit Produk — {product['nama']}" if self.is_edit else "Tambah Produk Baru"
        )
        self.setMinimumSize(620, 500)
        self.resize(700, 620)
        self._build_ui()
        self._load_categories()
        if self.is_edit:
            self._populate_fields()
        else:
            self._on_curah_toggled(False)

    def _build_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(14, 14, 14, 14)
        main_layout.setSpacing(10)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll_content = QWidget()
        content_layout = QVBoxLayout(scroll_content)
        content_layout.setContentsMargins(2, 2, 6, 2)
        content_layout.setSpacing(10)

        # === Informasi Dasar Produk ===
        info_group = QGroupBox("Informasi Produk")
        form = QFormLayout(info_group)
        form.setSpacing(8)

        barcode_row = QHBoxLayout()
        self.barcode_input = QLineEdit()
        self.barcode_input.setPlaceholderText("Scan / ketik barcode, atau klik Generate EAN-13")
        self.gen_barcode_btn = QPushButton("Generate EAN-13")
        self.gen_barcode_btn.setAutoDefault(False)
        self.gen_barcode_btn.setFixedWidth(122)
        self.gen_barcode_btn.setToolTip(
            "Buat barcode internal unik standar EAN-13 (prefiks 200) untuk barang tanpa barcode pabrik."
        )
        self.gen_barcode_btn.clicked.connect(self._handle_generate_barcode)
        barcode_row.addWidget(self.barcode_input, 1)
        barcode_row.addWidget(self.gen_barcode_btn)

        self.nama_input = QLineEdit()
        self.nama_input.setPlaceholderText("Contoh: Mie Instan Goreng / Beras Premium Curah")
        self.barcode_input.returnPressed.connect(self.nama_input.setFocus)

        cat_row = QHBoxLayout()
        self.category_combo = QComboBox()
        self.add_category_btn = QPushButton("+ Kategori")
        self.add_category_btn.setAutoDefault(False)
        self.add_category_btn.setFixedWidth(100)
        self.add_category_btn.clicked.connect(self._handle_add_category)
        cat_row.addWidget(self.category_combo, 1)
        cat_row.addWidget(self.add_category_btn)

        self.satuan_combo = QComboBox()
        self.satuan_combo.setEditable(True)
        self.satuan_combo.addItems(["pcs", "kg", "liter", "dus", "pack", "botol", "renceng"])

        self.is_curah_checkbox = QCheckBox(
            "Barang curah / timbangan (mendukung qty desimal, mis. 0.5 kg / 1.25 liter)"
        )
        self.is_curah_checkbox.toggled.connect(self._on_curah_toggled)

        self.harga_beli_spin = FlexDoubleSpinBox()
        self.harga_beli_spin.setRange(0.0, 100_000_000.0)
        self.harga_beli_spin.setDecimals(0)
        self.harga_beli_spin.setSingleStep(500.0)
        self.harga_beli_spin.setPrefix("Rp ")
        self.harga_beli_spin.setGroupSeparatorShown(True)

        self.harga_jual_spin = FlexDoubleSpinBox()
        self.harga_jual_spin.setRange(0.0, 100_000_000.0)
        self.harga_jual_spin.setDecimals(0)
        self.harga_jual_spin.setSingleStep(500.0)
        self.harga_jual_spin.setPrefix("Rp ")
        self.harga_jual_spin.setGroupSeparatorShown(True)

        self.stok_spin = FlexDoubleSpinBox()
        self.stok_spin.setRange(0.0, 1_000_000.0)

        self.stok_min_spin = FlexDoubleSpinBox()
        self.stok_min_spin.setRange(0.0, 1_000_000.0)
        self.stok_min_spin.setValue(5.0)

        self.is_active_checkbox = QCheckBox("Produk aktif (tampil di layar kasir POS)")
        self.is_active_checkbox.setChecked(True)

        form.addRow("Barcode / SKU:", barcode_row)
        form.addRow("Nama Produk *:", self.nama_input)
        form.addRow("Kategori:", cat_row)
        form.addRow("Satuan Dasar *:", self.satuan_combo)
        form.addRow("", self.is_curah_checkbox)
        form.addRow("HPP (Harga Beli):", self.harga_beli_spin)
        form.addRow("Harga Jual Normal:", self.harga_jual_spin)
        form.addRow(
            "Stok Saat Ini:" if self.is_edit else "Stok Awal:",
            self.stok_spin,
        )
        if self.is_edit:
            self.stok_spin.setEnabled(False)
            stok_note = QLabel(
                "Catatan: Perubahan stok produk yang sudah ada dilakukan melalui menu "
                "Stok / Restok agar tercatat di riwayat mutasi."
            )
            stok_note.setObjectName("MutedLabel")
            stok_note.setWordWrap(True)
            form.addRow("", stok_note)
        form.addRow("Stok Minimum Alert:", self.stok_min_spin)
        form.addRow("", self.is_active_checkbox)

        content_layout.addWidget(info_group)

        # === Harga Grosir / Bertingkat ===
        tier_group = QGroupBox("Harga Grosir / Bertingkat (Opsional)")
        tier_layout = QVBoxLayout(tier_group)
        tier_layout.setSpacing(8)

        tier_hint = QLabel(
            "Tambahkan tingkatan harga berdasarkan minimal jumlah beli pada satuan dasar "
            "(contoh: min qty 10 → Rp 2.700, min qty 24 → Rp 2.500)."
        )
        tier_hint.setObjectName("MutedLabel")
        tier_hint.setWordWrap(True)
        tier_layout.addWidget(tier_hint)

        tier_actions = QHBoxLayout()
        self.add_tier_btn = QPushButton("+ Tambah Tier Grosir")
        self.add_tier_btn.setAutoDefault(False)
        self.add_tier_btn.clicked.connect(lambda: self._add_tier_row())
        self.remove_tier_btn = QPushButton("Hapus Tier Terpilih")
        self.remove_tier_btn.setAutoDefault(False)
        self.remove_tier_btn.setObjectName("DangerButton")
        self.remove_tier_btn.clicked.connect(self._remove_selected_tier)
        tier_actions.addWidget(self.add_tier_btn)
        tier_actions.addWidget(self.remove_tier_btn)
        tier_actions.addStretch(1)
        tier_layout.addLayout(tier_actions)

        self.tiers_table = QTableWidget(0, 2)
        self.tiers_table.setHorizontalHeaderLabels(["Min Qty (≥)", "Harga Satuan Grosir (Rp)"])
        self.tiers_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )
        self.tiers_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch
        )
        self.tiers_table.verticalHeader().setVisible(False)
        self.tiers_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tiers_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tiers_table.setMinimumHeight(105)
        tier_layout.addWidget(self.tiers_table)

        content_layout.addWidget(tier_group)

        # === Multi-Satuan Tambahan (Pack / Lusin / Dus) ===
        unit_group = QGroupBox("Multi-Satuan Tambahan — Pack / Lusin / Dus (Opsional)")
        unit_layout = QVBoxLayout(unit_group)
        unit_layout.setSpacing(8)

        unit_hint = QLabel(
            "Daftarkan satuan lebih besar dengan isi konversi ke satuan dasar "
            "(mis. 'pack' isi 10 pcs, 'dus' isi 40 pcs) dan barcode kemasan masing-masing. "
            "Saat terjual atau restok dalam dus/pack, stok otomatis terkonversi ke satuan dasar."
        )
        unit_hint.setObjectName("MutedLabel")
        unit_hint.setWordWrap(True)
        unit_layout.addWidget(unit_hint)

        unit_actions = QHBoxLayout()
        self.add_unit_btn = QPushButton("+ Tambah Satuan")
        self.add_unit_btn.setAutoDefault(False)
        self.add_unit_btn.clicked.connect(lambda: self._add_unit_row())
        self.gen_unit_barcode_btn = QPushButton("Auto-Barcode Satuan")
        self.gen_unit_barcode_btn.setAutoDefault(False)
        self.gen_unit_barcode_btn.setToolTip(
            "Otomatis buat barcode EAN-13 untuk baris multi-satuan yang barcodenya masih kosong."
        )
        self.gen_unit_barcode_btn.clicked.connect(self._handle_generate_unit_barcodes)
        self.remove_unit_btn = QPushButton("Hapus Satuan Terpilih")
        self.remove_unit_btn.setAutoDefault(False)
        self.remove_unit_btn.setObjectName("DangerButton")
        self.remove_unit_btn.clicked.connect(self._remove_selected_unit)
        unit_actions.addWidget(self.add_unit_btn)
        unit_actions.addWidget(self.gen_unit_barcode_btn)
        unit_actions.addWidget(self.remove_unit_btn)
        unit_actions.addStretch(1)
        unit_layout.addLayout(unit_actions)

        self.units_table = QTableWidget(0, 4)
        self.units_table.setHorizontalHeaderLabels(
            ["Nama Satuan", "Isi (Konversi)", "Barcode Satuan", "Harga Jual (Rp)"]
        )
        self.units_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Interactive
        )
        self.units_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Interactive
        )
        self.units_table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.Stretch
        )
        self.units_table.horizontalHeader().setSectionResizeMode(
            3, QHeaderView.ResizeMode.Interactive
        )
        self.units_table.setColumnWidth(0, 110)
        self.units_table.setColumnWidth(1, 105)
        self.units_table.setColumnWidth(3, 145)
        self.units_table.verticalHeader().setVisible(False)
        self.units_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.units_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.units_table.setMinimumHeight(115)
        unit_layout.addWidget(self.units_table)

        content_layout.addWidget(unit_group)
        scroll.setWidget(scroll_content)
        main_layout.addWidget(scroll, 1)

        # === Tombol Aksi Dialog (Selalu Terlihat di Bawah) ===
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.cancel_btn = QPushButton("Batal")
        self.cancel_btn.setAutoDefault(False)
        self.cancel_btn.clicked.connect(self.reject)
        self.save_btn = QPushButton("Simpan Produk")
        self.save_btn.setObjectName("PrimaryButton")
        self.save_btn.setAutoDefault(False)
        self.save_btn.setMinimumWidth(140)
        self.save_btn.clicked.connect(self._handle_save)
        btn_row.addWidget(self.cancel_btn)
        btn_row.addWidget(self.save_btn)
        main_layout.addLayout(btn_row)

    def _load_categories(self, select_category_id: Optional[int] = None) -> None:
        current_selection = (
            select_category_id
            if select_category_id is not None
            else self.category_combo.currentData()
        )
        self.category_combo.clear()
        self.category_combo.addItem("— Tanpa Kategori —", None)
        for cat in product_repo.list_categories():
            self.category_combo.addItem(cat["nama_kategori"], cat["id"])

        if current_selection is not None:
            idx = self.category_combo.findData(current_selection)
            if idx >= 0:
                self.category_combo.setCurrentIndex(idx)

    def _handle_add_category(self) -> None:
        nama, ok = QInputDialog.getText(
            self,
            "Tambah Kategori Baru",
            "Nama kategori:",
        )
        if not ok or not nama.strip():
            return
        try:
            created = product_repo.create_category(nama.strip())
        except sqlite3.IntegrityError:
            QMessageBox.warning(self, "Duplikat", "Nama kategori tersebut sudah ada.")
            return
        except ValueError as exc:
            QMessageBox.warning(self, "Validasi", str(exc))
            return
        self._load_categories(select_category_id=created["id"])

    def _on_curah_toggled(self, checked: bool) -> None:
        decimals = 3 if checked else 0
        step = 0.25 if checked else 1.0
        self.stok_spin.setDecimals(decimals)
        self.stok_spin.setSingleStep(step)
        self.stok_min_spin.setDecimals(decimals)
        self.stok_min_spin.setSingleStep(step)

        for row in range(self.tiers_table.rowCount()):
            qty_widget = self.tiers_table.cellWidget(row, 0)
            if isinstance(qty_widget, QDoubleSpinBox):
                qty_widget.setDecimals(decimals)
                qty_widget.setSingleStep(step)

        for row in range(self.units_table.rowCount()):
            conv_widget = self.units_table.cellWidget(row, 1)
            if isinstance(conv_widget, QDoubleSpinBox):
                conv_widget.setDecimals(decimals)
                conv_widget.setSingleStep(step)

    def _add_tier_row(
        self,
        min_qty: float = 10.0,
        harga_satuan: Optional[float] = None,
    ) -> None:
        row = self.tiers_table.rowCount()
        self.tiers_table.insertRow(row)

        is_curah = self.is_curah_checkbox.isChecked()
        qty_spin = FlexDoubleSpinBox()
        qty_spin.setRange(0.01 if is_curah else 1.0, 1_000_000.0)
        qty_spin.setDecimals(3 if is_curah else 0)
        qty_spin.setSingleStep(0.5 if is_curah else 1.0)
        qty_spin.setValue(float(min_qty))

        price_spin = FlexDoubleSpinBox()
        price_spin.setRange(0.0, 100_000_000.0)
        price_spin.setDecimals(0)
        price_spin.setSingleStep(100.0)
        price_spin.setPrefix("Rp ")
        price_spin.setGroupSeparatorShown(True)
        default_price = (
            float(harga_satuan)
            if harga_satuan is not None
            else self.harga_jual_spin.value()
        )
        price_spin.setValue(default_price)

        self.tiers_table.setCellWidget(row, 0, qty_spin)
        self.tiers_table.setCellWidget(row, 1, price_spin)
        self.tiers_table.setRowHeight(row, 38)

    def _remove_selected_tier(self) -> None:
        row = self.tiers_table.currentRow()
        if row >= 0:
            self.tiers_table.removeRow(row)

    def _add_unit_row(
        self,
        nama_satuan: str = "",
        konversi: float = 12.0,
        barcode: str = "",
        harga_jual: Optional[float] = None,
    ) -> None:
        row = self.units_table.rowCount()
        self.units_table.insertRow(row)

        name_combo = QComboBox()
        name_combo.setEditable(True)
        name_combo.addItems(["pack", "lusin", "dus", "karton", "slop", "renceng", "box"])
        if nama_satuan:
            idx = name_combo.findText(nama_satuan)
            if idx >= 0:
                name_combo.setCurrentIndex(idx)
            else:
                name_combo.setEditText(nama_satuan)
        else:
            preset_order = ["pack", "lusin", "dus", "karton"]
            name_combo.setCurrentText(preset_order[min(row, len(preset_order) - 1)])

        is_curah = self.is_curah_checkbox.isChecked()
        conv_spin = FlexDoubleSpinBox()
        conv_spin.setRange(0.001 if is_curah else 1.0, 100_000.0)
        conv_spin.setDecimals(3 if is_curah else 0)
        conv_spin.setSingleStep(0.5 if is_curah else 1.0)
        conv_spin.setValue(float(konversi))

        bc_input = QLineEdit()
        bc_input.setPlaceholderText("Barcode kemasan (opsional)")
        if barcode:
            bc_input.setText(barcode)

        price_spin = FlexDoubleSpinBox()
        price_spin.setRange(0.0, 100_000_000.0)
        price_spin.setDecimals(0)
        price_spin.setSingleStep(500.0)
        price_spin.setPrefix("Rp ")
        price_spin.setGroupSeparatorShown(True)
        default_price = (
            float(harga_jual)
            if harga_jual is not None
            else round(self.harga_jual_spin.value() * float(konversi), 0)
        )
        price_spin.setValue(default_price)

        self.units_table.setCellWidget(row, 0, name_combo)
        self.units_table.setCellWidget(row, 1, conv_spin)
        self.units_table.setCellWidget(row, 2, bc_input)
        self.units_table.setCellWidget(row, 3, price_spin)
        self.units_table.setRowHeight(row, 38)

    def _remove_selected_unit(self) -> None:
        row = self.units_table.currentRow()
        if row >= 0:
            self.units_table.removeRow(row)

    def _collect_form_barcodes(self) -> set[str]:
        codes: set[str] = set()
        main_bc = self.barcode_input.text().strip()
        if main_bc:
            codes.add(main_bc)
        for row in range(self.units_table.rowCount()):
            bc_widget = self.units_table.cellWidget(row, 2)
            if isinstance(bc_widget, QLineEdit) and bc_widget.text().strip():
                codes.add(bc_widget.text().strip())
        return codes

    def _handle_generate_barcode(self) -> None:
        current = self.barcode_input.text().strip()
        if current:
            reply = QMessageBox.question(
                self,
                "Ganti Barcode Saat Ini?",
                f"Kolom barcode sudah berisi '{current}'.\n"
                "Ganti dengan barcode EAN-13 internal baru?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
        existing = self._collect_form_barcodes()
        new_code = barcode_service.generate_unique_ean13(existing_codes=existing)
        self.barcode_input.setText(new_code)
        self.barcode_input.setFocus()
        self.barcode_input.selectAll()

    def _handle_generate_unit_barcodes(self) -> None:
        if self.units_table.rowCount() == 0:
            QMessageBox.information(
                self,
                "Belum Ada Multi-Satuan",
                "Tambahkan baris multi-satuan terlebih dahulu dengan klik '+ Tambah Satuan'.",
            )
            return
        existing = self._collect_form_barcodes()
        filled = 0
        for row in range(self.units_table.rowCount()):
            bc_widget = self.units_table.cellWidget(row, 2)
            if isinstance(bc_widget, QLineEdit) and not bc_widget.text().strip():
                code = barcode_service.generate_unique_ean13(existing_codes=existing)
                existing.add(code)
                bc_widget.setText(code)
                filled += 1
        if filled == 0:
            QMessageBox.information(
                self,
                "Semua Satuan Sudah Terisi",
                "Seluruh baris multi-satuan sudah memiliki barcode.",
            )

    def _populate_fields(self) -> None:
        assert self.product is not None
        self.barcode_input.setText(self.product.get("barcode") or "")
        self.nama_input.setText(self.product.get("nama") or "")

        cat_id = self.product.get("category_id")
        if cat_id is not None:
            idx = self.category_combo.findData(cat_id)
            if idx >= 0:
                self.category_combo.setCurrentIndex(idx)

        satuan = self.product.get("satuan") or "pcs"
        idx_sat = self.satuan_combo.findText(satuan)
        if idx_sat >= 0:
            self.satuan_combo.setCurrentIndex(idx_sat)
        else:
            self.satuan_combo.setEditText(satuan)

        is_curah = bool(self.product.get("is_curah", 0))
        self.is_curah_checkbox.setChecked(is_curah)
        self._on_curah_toggled(is_curah)

        self.harga_beli_spin.setValue(float(self.product.get("harga_beli", 0.0)))
        self.harga_jual_spin.setValue(float(self.product.get("harga_jual", 0.0)))
        self.stok_spin.setValue(float(self.product.get("stok", 0.0)))
        self.stok_min_spin.setValue(float(self.product.get("stok_minimum", 5.0)))
        self.is_active_checkbox.setChecked(bool(self.product.get("is_active", 1)))

        pid = int(self.product["id"])
        tiers = product_repo.get_product_tiers(pid)
        for tier in tiers:
            self._add_tier_row(
                min_qty=float(tier["min_qty"]),
                harga_satuan=float(tier["harga_satuan"]),
            )

        units = product_repo.get_product_units(pid)
        for unit in units:
            self._add_unit_row(
                nama_satuan=str(unit["nama_satuan"]),
                konversi=float(unit["konversi"]),
                barcode=str(unit.get("barcode") or ""),
                harga_jual=float(unit["harga_jual"]),
            )

    def _collect_tiers(self) -> list[tuple[float, float]]:
        tiers: list[tuple[float, float]] = []
        seen_qty: set[float] = set()
        for row in range(self.tiers_table.rowCount()):
            qty_widget = self.tiers_table.cellWidget(row, 0)
            price_widget = self.tiers_table.cellWidget(row, 1)
            if not isinstance(qty_widget, QDoubleSpinBox) or not isinstance(
                price_widget, QDoubleSpinBox
            ):
                continue
            min_qty = float(qty_widget.value())
            harga_satuan = float(price_widget.value())
            if min_qty <= 0:
                raise ValueError(f"Baris tier #{row + 1}: Min Qty harus lebih besar dari 0.")
            if min_qty in seen_qty:
                raise ValueError(
                    f"Terdapat duplikat Min Qty ({min_qty}) pada daftar harga grosir."
                )
            seen_qty.add(min_qty)
            tiers.append((min_qty, harga_satuan))
        return tiers

    def _collect_units(self, base_satuan: str, base_barcode: Optional[str]) -> list[dict]:
        units: list[dict] = []
        seen_names: set[str] = set()
        seen_barcodes: set[str] = set()
        base_lower = base_satuan.strip().lower()

        for row in range(self.units_table.rowCount()):
            name_widget = self.units_table.cellWidget(row, 0)
            conv_widget = self.units_table.cellWidget(row, 1)
            bc_widget = self.units_table.cellWidget(row, 2)
            price_widget = self.units_table.cellWidget(row, 3)
            if (
                not isinstance(name_widget, QComboBox)
                or not isinstance(conv_widget, QDoubleSpinBox)
                or not isinstance(bc_widget, QLineEdit)
                or not isinstance(price_widget, QDoubleSpinBox)
            ):
                continue

            nama_satuan = name_widget.currentText().strip()
            if not nama_satuan:
                raise ValueError(f"Baris multi-satuan #{row + 1}: Nama satuan wajib diisi.")
            if nama_satuan.lower() == base_lower:
                raise ValueError(
                    f"Baris multi-satuan #{row + 1}: '{nama_satuan}' sama dengan satuan dasar '{base_satuan}'."
                )
            if nama_satuan.lower() in seen_names:
                raise ValueError(f"Duplikat nama multi-satuan: '{nama_satuan}'.")
            seen_names.add(nama_satuan.lower())

            konversi = float(conv_widget.value())
            if konversi <= 0:
                raise ValueError(f"Baris multi-satuan #{row + 1}: Isi konversi harus > 0.")

            barcode = bc_widget.text().strip() or None
            if barcode is not None:
                if base_barcode is not None and barcode == base_barcode:
                    raise ValueError(
                        f"Barcode satuan '{nama_satuan}' tidak boleh sama dengan barcode utama produk."
                    )
                if barcode in seen_barcodes:
                    raise ValueError(f"Duplikat barcode multi-satuan: '{barcode}'.")
                seen_barcodes.add(barcode)

            harga_jual = float(price_widget.value())
            units.append(
                {
                    "nama_satuan": nama_satuan,
                    "konversi": konversi,
                    "barcode": barcode,
                    "harga_jual": harga_jual,
                }
            )
        return units

    def _handle_save(self) -> None:
        nama = self.nama_input.text().strip()
        satuan = self.satuan_combo.currentText().strip()
        if not nama:
            QMessageBox.warning(self, "Validasi", "Nama produk wajib diisi.")
            self.nama_input.setFocus()
            return
        if not satuan:
            QMessageBox.warning(self, "Validasi", "Satuan produk wajib diisi.")
            self.satuan_combo.setFocus()
            return

        try:
            barcode = self.barcode_input.text().strip() or None
            tiers = self._collect_tiers()
            units = self._collect_units(base_satuan=satuan, base_barcode=barcode)
            category_id = self.category_combo.currentData()
            is_curah = 1 if self.is_curah_checkbox.isChecked() else 0
            harga_beli = float(self.harga_beli_spin.value())
            harga_jual = float(self.harga_jual_spin.value())
            stok_min = float(self.stok_min_spin.value())
            is_active = 1 if self.is_active_checkbox.isChecked() else 0

            if self.is_edit and self.product is not None:
                saved = product_repo.update_product(
                    int(self.product["id"]),
                    barcode=barcode,
                    nama=nama,
                    category_id=category_id,
                    satuan=satuan,
                    is_curah=is_curah,
                    harga_beli=harga_beli,
                    harga_jual=harga_jual,
                    stok_minimum=stok_min,
                    is_active=is_active,
                )
            else:
                init_uid = (
                    int(self.current_user["id"])
                    if self.current_user is not None and "id" in self.current_user
                    else None
                )
                saved = product_repo.create_product(
                    nama=nama,
                    barcode=barcode,
                    category_id=category_id,
                    satuan=satuan,
                    is_curah=is_curah,
                    harga_beli=harga_beli,
                    harga_jual=harga_jual,
                    stok=float(self.stok_spin.value()),
                    stok_minimum=stok_min,
                    is_active=is_active,
                    initial_stock_user_id=init_uid,
                )
                # Jika simpan multi-satuan gagal karena validasi DB, klik Simpan ulang akan update (bukan duplikat).
                self.product = saved
                self.is_edit = True
                self.stok_spin.setEnabled(False)

            product_repo.set_product_tiers(int(saved["id"]), tiers)
            product_repo.set_product_units(int(saved["id"]), units)
        except sqlite3.IntegrityError:
            QMessageBox.warning(
                self,
                "Barcode Duplikat",
                "Barcode / SKU tersebut sudah digunakan oleh produk atau satuan lain.",
            )
            self.barcode_input.setFocus()
            return
        except ValueError as exc:
            QMessageBox.warning(self, "Validasi", str(exc))
            return
        except Exception as exc:  # pragma: no cover
            QMessageBox.critical(self, "Kesalahan Database", str(exc))
            return

        self.accept()


class _ImportWorkerThread(QThread):
    """Worker thread background untuk membaca file besar & menyimpan ke SQLite tanpa freeze UI."""

    progress = Signal(int, int, str)
    succeeded = Signal(object)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, task_fn: Callable, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._task_fn = task_fn
        self._cancel_event = threading.Event()

    def request_cancel(self) -> None:
        self._cancel_event.set()

    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    def run(self) -> None:
        def _report(current: int, total: int, message: str) -> None:
            self.progress.emit(int(current), int(total), str(message))

        try:
            result = self._task_fn(_report, self.is_cancelled)
        except excel_import_service.ImportCancelledError:
            self.cancelled.emit()
        except Exception as exc:  # pragma: no cover
            self.failed.emit(str(exc))
        else:
            if self.is_cancelled():
                self.cancelled.emit()
            else:
                self.succeeded.emit(result)


class ImportExcelDialog(QDialog):
    """Dialog Import Data Barang dari Excel (.xlsx), CSV (.csv), atau PDF (.pdf) secara non-blocking."""

    def __init__(self, current_user: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.current_user = current_user
        self._selected_file: Optional[Path] = None
        self._parsed_payload: Optional[dict] = None
        self._parsed_rows: list[dict] = []
        self._worker: Optional[_ImportWorkerThread] = None
        self.import_summary: Optional[dict] = None

        self.setWindowTitle("Import Data Barang dari Excel (.xlsx) / CSV / PDF")
        self.setMinimumSize(820, 540)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        hint = QLabel(
            "Pilih file Excel (.xlsx), CSV (.csv), atau PDF (.pdf) hasil ekspor tabel barang dari "
            "aplikasi kasir lain (SID Retail, iPOS, Kasir Pintar, dll.). Nama kolom umum seperti "
            "kode/barcode, nama_barang, hpp, harga_jual, stok, dan grosir otomatis dikenali. "
            "Khusus PDF: mendukung tabel teks ekspor aplikasi (bukan hasil foto/scan kertas)."
        )
        hint.setObjectName("MutedLabel")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        file_row = QHBoxLayout()
        self.file_input = QLineEdit()
        self.file_input.setReadOnly(True)
        self.file_input.setPlaceholderText("Belum ada file dipilih (.xlsx / .csv / .pdf)...")

        self.browse_btn = QPushButton("Pilih File Excel / CSV / PDF...")
        self.browse_btn.setObjectName("PrimaryButton")
        self.browse_btn.clicked.connect(self._browse_file)

        self.template_btn = QPushButton("Unduh Template .xlsx")
        self.template_btn.clicked.connect(self._save_template)

        file_row.addWidget(self.file_input, 1)
        file_row.addWidget(self.browse_btn)
        file_row.addWidget(self.template_btn)
        layout.addLayout(file_row)

        opt_row = QHBoxLayout()
        opt_row.addWidget(QLabel("Jika barcode / nama produk sudah ada:"))
        self.dup_combo = QComboBox()
        self.dup_combo.addItem("Perbarui data, harga, & stok (Update)", "update")
        self.dup_combo.addItem("Lewati barang yang sudah ada (Skip)", "skip")
        opt_row.addWidget(self.dup_combo)
        opt_row.addStretch(1)
        layout.addLayout(opt_row)

        self.status_label = QLabel("Pilih file Excel, CSV, atau PDF untuk melihat pratinjau isi data.")
        self.status_label.setObjectName("MutedLabel")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setMinimumHeight(18)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)

        self.preview_table = QTableWidget(0, 9)
        self.preview_table.setHorizontalHeaderLabels(
            [
                "Baris",
                "Barcode",
                "Nama Barang",
                "Kategori",
                "Satuan",
                "Curah",
                "HPP",
                "Harga Jual",
                "Stok / Grosir",
            ]
        )
        self.preview_table.setShowGrid(True)
        self.preview_table.setAlternatingRowColors(True)
        self.preview_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.preview_table.verticalHeader().setVisible(False)
        self.preview_table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.Stretch
        )
        preview_widths = {0: 55, 1: 115, 3: 105, 4: 65, 5: 65, 6: 90, 7: 95, 8: 120}
        for col, width in preview_widths.items():
            self.preview_table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.Interactive
            )
            self.preview_table.setColumnWidth(col, width)
        layout.addWidget(self.preview_table, 1)

        btn_row = QHBoxLayout()
        self.export_xlsx_btn = QPushButton("Simpan Pratinjau ke .xlsx")
        self.export_xlsx_btn.setEnabled(False)
        self.export_xlsx_btn.clicked.connect(self._export_preview_to_excel)
        btn_row.addWidget(self.export_xlsx_btn)
        btn_row.addStretch(1)

        self.cancel_btn = QPushButton("Batal")
        self.cancel_btn.clicked.connect(self._handle_cancel_or_close)

        self.import_btn = QPushButton("Mulai Import ke Database")
        self.import_btn.setObjectName("SuccessButton")
        self.import_btn.setEnabled(False)
        self.import_btn.clicked.connect(self._execute_import)

        btn_row.addWidget(self.cancel_btn)
        btn_row.addWidget(self.import_btn)
        layout.addLayout(btn_row)

    def _set_busy(self, busy: bool, message: str = "") -> None:
        self.browse_btn.setEnabled(not busy)
        self.template_btn.setEnabled(not busy)
        self.dup_combo.setEnabled(not busy)
        if busy:
            self.import_btn.setEnabled(False)
            self.export_xlsx_btn.setEnabled(False)
            self.cancel_btn.setText("Batalkan Proses")
            self.progress_bar.setRange(0, 0)
            self.progress_bar.setVisible(True)
            if message:
                self.status_label.setText(message)
        else:
            self.cancel_btn.setText("Batal")
            self.progress_bar.setVisible(False)
            has_rows = len(self._parsed_rows) > 0
            self.import_btn.setEnabled(has_rows)
            self.export_xlsx_btn.setEnabled(has_rows)

    def _on_worker_progress(self, current: int, total: int, message: str) -> None:
        if total > 0:
            self.progress_bar.setRange(0, total)
            self.progress_bar.setValue(min(current, total))
        else:
            self.progress_bar.setRange(0, 0)
        if message:
            self.status_label.setText(message)

    def _stop_running_worker(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._worker.request_cancel()
            self._worker.wait(5000)
        self._worker = None

    def _handle_cancel_or_close(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._worker.request_cancel()
            self.status_label.setText("Membatalkan proses, mohon tunggu...")
            self.cancel_btn.setEnabled(False)
            return
        self.reject()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        self._stop_running_worker()
        super().closeEvent(event)

    def _browse_file(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Pilih File Excel / CSV / PDF Produk",
            str(Path.home()),
            "Excel, CSV & PDF (*.xlsx *.csv *.pdf);;PDF (*.pdf);;Excel (*.xlsx);;CSV (*.csv);;All Files (*)",
        )
        if not file_path:
            return
        self.load_file_preview(file_path)

    def load_file_preview(self, file_path: str | Path, synchronous: bool = False) -> None:
        path = Path(file_path)
        self._selected_file = path
        self._parsed_payload = None
        self._parsed_rows = []
        self.file_input.setText(str(path))
        self.preview_table.setRowCount(0)

        if synchronous:
            try:
                parsed = excel_import_service.parse_excel_or_csv(path)
            except Exception as exc:
                self._on_parse_failed(str(exc))
                return
            self._on_parse_succeeded(parsed)
            return

        self._stop_running_worker()
        self._set_busy(True, f"Membaca file '{path.name}', mohon tunggu...")
        worker = _ImportWorkerThread(
            lambda report, cancel_chk: excel_import_service.parse_excel_or_csv(
                path,
                progress_callback=report,
                cancel_check=cancel_chk,
            ),
            parent=self,
        )
        worker.progress.connect(self._on_worker_progress)
        worker.succeeded.connect(self._on_parse_succeeded)
        worker.failed.connect(self._on_parse_failed)
        worker.cancelled.connect(self._on_worker_cancelled)
        self._worker = worker
        worker.start()

    def _on_parse_succeeded(self, parsed: object) -> None:
        self._worker = None
        self.cancel_btn.setEnabled(True)
        payload = parsed if isinstance(parsed, dict) else {"rows": [], "errors": [], "detected_columns": []}
        self._parsed_payload = payload
        rows = payload["rows"]
        self._parsed_rows = rows
        errors = payload["errors"]
        cols = ", ".join(payload["detected_columns"])
        self.status_label.setText(
            f"Terdeteksi {len(rows):,} baris valid, {len(errors):,} baris bermasalah. "
            f"Kolom terbaca: {cols}."
            + (" (Pratinjau menampilkan 50 baris pertama)" if len(rows) > 50 else "")
        )

        preview_rows = rows[:50]
        self.preview_table.setUpdatesEnabled(False)
        try:
            self.preview_table.setRowCount(len(preview_rows))
            for idx, item in enumerate(preview_rows):
                tier_text = (
                    " | ".join(
                        f"≥{format_qty(mq, item['is_curah'])}:{format_rupiah(hp)}"
                        for mq, hp in item["tiers"]
                    )
                    if item["tiers"]
                    else "-"
                )
                stok_grosir = (
                    f"{format_qty(item['stok'], item['is_curah'])}"
                    + (f" ({tier_text})" if item["tiers"] else "")
                )
                values = [
                    str(item["row_number"]),
                    item["barcode"] or "-",
                    item["nama"],
                    item["kategori"] or "-",
                    item["satuan"],
                    "Curah" if item["is_curah"] else "Satuan",
                    format_rupiah(item["harga_beli"]),
                    format_rupiah(item["harga_jual"]),
                    stok_grosir,
                ]
                for col_idx, val in enumerate(values):
                    cell = QTableWidgetItem(val)
                    if col_idx in (6, 7):
                        cell.setTextAlignment(
                            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                        )
                    elif col_idx in (0, 4, 5):
                        cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    self.preview_table.setItem(idx, col_idx, cell)
                self.preview_table.setRowHeight(idx, 28)
        finally:
            self.preview_table.setUpdatesEnabled(True)

        self._set_busy(False)

    def _on_parse_failed(self, error_msg: str) -> None:
        self._worker = None
        self.cancel_btn.setEnabled(True)
        self._parsed_payload = None
        self._parsed_rows = []
        self.preview_table.setRowCount(0)
        self._set_busy(False)
        self.status_label.setText(f"Gagal membaca file: {error_msg}")
        QMessageBox.warning(self, "Gagal Membaca File", error_msg)

    def _on_worker_cancelled(self) -> None:
        self._worker = None
        self.cancel_btn.setEnabled(True)
        self._set_busy(False)
        self.status_label.setText("Proses dibatalkan oleh pengguna.")

    def _export_preview_to_excel(self) -> None:
        if not self._parsed_rows:
            return
        stem = self._selected_file.stem if self._selected_file else "hasil_import"
        default_path = str(Path.home() / f"{stem}_konversi.xlsx")
        dest, _ = QFileDialog.getSaveFileName(
            self,
            "Simpan Hasil Pembacaan ke Excel (.xlsx)",
            default_path,
            "Excel Workbook (*.xlsx)",
        )
        if not dest:
            return
        try:
            saved = excel_import_service.export_parsed_rows_to_excel(
                self._parsed_rows, dest
            )
        except Exception as exc:
            QMessageBox.critical(self, "Gagal Menyimpan Excel", str(exc))
            return
        QMessageBox.information(
            self,
            "Berhasil Disimpan ke Excel",
            (
                f"{len(self._parsed_rows):,} baris produk berhasil disimpan ke:\n{saved}\n\n"
                "Anda dapat membuka file tersebut di Excel untuk merapikan data sebelum diimpor."
            ),
        )

    def _save_template(self) -> None:
        default_path = str(Path.home() / "template_import_produk.xlsx")
        dest, _ = QFileDialog.getSaveFileName(
            self,
            "Simpan Template Import Excel",
            default_path,
            "Excel Workbook (*.xlsx)",
        )
        if not dest:
            return
        try:
            saved = excel_import_service.create_import_template(dest)
        except Exception as exc:
            QMessageBox.critical(self, "Gagal Membuat Template", str(exc))
            return
        QMessageBox.information(
            self,
            "Template Tersimpan",
            f"Template Excel berhasil disimpan ke:\n{saved}",
        )

    def _execute_import(self) -> None:
        if self._selected_file is None or self._parsed_payload is None:
            return
        on_dup = str(self.dup_combo.currentData())
        payload = self._parsed_payload
        source_name = self._selected_file.name
        user_id = int(self.current_user["id"])

        self._stop_running_worker()
        self._set_busy(
            True,
            f"Menyimpan {len(self._parsed_rows):,} barang ke database, mohon tunggu...",
        )
        worker = _ImportWorkerThread(
            lambda report, cancel_chk: excel_import_service.import_parsed_rows(
                parsed=payload,
                user_id=user_id,
                on_duplicate=on_dup,
                source_name=source_name,
                progress_callback=report,
                cancel_check=cancel_chk,
            ),
            parent=self,
        )
        worker.progress.connect(self._on_worker_progress)
        worker.succeeded.connect(self._on_import_succeeded)
        worker.failed.connect(self._on_import_failed)
        worker.cancelled.connect(self._on_worker_cancelled)
        self._worker = worker
        worker.start()

    def _on_import_succeeded(self, summary_obj: object) -> None:
        self._worker = None
        self.cancel_btn.setEnabled(True)
        self._set_busy(False)
        summary = summary_obj if isinstance(summary_obj, dict) else {}
        self.import_summary = summary

        err_preview = ""
        if summary.get("errors"):
            err_lines = [
                f"- Baris {e['row']}: {e['message']}" for e in summary["errors"][:5]
            ]
            err_preview = "\n\nCatatan baris gagal:\n" + "\n".join(err_lines)

        QMessageBox.information(
            self,
            "Import Selesai",
            (
                f"Total baris diproses: {summary.get('total_rows', 0):,}\n"
                f"Produk baru ditambahkan: {summary.get('inserted', 0):,}\n"
                f"Produk lama diperbarui: {summary.get('updated', 0):,}\n"
                f"Duplikat dilewati: {summary.get('skipped', 0):,}\n"
                f"Baris gagal: {len(summary.get('errors', [])):,}"
                f"{err_preview}"
            ),
        )
        self.accept()

    def _on_import_failed(self, error_msg: str) -> None:
        self._worker = None
        self.cancel_btn.setEnabled(True)
        self._set_busy(False)
        self.status_label.setText(f"Import gagal: {error_msg}")
        QMessageBox.critical(self, "Import Gagal", error_msg)


class ProductsView(QWidget):
    """Halaman Master Produk dengan paginasi SQL, debounce pencarian, & anti-lag untuk puluhan ribu barang."""

    products_changed = Signal()

    COL_BARCODE = 0
    COL_NAMA = 1
    COL_KATEGORI = 2
    COL_SATUAN = 3
    COL_CURAH = 4
    COL_HPP = 5
    COL_HARGA_JUAL = 6
    COL_GROSIR = 7
    COL_STOK = 8
    COL_STOK_MIN = 9
    COL_STATUS = 10

    def __init__(self, current_user: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.current_user = current_user
        self.is_admin = current_user.get("role") == "admin"
        self._products_by_row: list[dict] = []
        self._current_page: int = 1
        self._total_pages: int = 1
        self._total_count: int = 0
        self._page_size: int = 100

        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(250)
        self._search_timer.timeout.connect(self._on_filter_changed)

        self._build_ui()
        self.refresh_data()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        # === Header ===
        header_row = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel("Master Produk & Harga Grosir")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            "Kelola data barang, harga beli (HPP), harga jual, harga grosir bertingkat, barang curah, & import Excel/CSV/PDF."
            if self.is_admin
            else "Daftar produk, barcode, stok tersedia, dan harga jual/grosir (mode lihat kasir)."
        )
        subtitle.setObjectName("MutedLabel")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        header_row.addLayout(title_box, 1)

        self.add_btn = QPushButton("+ Tambah Produk")
        self.add_btn.setObjectName("PrimaryButton")
        self.add_btn.clicked.connect(self._open_add_dialog)

        self.edit_btn = QPushButton("Edit Produk / Grosir")
        self.edit_btn.clicked.connect(self._open_edit_dialog)

        self.delete_btn = QPushButton("Hapus / Nonaktifkan")
        self.delete_btn.setObjectName("DangerButton")
        self.delete_btn.clicked.connect(self._handle_delete_product)

        self.import_excel_btn = QPushButton("Import Excel / CSV / PDF")
        self.import_excel_btn.setObjectName("SuccessButton")
        self.import_excel_btn.clicked.connect(self._open_import_dialog)

        self.print_labels_btn = QPushButton("Cetak Label && Barcode")
        self.print_labels_btn.setObjectName("WarningButton")
        self.print_labels_btn.setToolTip(
            "Buat & cetak label harga rak (Price Tag) + barcode EAN-13/Code128 ke PDF A4 atau printer."
        )
        self.print_labels_btn.clicked.connect(self._open_label_print_dialog)

        self.promo_btn = QPushButton("Promo && Diskon")
        self.promo_btn.clicked.connect(self._open_promo_dialog)

        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.clicked.connect(self.refresh_data)

        if self.is_admin:
            header_row.addWidget(self.add_btn)
            header_row.addWidget(self.edit_btn)
            header_row.addWidget(self.delete_btn)
            header_row.addWidget(self.import_excel_btn)
            header_row.addWidget(self.promo_btn)
        header_row.addWidget(self.print_labels_btn)
        header_row.addWidget(self.refresh_btn)
        layout.addLayout(header_row)

        # === Banner Alert Stok Menipis ===
        self.low_stock_banner = QLabel("")
        self.low_stock_banner.setObjectName("LowStockBanner")
        self.low_stock_banner.setWordWrap(True)
        self.low_stock_banner.setVisible(False)
        layout.addWidget(self.low_stock_banner)

        # === Bar Pencarian & Filter ===
        filter_row = QHBoxLayout()
        filter_row.setSpacing(10)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Cari nama produk atau scan barcode...")
        self.search_input.textChanged.connect(self._schedule_search)
        self.search_input.returnPressed.connect(self._on_filter_changed)

        self.category_filter = QComboBox()
        self.category_filter.setMinimumWidth(180)
        self.category_filter.currentIndexChanged.connect(self._on_filter_changed)

        self.low_stock_only_cb = QCheckBox("Hanya Stok Menipis")
        self.low_stock_only_cb.toggled.connect(self._on_filter_changed)

        self.show_inactive_cb = QCheckBox("Tampilkan Nonaktif")
        self.show_inactive_cb.toggled.connect(self._on_filter_changed)
        self.show_inactive_cb.setVisible(self.is_admin)

        filter_row.addWidget(self.search_input, 2)
        filter_row.addWidget(QLabel("Kategori:"))
        filter_row.addWidget(self.category_filter)
        filter_row.addWidget(self.low_stock_only_cb)
        filter_row.addWidget(self.show_inactive_cb)
        layout.addLayout(filter_row)

        # === Tabel Produk (Kolom Interactive agar render instan walau 50.000+ barang) ===
        self.table = QTableWidget(0, 11)
        self.table.setHorizontalHeaderLabels(
            [
                "Barcode",
                "Nama Produk",
                "Kategori",
                "Satuan",
                "Tipe",
                "HPP (Beli)",
                "Harga Jual",
                "Harga Grosir (Tiers)",
                "Stok",
                "Min",
                "Status",
            ]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.horizontalHeader().setSectionResizeMode(
            self.COL_NAMA, QHeaderView.ResizeMode.Stretch
        )
        col_widths = {
            self.COL_BARCODE: 120,
            self.COL_KATEGORI: 120,
            self.COL_SATUAN: 62,
            self.COL_CURAH: 66,
            self.COL_HPP: 98,
            self.COL_HARGA_JUAL: 102,
            self.COL_GROSIR: 145,
            self.COL_STOK: 70,
            self.COL_STOK_MIN: 58,
            self.COL_STATUS: 78,
        }
        for col, width in col_widths.items():
            self.table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.Interactive
            )
            self.table.setColumnWidth(col, width)

        if not self.is_admin:
            self.table.setColumnHidden(self.COL_HPP, True)
        else:
            self.table.doubleClicked.connect(self._open_edit_dialog)

        layout.addWidget(self.table, 1)

        # === Bar Ringkasan & Paginasi Bawah ===
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(8)

        self.summary_label = QLabel("")
        self.summary_label.setObjectName("MutedLabel")
        bottom_row.addWidget(self.summary_label, 1)

        bottom_row.addWidget(QLabel("Per halaman:"))
        self.page_size_combo = QComboBox()
        for sz in (50, 100, 250, 500):
            self.page_size_combo.addItem(str(sz), sz)
        self.page_size_combo.setCurrentIndex(1)  # Default 100 baris/halaman
        self.page_size_combo.currentIndexChanged.connect(self._on_page_size_changed)
        bottom_row.addWidget(self.page_size_combo)

        self.prev_page_btn = QPushButton("« Sebelumnya")
        self.prev_page_btn.clicked.connect(self._go_prev_page)
        self.page_info_label = QLabel("Halaman 1 / 1")
        self.page_info_label.setStyleSheet("font-weight: 700; padding: 0 6px;")
        self.next_page_btn = QPushButton("Berikutnya »")
        self.next_page_btn.clicked.connect(self._go_next_page)

        bottom_row.addWidget(self.prev_page_btn)
        bottom_row.addWidget(self.page_info_label)
        bottom_row.addWidget(self.next_page_btn)
        layout.addLayout(bottom_row)

    def _schedule_search(self) -> None:
        self._search_timer.start()

    def _on_filter_changed(self) -> None:
        self._search_timer.stop()
        self._current_page = 1
        self._load_table()

    def _on_page_size_changed(self) -> None:
        data = self.page_size_combo.currentData()
        self._page_size = int(data) if data is not None else 100
        self._current_page = 1
        self._load_table()

    def _go_prev_page(self) -> None:
        if self._current_page > 1:
            self._current_page -= 1
            self._load_table()

    def _go_next_page(self) -> None:
        if self._current_page < self._total_pages:
            self._current_page += 1
            self._load_table()

    def refresh_data(self) -> None:
        """Memuat ulang daftar kategori, alert stok menipis, dan halaman produk aktif."""
        selected_cat = self.category_filter.currentData()
        self.category_filter.blockSignals(True)
        self.category_filter.clear()
        self.category_filter.addItem("Semua Kategori", None)
        for cat in product_repo.list_categories():
            self.category_filter.addItem(cat["nama_kategori"], cat["id"])
        if selected_cat is not None:
            idx = self.category_filter.findData(selected_cat)
            if idx >= 0:
                self.category_filter.setCurrentIndex(idx)
        self.category_filter.blockSignals(False)

        self._refresh_low_stock_banner()
        self._load_table()

    def _refresh_low_stock_banner(self) -> None:
        info = product_repo.get_low_stock_summary(sample_limit=4)
        low_count = int(info["low_count"])
        if low_count == 0:
            self.low_stock_banner.setVisible(False)
            return

        out_count = int(info["out_count"])
        sample_names = ", ".join(info["sample_names"])
        extra = f", +{low_count - len(info['sample_names']):,} lainnya" if low_count > len(info["sample_names"]) else ""

        if out_count > 0:
            self.low_stock_banner.setObjectName("CriticalStockBanner")
            msg = (
                f"PERHATIAN STOK: {low_count:,} produk stok menipis "
                f"({out_count:,} habis): {sample_names}{extra}."
            )
        else:
            self.low_stock_banner.setObjectName("LowStockBanner")
            msg = (
                f"Peringatan Stok Menipis ({low_count:,} produk): "
                f"{sample_names}{extra}."
            )

        self.low_stock_banner.setText(msg)
        self.low_stock_banner.style().unpolish(self.low_stock_banner)
        self.low_stock_banner.style().polish(self.low_stock_banner)
        self.low_stock_banner.setVisible(True)

    @staticmethod
    def _format_tiers_from_list(tiers: list[dict], is_curah: int) -> str:
        if not tiers:
            return "-"
        return " | ".join(
            f"≥{format_qty(t['min_qty'], is_curah)}: {format_rupiah(t['harga_satuan'])}"
            for t in tiers
        )

    def _load_table(self) -> None:
        keyword = self.search_input.text().strip()
        selected_cat = self.category_filter.currentData()
        active_only = not (self.is_admin and self.show_inactive_cb.isChecked())
        low_only = self.low_stock_only_cb.isChecked()

        page_data = product_repo.query_products_page(
            keyword=keyword,
            category_id=selected_cat,
            active_only=active_only,
            low_stock_only=low_only,
            page=self._current_page,
            page_size=self._page_size,
            include_tiers=True,
            include_units=True,
        )

        items: list[dict] = page_data["items"]
        self._current_page = int(page_data["page"])
        self._total_pages = int(page_data["total_pages"])
        self._total_count = int(page_data["total_count"])
        self._products_by_row = items

        bold_font = QFont()
        bold_font.setBold(True)
        bg_inactive, fg_inactive = QColor(COLOR_INACTIVE_BG), QColor(COLOR_INACTIVE_FG)
        bg_out, fg_out = QColor(COLOR_STOCK_OUT_BG), QColor(COLOR_STOCK_OUT_FG)
        bg_low, fg_low = QColor(COLOR_STOCK_LOW_BG), QColor(COLOR_STOCK_LOW_FG)

        self.table.setUpdatesEnabled(False)
        try:
            self.table.setRowCount(len(items))
            for row_idx, prod in enumerate(items):
                is_curah = int(prod["is_curah"])
                is_active = int(prod["is_active"]) == 1
                stok = float(prod["stok"])
                stok_min = float(prod["stok_minimum"])
                tiers_text = self._format_tiers_from_list(prod.get("tiers") or [], is_curah)
                extra_units = prod.get("units") or []
                satuan_text = (
                    f"{prod['satuan']} (+{len(extra_units)})"
                    if extra_units
                    else str(prod["satuan"])
                )
                units_tooltip = ""
                if extra_units:
                    tip_lines = [f"Satuan dasar: {prod['satuan']}"]
                    for u in extra_units:
                        bc_part = f" [{u['barcode']}]" if u.get("barcode") else ""
                        tip_lines.append(
                            f"• {u['nama_satuan']} (×{format_qty(u['konversi'], is_curah)} {prod['satuan']}): "
                            f"{format_rupiah(u['harga_jual'])}{bc_part}"
                        )
                    units_tooltip = "\n".join(tip_lines)

                if not is_active:
                    status_text = "Nonaktif"
                elif stok <= 0:
                    status_text = "HABIS"
                elif stok <= stok_min:
                    status_text = "MENIPIS"
                else:
                    status_text = "Aman"

                values = (
                    prod.get("barcode") or "-",
                    prod["nama"],
                    prod.get("nama_kategori") or "-",
                    satuan_text,
                    "Curah" if is_curah else "Satuan",
                    format_rupiah(prod["harga_beli"]),
                    format_rupiah(prod["harga_jual"]),
                    tiers_text,
                    format_qty(stok, is_curah),
                    format_qty(stok_min, is_curah),
                    status_text,
                )

                row_bg: Optional[QColor] = None
                row_fg: Optional[QColor] = None
                if not is_active:
                    row_bg, row_fg = bg_inactive, fg_inactive
                elif stok <= 0:
                    row_bg, row_fg = bg_out, fg_out
                elif stok <= stok_min:
                    row_bg, row_fg = bg_low, fg_low

                for col_idx, text in enumerate(values):
                    item = QTableWidgetItem(text)
                    if col_idx == self.COL_SATUAN and units_tooltip:
                        item.setToolTip(units_tooltip)
                        item.setFont(bold_font)
                    if col_idx in (
                        self.COL_HPP,
                        self.COL_HARGA_JUAL,
                        self.COL_STOK,
                        self.COL_STOK_MIN,
                    ):
                        item.setTextAlignment(
                            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                        )
                    elif col_idx in (self.COL_SATUAN, self.COL_CURAH, self.COL_STATUS):
                        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

                    if col_idx in (self.COL_STOK, self.COL_STATUS) and stok <= stok_min and is_active:
                        item.setFont(bold_font)

                    if row_bg is not None:
                        item.setBackground(row_bg)
                    if row_fg is not None:
                        item.setForeground(row_fg)

                    self.table.setItem(row_idx, col_idx, item)
        finally:
            self.table.setUpdatesEnabled(True)

        self.page_info_label.setText(f"Halaman {self._current_page:,} / {self._total_pages:,}")
        self.prev_page_btn.setEnabled(self._current_page > 1)
        self.next_page_btn.setEnabled(self._current_page < self._total_pages)

        if self._total_count > 0:
            start_no = (self._current_page - 1) * self._page_size + 1
            end_no = start_no + len(items) - 1
            self.summary_label.setText(
                f"Menampilkan {start_no:,}–{end_no:,} dari {self._total_count:,} produk."
            )
        elif keyword or selected_cat is not None or low_only:
            self.summary_label.setText("Tidak ada produk yang cocok dengan filter pencarian.")
        else:
            self.summary_label.setText(
                "Belum ada produk. Klik '+ Tambah Produk' atau 'Import Excel / CSV / PDF' untuk mulai mengisi barang."
            )

    def _get_selected_product(self) -> Optional[dict]:
        row = self.table.currentRow()
        if 0 <= row < len(self._products_by_row):
            return self._products_by_row[row]
        return None

    def _open_add_dialog(self) -> None:
        if not self.is_admin:
            return
        dialog = ProductDialog(
            product=None,
            current_user=self.current_user,
            parent=self,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh_data()
            self.products_changed.emit()

    def _open_edit_dialog(self) -> None:
        if not self.is_admin:
            return
        selected = self._get_selected_product()
        if selected is None:
            QMessageBox.information(
                self,
                "Pilih Produk",
                "Pilih salah satu produk pada tabel terlebih dahulu untuk diedit.",
            )
            return
        fresh = product_repo.get_product(int(selected["id"]))
        if fresh is None:
            self.refresh_data()
            return
        dialog = ProductDialog(
            product=fresh,
            current_user=self.current_user,
            parent=self,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh_data()
            self.products_changed.emit()

    def _handle_delete_product(self) -> None:
        if not self.is_admin:
            return
        selected = self._get_selected_product()
        if selected is None:
            QMessageBox.information(
                self,
                "Pilih Produk",
                "Pilih salah satu produk pada tabel terlebih dahulu untuk dihapus/dinonaktifkan.",
            )
            return

        reply = QMessageBox.question(
            self,
            "Hapus / Nonaktifkan Produk?",
            (
                f"Hapus produk '{selected['nama']}'?\n\n"
                "• Jika belum pernah terjual: produk akan dihapus permanen.\n"
                "• Jika sudah ada riwayat transaksi: produk akan dinonaktifkan agar laporan tetap aman."
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        try:
            res = product_repo.delete_or_deactivate_product(int(selected["id"]))
        except ValueError as exc:
            QMessageBox.warning(self, "Gagal Menghapus", str(exc))
            return

        self.refresh_data()
        self.products_changed.emit()
        QMessageBox.information(self, "Produk Diperbarui", res["message"])

    def _open_import_dialog(self) -> None:
        if not self.is_admin:
            return
        dialog = ImportExcelDialog(current_user=self.current_user, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._current_page = 1
            self.refresh_data()
            self.products_changed.emit()

    def _open_label_print_dialog(self) -> None:
        selected = self._get_selected_product()
        initial = [selected] if selected is not None else []
        dialog = LabelPrintDialog(
            initial_products=initial,
            is_admin=self.is_admin,
            parent=self,
        )
        dialog.exec()
        if dialog.barcodes_generated:
            self.refresh_data()
            self.products_changed.emit()

    def _open_promo_dialog(self) -> None:
        if not self.is_admin:
            return
        from src.ui.promo_dialog import PromoManagerDialog

        dlg = PromoManagerDialog(parent=self)
        dlg.exec()
        self.products_changed.emit()

