"""Dialog Manajemen Promo Periode, Diskon Persentase/Nominal, & Bundling Beli X Gratis Y (v1.5.7)."""

from typing import Optional

from PySide6.QtCore import QDate, Qt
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
    QVBoxLayout,
    QWidget,
)

from src.models import product_repo, promo_repo
from src.ui.pos_dialogs import SearchProductDialog
from src.ui.styles import format_rupiah
from src.ui.widgets import FlexDoubleSpinBox


class PromoManagerDialog(QDialog):
    """Dialog kelola daftar promo aktif & periode diskon otomatis di kasir."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._promos: list[dict] = []
        self._picked_product: Optional[dict] = None
        self.setWindowTitle("Kelola Promo & Diskon Periode (Otomatis di Kasir)")
        self.setMinimumSize(820, 520)
        self._build_ui()
        self._load_promos()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        # === Form Tambah Promo ===
        grp = QGroupBox("Buat Promo Baru")
        form = QFormLayout(grp)
        form.setSpacing(8)

        self.nama_input = QLineEdit()
        self.nama_input.setPlaceholderText("Contoh: Promo Akhir Pekan / Beli 2 Gratis 1 Minuman")

        self.tipe_combo = QComboBox()
        self.tipe_combo.addItem("Diskon Persentase (%)", "percent")
        self.tipe_combo.addItem("Diskon Nominal (Rp)", "nominal")
        self.tipe_combo.addItem("Bundling (Beli X Gratis Y)", "bundle")
        self.tipe_combo.currentIndexChanged.connect(self._on_tipe_changed)

        target_row = QHBoxLayout()
        self.category_combo = QComboBox()
        self.category_combo.addItem("Semua Kategori / Seluruh Barang", None)
        for c in product_repo.list_categories():
            self.category_combo.addItem(f"Kategori: {c['nama_kategori']}", int(c["id"]))

        self.pick_prod_btn = QPushButton("Pilih Produk Spesifik...")
        self.pick_prod_btn.clicked.connect(self._handle_pick_product)
        self.clear_prod_btn = QPushButton("Reset")
        self.clear_prod_btn.setFixedWidth(64)
        self.clear_prod_btn.clicked.connect(self._clear_picked_product)
        self.picked_prod_label = QLabel("Berlaku: Sesuai Kategori")
        self.picked_prod_label.setObjectName("MutedLabel")

        target_row.addWidget(self.category_combo, 1)
        target_row.addWidget(self.pick_prod_btn)
        target_row.addWidget(self.clear_prod_btn)

        vals_row = QHBoxLayout()
        self.min_qty_spin = FlexDoubleSpinBox()
        self.min_qty_spin.setRange(1.0, 10000.0)
        self.min_qty_spin.setDecimals(0)
        self.min_qty_spin.setValue(1.0)

        self.disc_val_spin = FlexDoubleSpinBox()
        self.disc_val_spin.setRange(0.0, 100_000_000.0)
        self.disc_val_spin.setDecimals(0)
        self.disc_val_spin.setValue(10.0)
        self.disc_val_spin.setSuffix(" %")

        self.free_qty_spin = FlexDoubleSpinBox()
        self.free_qty_spin.setRange(0.0, 1000.0)
        self.free_qty_spin.setDecimals(0)
        self.free_qty_spin.setValue(1.0)
        self.free_qty_spin.setEnabled(False)

        vals_row.addWidget(QLabel("Min Qty:"))
        vals_row.addWidget(self.min_qty_spin)
        vals_row.addWidget(QLabel("Nilai Diskon:"))
        vals_row.addWidget(self.disc_val_spin)
        vals_row.addWidget(QLabel("Gratis Qty:"))
        vals_row.addWidget(self.free_qty_spin)

        date_row = QHBoxLayout()
        self.start_date = QDateEdit(QDate.currentDate())
        self.start_date.setCalendarPopup(True)
        self.start_date.setDisplayFormat("yyyy-MM-dd")
        self.end_date = QDateEdit(QDate.currentDate().addDays(14))
        self.end_date.setCalendarPopup(True)
        self.end_date.setDisplayFormat("yyyy-MM-dd")
        self.add_btn = QPushButton("+ Simpan Promo")
        self.add_btn.setObjectName("SuccessButton")
        self.add_btn.clicked.connect(self._handle_add_promo)

        date_row.addWidget(QLabel("Mulai:"))
        date_row.addWidget(self.start_date)
        date_row.addWidget(QLabel("Sampai:"))
        date_row.addWidget(self.end_date)
        date_row.addStretch(1)
        date_row.addWidget(self.add_btn)

        form.addRow("Nama Promo *:", self.nama_input)
        form.addRow("Tipe Promo:", self.tipe_combo)
        form.addRow("Target Promo:", target_row)
        form.addRow("", self.picked_prod_label)
        form.addRow("Aturan Diskon:", vals_row)
        form.addRow("Periode Aktif:", date_row)
        layout.addWidget(grp)

        # === Daftar Promo ===
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["Nama Promo", "Tipe & Nilai", "Target", "Periode", "Status", "Aksi"]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        for col, w in ((1, 150), (3, 150), (4, 75), (5, 130)):
            self.table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
            self.table.setColumnWidth(col, w)
        layout.addWidget(self.table, 1)

        close_row = QHBoxLayout()
        close_row.addStretch(1)
        btn_close = QPushButton("Tutup")
        btn_close.clicked.connect(self.accept)
        close_row.addWidget(btn_close)
        layout.addLayout(close_row)

    def _on_tipe_changed(self) -> None:
        t = self.tipe_combo.currentData()
        if t == "percent":
            self.disc_val_spin.setEnabled(True)
            self.disc_val_spin.setPrefix("")
            self.disc_val_spin.setSuffix(" %")
            self.disc_val_spin.setRange(1.0, 100.0)
            self.free_qty_spin.setEnabled(False)
        elif t == "nominal":
            self.disc_val_spin.setEnabled(True)
            self.disc_val_spin.setSuffix("")
            self.disc_val_spin.setPrefix("Rp ")
            self.disc_val_spin.setRange(100.0, 100_000_000.0)
            self.free_qty_spin.setEnabled(False)
        else:
            self.disc_val_spin.setEnabled(False)
            self.free_qty_spin.setEnabled(True)
            if self.min_qty_spin.value() < 2.0:
                self.min_qty_spin.setValue(2.0)

    def _handle_pick_product(self) -> None:
        dlg = SearchProductDialog(initial_keyword="", parent=self, allow_out_of_stock=True)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.selected_product is not None:
            self._picked_product = dlg.selected_product
            self.picked_prod_label.setText(f"Produk Spesifik: {self._picked_product['nama']}")
            self.category_combo.setEnabled(False)

    def _clear_picked_product(self) -> None:
        self._picked_product = None
        self.picked_prod_label.setText("Berlaku: Sesuai Kategori")
        self.category_combo.setEnabled(True)

    def _handle_add_promo(self) -> None:
        try:
            promo_repo.create_promo(
                nama=self.nama_input.text().strip(),
                tipe=str(self.tipe_combo.currentData()),
                start_date=self.start_date.date().toString("yyyy-MM-dd"),
                end_date=self.end_date.date().toString("yyyy-MM-dd"),
                product_id=int(self._picked_product["id"]) if self._picked_product else None,
                category_id=None if self._picked_product else self.category_combo.currentData(),
                min_qty=float(self.min_qty_spin.value()),
                discount_value=float(self.disc_val_spin.value()),
                free_qty=float(self.free_qty_spin.value()),
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Validasi Promo", str(exc))
            return
        self.nama_input.clear()
        self._clear_picked_product()
        self._load_promos()

    def _load_promos(self) -> None:
        self._promos = promo_repo.list_promos(active_only=False)
        self.table.setRowCount(len(self._promos))
        for r, pr in enumerate(self._promos):
            t = pr["tipe"]
            if t == "percent":
                rule = f"Diskon {pr['discount_value']:g}% (min {pr['min_qty']:g})"
            elif t == "nominal":
                rule = f"Potongan {format_rupiah(pr['discount_value'])} (min {pr['min_qty']:g})"
            else:
                rule = f"Beli {pr['min_qty']:g} Gratis {pr['free_qty']:g}"
            target = (
                f"Produk: {pr['produk_nama']}"
                if pr.get("produk_nama")
                else (f"Kategori: {pr['kategori_nama']}" if pr.get("kategori_nama") else "Semua Barang")
            )
            aktif = int(pr["is_active"]) == 1
            self.table.setItem(r, 0, QTableWidgetItem(pr["nama"]))
            self.table.setItem(r, 1, QTableWidgetItem(rule))
            self.table.setItem(r, 2, QTableWidgetItem(target))
            self.table.setItem(r, 3, QTableWidgetItem(f"{pr['start_date']} s/d {pr['end_date']}"))
            self.table.setItem(r, 4, QTableWidgetItem("AKTIF" if aktif else "Nonaktif"))

            box = QWidget()
            hb = QHBoxLayout(box)
            hb.setContentsMargins(2, 2, 2, 2)
            hb.setSpacing(4)
            btn_tog = QPushButton("Off" if aktif else "On")
            btn_tog.clicked.connect(
                lambda _c=False, pid=int(pr["id"]), a=not aktif: self._toggle_promo(pid, a)
            )
            btn_del = QPushButton("Hapus")
            btn_del.setObjectName("DangerButton")
            btn_del.clicked.connect(lambda _c=False, pid=int(pr["id"]): self._delete_promo(pid))
            hb.addWidget(btn_tog)
            hb.addWidget(btn_del)
            self.table.setCellWidget(r, 5, box)
            self.table.setRowHeight(r, 34)

    def _toggle_promo(self, promo_id: int, active: bool) -> None:
        promo_repo.toggle_promo(promo_id, active)
        self._load_promos()

    def _delete_promo(self, promo_id: int) -> None:
        promo_repo.delete_promo(promo_id)
        self._load_promos()
