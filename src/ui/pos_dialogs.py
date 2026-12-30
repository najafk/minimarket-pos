"""Dialog pendukung layar Kasir (POS): Pencarian Produk, Input Qty, dan Pembayaran."""

from contextlib import closing
from typing import Optional

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from src import database
from src.models import customer_repo, product_repo, transaction_repo
from src.services.pricing_service import calculate_item_price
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


class SearchProductDialog(QDialog):
    """Dialog pencarian produk real-time (F1) dengan debounce & SQL LIMIT untuk puluhan ribu barang."""

    def __init__(
        self,
        initial_keyword: str = "",
        parent: QWidget | None = None,
        allow_out_of_stock: bool = False,
    ) -> None:
        super().__init__(parent)
        self.selected_product: Optional[dict] = None
        self.allow_out_of_stock: bool = allow_out_of_stock
        self._results: list[dict] = []

        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(150)
        self._search_timer.timeout.connect(self._load_results)

        self.setWindowTitle("Cari Produk (F1)")
        self.setMinimumSize(780, 480)
        self._build_ui(initial_keyword)
        self._load_results()

    def _build_ui(self, initial_keyword: str) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        hint = QLabel(
            "Ketik nama barang atau barcode, gunakan panah Atas/Bawah untuk memilih, "
            "lalu tekan Enter."
        )
        hint.setObjectName("MutedLabel")
        layout.addWidget(hint)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Cari nama barang atau barcode...")
        self.search_input.setText(initial_keyword)
        self.search_input.textChanged.connect(self._schedule_search)
        self.search_input.installEventFilter(self)
        layout.addWidget(self.search_input)

        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(
            ["Barcode", "Nama Produk", "Kategori", "Harga Jual", "Stok", "Satuan", "Tipe"]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch
        )
        col_widths = {0: 120, 2: 120, 3: 100, 4: 70, 5: 62, 6: 68}
        for col, width in col_widths.items():
            self.table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.Interactive
            )
            self.table.setColumnWidth(col, width)
        self.table.doubleClicked.connect(self._confirm_selection)
        self.table.installEventFilter(self)
        layout.addWidget(self.table, 1)

        footer = QHBoxLayout()
        self.count_label = QLabel("")
        self.count_label.setObjectName("MutedLabel")
        footer.addWidget(self.count_label, 1)

        self.cancel_btn = QPushButton("Batal (Esc)")
        self.cancel_btn.clicked.connect(self.reject)

        self.select_btn = QPushButton("Pilih Barang (Enter)")
        self.select_btn.setObjectName("PrimaryButton")
        self.select_btn.setDefault(True)
        self.select_btn.clicked.connect(self._confirm_selection)

        footer.addWidget(self.cancel_btn)
        footer.addWidget(self.select_btn)
        layout.addLayout(footer)

        self.search_input.setFocus()
        self.search_input.selectAll()

    def _schedule_search(self) -> None:
        self._search_timer.start()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.KeyPress:
            key = event.key()  # type: ignore[attr-defined]
            if key == Qt.Key.Key_Down:
                self._move_selection(1)
                return True
            if key == Qt.Key.Key_Up:
                self._move_selection(-1)
                return True
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                if self._search_timer.isActive():
                    self._search_timer.stop()
                    self._load_results()
                self._confirm_selection()
                return True
            if key == Qt.Key.Key_Escape:
                self.reject()
                return True
        return super().eventFilter(watched, event)

    def _move_selection(self, delta: int) -> None:
        row_count = self.table.rowCount()
        if row_count == 0:
            return
        current = self.table.currentRow()
        if current < 0:
            target = 0
        else:
            target = max(0, min(row_count - 1, current + delta))
        self.table.selectRow(target)
        item = self.table.item(target, 0)
        if item is not None:
            self.table.scrollToItem(item)

    def _load_results(self) -> None:
        keyword = self.search_input.text().strip()
        if keyword:
            results = product_repo.search_products(keyword, active_only=True, limit=50)
        else:
            results = product_repo.list_products(active_only=True, limit=50)

        self._results = results
        bg_out, fg_out = QColor(COLOR_STOCK_OUT_BG), QColor(COLOR_STOCK_OUT_FG)
        bg_low, fg_low = QColor(COLOR_STOCK_LOW_BG), QColor(COLOR_STOCK_LOW_FG)

        self.table.setUpdatesEnabled(False)
        try:
            self.table.setRowCount(len(results))
            for row_idx, prod in enumerate(results):
                is_curah = int(prod["is_curah"])
                stok = float(prod["stok"])
                stok_min = float(prod["stok_minimum"])
                values = (
                    prod.get("barcode") or "-",
                    prod["nama"],
                    prod.get("nama_kategori") or "-",
                    format_rupiah(prod["harga_jual"]),
                    format_qty(stok, is_curah),
                    prod["satuan"],
                    "Curah" if is_curah else "Satuan",
                )

                row_bg: Optional[QColor] = None
                row_fg: Optional[QColor] = None
                if stok <= 0:
                    row_bg, row_fg = bg_out, fg_out
                elif stok <= stok_min:
                    row_bg, row_fg = bg_low, fg_low

                for col_idx, text in enumerate(values):
                    item = QTableWidgetItem(text)
                    if col_idx in (3, 4):
                        item.setTextAlignment(
                            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                        )
                    elif col_idx in (5, 6):
                        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    if row_bg is not None:
                        item.setBackground(row_bg)
                    if row_fg is not None:
                        item.setForeground(row_fg)
                    self.table.setItem(row_idx, col_idx, item)
        finally:
            self.table.setUpdatesEnabled(True)

        if results:
            self.table.selectRow(0)
            suffix = " (maks. 50 hasil — persempit kata kunci jika belum muncul)" if len(results) >= 50 else ""
            self.count_label.setText(f"Menampilkan {len(results)} produk aktif{suffix}.")
        elif keyword:
            self.count_label.setText(f"Produk dengan kata kunci '{keyword}' tidak ditemukan.")
        else:
            self.count_label.setText(
                "Belum ada produk aktif. Tambahkan barang terlebih dahulu di menu Master Barang atau Import Excel."
            )

    def _confirm_selection(self) -> None:
        if not self._results:
            return
        row = self.table.currentRow()
        if row < 0:
            row = 0
        if not (0 <= row < len(self._results)):
            return

        chosen = self._results[row]
        if not self.allow_out_of_stock and float(chosen["stok"]) <= 0:
            QMessageBox.warning(
                self,
                "Stok Habis",
                f"Produk '{chosen['nama']}' sedang habis (stok = 0).",
            )
            return

        self.selected_product = chosen
        self.accept()


class QuantityDialog(QDialog):
    """Dialog input cepat qty & pilih satuan (mendukung barang curah dan multi-satuan Pack/Dus)."""

    def __init__(
        self,
        product: dict,
        initial_qty: Optional[float] = None,
        max_qty: Optional[float] = None,
        title: str = "Input Qty Barang",
        selected_unit_id: Optional[int] = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.product = product
        self.is_curah = int(product["is_curah"]) == 1
        self.max_qty = float(product["stok"]) if max_qty is None else float(max_qty)
        self._units = product_repo.get_product_units(int(product["id"]))
        self._selected_unit_id = selected_unit_id
        self.unit_combo: Optional[QComboBox] = None

        self.setWindowTitle(title)
        self.setMinimumWidth(440)
        self._build_ui(initial_qty)
        self._apply_unit_constraints(initial_qty=initial_qty)

    def _build_ui(self, initial_qty: Optional[float]) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        title_lbl = QLabel(self.product["nama"])
        title_lbl.setObjectName("SectionTitle")
        title_lbl.setWordWrap(True)
        layout.addWidget(title_lbl)

        stok_str = format_qty(self.max_qty, self.product["is_curah"])
        info_text = (
            f"Barcode: {self.product.get('barcode') or '-'}  |  "
            f"Stok tersedia: {stok_str} {self.product['satuan']}  |  "
            f"Harga normal: {format_rupiah(self.product['harga_jual'])}"
        )
        info_lbl = QLabel(info_text)
        info_lbl.setObjectName("MutedLabel")
        info_lbl.setWordWrap(True)
        layout.addWidget(info_lbl)

        tiers = product_repo.get_product_tiers(int(self.product["id"]))
        if tiers:
            tier_desc = " | ".join(
                f"≥{format_qty(t['min_qty'], self.product['is_curah'])}: "
                f"{format_rupiah(t['harga_satuan'])}"
                for t in tiers
            )
            tier_lbl = QLabel(f"Harga Grosir ({self.product['satuan']}): {tier_desc}")
            tier_lbl.setStyleSheet(
                f"background-color: {COLOR_STOCK_OK_BG}; color: {COLOR_STOCK_OK_FG}; "
                "border-radius: 6px; padding: 6px 10px; font-weight: 600;"
            )
            tier_lbl.setWordWrap(True)
            layout.addWidget(tier_lbl)

        form = QFormLayout()
        form.setSpacing(10)

        if self._units:
            self.unit_combo = QComboBox()
            self.unit_combo.setMinimumHeight(34)
            base_sat = str(self.product["satuan"])
            self.unit_combo.addItem(
                f"{base_sat} (satuan dasar — {format_rupiah(self.product['harga_jual'])})",
                (None, 1.0, base_sat),
            )
            select_idx = 0
            for u in self._units:
                conv = float(u["konversi"])
                conv_str = format_qty(conv, self.product["is_curah"])
                label = (
                    f"{u['nama_satuan']} (×{conv_str} {base_sat} — "
                    f"{format_rupiah(u['harga_jual'])})"
                )
                self.unit_combo.addItem(label, (int(u["id"]), conv, str(u["nama_satuan"])))
                if (
                    self._selected_unit_id is not None
                    and int(u["id"]) == int(self._selected_unit_id)
                ):
                    select_idx = self.unit_combo.count() - 1
            self.unit_combo.setCurrentIndex(select_idx)
            self.unit_combo.currentIndexChanged.connect(
                lambda _idx: self._apply_unit_constraints(initial_qty=None)
            )
            form.addRow("Pilih Satuan:", self.unit_combo)

        self.qty_spin = FlexDoubleSpinBox()
        self.qty_spin.setMinimumHeight(40)
        spin_font = QFont()
        spin_font.setPointSize(14)
        spin_font.setBold(True)
        self.qty_spin.setFont(spin_font)

        self.qty_prompt_label = QLabel(
            f"Berat / Volume ({self.product['satuan']}):"
            if self.is_curah
            else f"Jumlah ({self.product['satuan']}):"
        )

        self.qty_spin.valueChanged.connect(self._update_preview)
        self.qty_spin.enter_pressed.connect(self._handle_enter_accept)
        form.addRow(self.qty_prompt_label, self.qty_spin)
        layout.addLayout(form)

        self.preview_label = QLabel("")
        self.preview_label.setStyleSheet(
            "background-color: #F8FAFC; border: 1px solid #CBD5E1; "
            "border-radius: 6px; padding: 8px 10px; font-weight: 600;"
        )
        self.preview_label.setWordWrap(True)
        layout.addWidget(self.preview_label)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.cancel_btn = QPushButton("Batal")
        self.cancel_btn.clicked.connect(self.reject)
        self.ok_btn = QPushButton("Terapkan (Enter)")
        self.ok_btn.setObjectName("PrimaryButton")
        self.ok_btn.setDefault(True)
        self.ok_btn.clicked.connect(self._handle_enter_accept)
        btn_row.addWidget(self.cancel_btn)
        btn_row.addWidget(self.ok_btn)
        layout.addLayout(btn_row)

        self.qty_spin.setFocus()
        self.qty_spin.selectAll()

    def _current_unit_info(self) -> tuple[Optional[int], float, str]:
        if self.unit_combo is not None:
            data = self.unit_combo.currentData()
            if isinstance(data, tuple) and len(data) == 3:
                return data[0], float(data[1]), str(data[2])
        return None, 1.0, str(self.product["satuan"])

    def _apply_unit_constraints(self, initial_qty: Optional[float]) -> None:
        unit_id, konversi, unit_name = self._current_unit_info()
        is_decimal_unit = self.is_curah and unit_id is None
        max_in_unit = self.max_qty / konversi if konversi > 0 else 0.0

        self.qty_spin.blockSignals(True)
        if is_decimal_unit:
            can_buy = max_in_unit >= 0.001
            upper = max(0.001, round(max_in_unit, 3))
            default_val = 1.0 if initial_qty is None else float(initial_qty)
            default_val = min(upper, max(0.001, default_val))
            self.qty_spin.setDecimals(3)
            self.qty_spin.setRange(0.001, upper)
            self.qty_spin.setSingleStep(0.25)
            self.qty_spin.setSuffix(f" {unit_name}")
            self.qty_spin.setValue(default_val)
            self.qty_prompt_label.setText(f"Berat / Volume ({unit_name}):")
        else:
            max_int = int(max_in_unit + 1e-9)
            can_buy = max_int >= 1
            upper = max(1.0, float(max_int))
            default_val = 1.0 if initial_qty is None else float(int(round(initial_qty)))
            default_val = min(upper, max(1.0, default_val))
            self.qty_spin.setDecimals(0)
            self.qty_spin.setRange(1.0, upper)
            self.qty_spin.setSingleStep(1.0)
            self.qty_spin.setSuffix(f" {unit_name}")
            self.qty_spin.setValue(default_val)
            self.qty_prompt_label.setText(f"Jumlah ({unit_name}):")
        self.qty_spin.blockSignals(False)

        self.qty_spin.setEnabled(can_buy)
        self.ok_btn.setEnabled(can_buy)
        if not can_buy:
            self.preview_label.setText(
                f"Stok tidak cukup untuk 1 {unit_name} "
                f"(butuh {format_qty(konversi, self.product['is_curah'])} {self.product['satuan']}, "
                f"tersedia {format_qty(self.max_qty, self.product['is_curah'])} {self.product['satuan']})."
            )
        else:
            self._update_preview()

    def _handle_enter_accept(self) -> None:
        if self.ok_btn.isEnabled():
            self.accept()

    def _update_preview(self) -> None:
        if not self.ok_btn.isEnabled():
            return
        unit_id, konversi, unit_name = self._current_unit_info()
        qty = float(self.qty_spin.value())
        try:
            with closing(database.get_connection()) as conn:
                priced = calculate_item_price(
                    conn, int(self.product["id"]), qty, unit_id=unit_id
                )
            if konversi != 1.0:
                base_str = format_qty(priced["base_qty"], self.product["is_curah"])
                self.preview_label.setText(
                    f"Harga/{unit_name}: {format_rupiah(priced['harga_satuan'])} "
                    f"(potong {base_str} {self.product['satuan']})  |  "
                    f"Subtotal: {format_rupiah(priced['subtotal'])}"
                )
            else:
                status = "GROSIR" if priced["is_grosir"] else "Normal"
                self.preview_label.setText(
                    f"Harga Satuan: {format_rupiah(priced['harga_satuan'])} ({status})  |  "
                    f"Subtotal: {format_rupiah(priced['subtotal'])}"
                )
        except ValueError as exc:
            self.preview_label.setText(str(exc))

    def get_unit_id(self) -> Optional[int]:
        """Mengembalikan ID satuan tambahan terpilih, atau None untuk satuan dasar."""
        unit_id, _conv, _name = self._current_unit_info()
        return unit_id

    def get_quantity(self) -> float:
        """Mengembalikan nilai qty final yang dipilih pengguna."""
        unit_id, _conv, _name = self._current_unit_info()
        val = float(self.qty_spin.value())
        return round(val, 3) if (self.is_curah and unit_id is None) else float(int(round(val)))


class PaymentDialog(QDialog):
    """Dialog proses pembayaran POS (Tunai, QRIS, Bon) dengan penyimpanan atomik."""

    def __init__(
        self,
        current_user: dict,
        cart_items: list[dict],
        subtotal: float,
        diskon: float = 0.0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.current_user = current_user
        self.cart_items = cart_items
        self.subtotal = round(float(subtotal), 2)
        self.diskon = round(float(diskon), 2)
        self.total_harga = round(max(0.0, self.subtotal - self.diskon), 2)
        self.completed_transaction: Optional[dict] = None
        self._all_customers: list[dict] = []

        self.setWindowTitle("Pembayaran Transaksi (F8)")
        self.setMinimumSize(560, 520)
        self._build_ui()
        self._load_customers()
        self._on_method_changed()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(14)

        # === Ringkasan Tagihan ===
        summary_card = QFrame()
        summary_card.setStyleSheet(
            "background-color: #0F172A; border-radius: 10px; padding: 14px;"
        )
        summary_layout = QVBoxLayout(summary_card)
        summary_layout.setContentsMargins(14, 12, 14, 12)
        summary_layout.setSpacing(4)

        sub_line = QLabel(
            f"Subtotal: {format_rupiah(self.subtotal)}   •   "
            f"Diskon: {format_rupiah(self.diskon)}"
        )
        sub_line.setStyleSheet("color: #CBD5E1; font-size: 12px;")

        total_title = QLabel("TOTAL TAGIHAN")
        total_title.setStyleSheet("color: #94A3B8; font-size: 11px; font-weight: 700;")

        total_val = QLabel(format_rupiah(self.total_harga))
        total_val.setStyleSheet("color: #FFFFFF; font-size: 30px; font-weight: 800;")

        summary_layout.addWidget(sub_line)
        summary_layout.addWidget(total_title)
        summary_layout.addWidget(total_val)
        layout.addWidget(summary_card)

        # === Pilihan Metode Bayar ===
        method_group = QGroupBox("Metode Pembayaran")
        method_row = QHBoxLayout(method_group)
        method_row.setSpacing(16)

        self.method_button_group = QButtonGroup(self)
        self.radio_tunai = QRadioButton("Tunai (Cash)")
        self.radio_qris = QRadioButton("QRIS")
        self.radio_bon = QRadioButton("Bon / Piutang")
        self.radio_tunai.setChecked(True)

        for idx, rb in enumerate((self.radio_tunai, self.radio_qris, self.radio_bon)):
            rb.setStyleSheet("font-size: 14px; font-weight: 700;")
            self.method_button_group.addButton(rb, idx)
            method_row.addWidget(rb)
        method_row.addStretch(1)
        self.method_button_group.idToggled.connect(self._on_method_changed)
        layout.addWidget(method_group)

        # === Stack Panel Metode ===
        self.method_stack = QStackedWidget()
        self.method_stack.addWidget(self._build_tunai_panel())
        self.method_stack.addWidget(self._build_qris_panel())
        self.method_stack.addWidget(self._build_bon_panel())
        layout.addWidget(self.method_stack, 1)

        # === Pesan Validasi Inline ===
        self.validation_label = QLabel("")
        self.validation_label.setObjectName("ErrorLabel")
        self.validation_label.setWordWrap(True)
        self.validation_label.setVisible(False)
        layout.addWidget(self.validation_label)

        # === Tombol Aksi ===
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.cancel_btn = QPushButton("Batal (Esc)")
        self.cancel_btn.clicked.connect(self.reject)

        self.confirm_btn = QPushButton("Konfirmasi && Simpan Transaksi")
        self.confirm_btn.setObjectName("SuccessButton")
        self.confirm_btn.setMinimumHeight(42)
        self.confirm_btn.setMinimumWidth(230)
        self.confirm_btn.setDefault(True)
        self.confirm_btn.clicked.connect(self._handle_confirm)

        btn_row.addWidget(self.cancel_btn)
        btn_row.addWidget(self.confirm_btn)
        layout.addLayout(btn_row)

    def _build_tunai_panel(self) -> QWidget:
        panel = QGroupBox("Pembayaran Tunai")
        vbox = QVBoxLayout(panel)
        vbox.setSpacing(12)

        form = QFormLayout()
        self.cash_spin = QDoubleSpinBox()
        self.cash_spin.setRange(0.0, 1_000_000_000.0)
        self.cash_spin.setDecimals(0)
        self.cash_spin.setSingleStep(1000.0)
        self.cash_spin.setPrefix("Rp ")
        self.cash_spin.setGroupSeparatorShown(True)
        self.cash_spin.setMinimumHeight(42)
        cash_font = QFont()
        cash_font.setPointSize(15)
        cash_font.setBold(True)
        self.cash_spin.setFont(cash_font)
        self.cash_spin.setValue(self.total_harga)
        self.cash_spin.valueChanged.connect(self._update_tunai_state)
        form.addRow("Uang Diterima:", self.cash_spin)
        vbox.addLayout(form)

        quick_row = QHBoxLayout()
        quick_row.setSpacing(8)
        for label, amount in (
            ("Uang Pas", self.total_harga),
            ("Rp 20.000", 20000.0),
            ("Rp 50.000", 50000.0),
            ("Rp 100.000", 100000.0),
        ):
            btn = QPushButton(label)
            btn.clicked.connect(lambda _c=False, val=amount: self.cash_spin.setValue(val))
            quick_row.addWidget(btn)
        vbox.addLayout(quick_row)

        self.kembalian_label = QLabel("")
        self.kembalian_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.kembalian_label.setMinimumHeight(48)
        vbox.addWidget(self.kembalian_label)
        vbox.addStretch(1)
        return panel

    def _build_qris_panel(self) -> QWidget:
        panel = QGroupBox("Pembayaran QRIS (Konfirmasi Manual)")
        vbox = QVBoxLayout(panel)
        vbox.setSpacing(12)

        desc = QLabel(
            f"Arahkan pelanggan untuk melakukan scan QRIS toko senilai "
            f"{format_rupiah(self.total_harga)}.\n"
            "Pastikan notifikasi pembayaran berhasil masuk di perangkat kasir / HP toko "
            "sebelum mengonfirmasi transaksi."
        )
        desc.setWordWrap(True)
        desc.setStyleSheet("font-size: 13px; color: #1E293B;")
        vbox.addWidget(desc)

        self.qris_confirm_cb = QCheckBox(
            "Pembayaran QRIS sudah diterima sesuai total tagihan"
        )
        self.qris_confirm_cb.setStyleSheet("font-size: 14px; font-weight: 700;")
        self.qris_confirm_cb.toggled.connect(self._update_qris_state)
        vbox.addWidget(self.qris_confirm_cb)
        vbox.addStretch(1)
        return panel

    def _build_bon_panel(self) -> QWidget:
        panel = QGroupBox("Pembayaran Bon / Piutang Pelanggan")
        vbox = QVBoxLayout(panel)
        vbox.setSpacing(10)

        form = QFormLayout()
        form.setSpacing(8)

        self.customer_search_input = QLineEdit()
        self.customer_search_input.setPlaceholderText("Filter nama / nomor HP pelanggan...")
        self.customer_search_input.textChanged.connect(self._filter_customers)

        self.customer_combo = QComboBox()
        self.customer_combo.currentIndexChanged.connect(self._update_bon_state)

        self.dp_spin = QDoubleSpinBox()
        self.dp_spin.setRange(0.0, self.total_harga)
        self.dp_spin.setDecimals(0)
        self.dp_spin.setSingleStep(5000.0)
        self.dp_spin.setPrefix("Rp ")
        self.dp_spin.setGroupSeparatorShown(True)
        self.dp_spin.setValue(0.0)
        self.dp_spin.valueChanged.connect(self._update_bon_state)

        form.addRow("Cari Pelanggan:", self.customer_search_input)
        form.addRow("Pilih Pelanggan *:", self.customer_combo)
        form.addRow("DP / Bayar Awal (Rp):", self.dp_spin)
        vbox.addLayout(form)

        self.bon_info_label = QLabel("")
        self.bon_info_label.setWordWrap(True)
        self.bon_info_label.setStyleSheet(
            "background-color: #F8FAFC; border: 1px solid #CBD5E1; "
            "border-radius: 6px; padding: 10px; font-size: 13px;"
        )
        vbox.addWidget(self.bon_info_label)
        vbox.addStretch(1)
        return panel

    def _load_customers(self) -> None:
        self._all_customers = customer_repo.list_customers()
        self._filter_customers()

    def _filter_customers(self) -> None:
        keyword = self.customer_search_input.text().strip().lower()
        current_id = self.customer_combo.currentData()

        self.customer_combo.blockSignals(True)
        self.customer_combo.clear()
        for cust in self._all_customers:
            if keyword:
                nama_ok = keyword in (cust.get("nama") or "").lower()
                hp_ok = keyword in (cust.get("no_hp") or "").lower()
                if not (nama_ok or hp_ok):
                    continue
            label = (
                f"{cust['nama']} — Utang: {format_rupiah(cust['total_utang'])} / "
                f"Limit: {format_rupiah(cust['limit_utang'])}"
            )
            self.customer_combo.addItem(label, int(cust["id"]))

        if current_id is not None:
            idx = self.customer_combo.findData(current_id)
            if idx >= 0:
                self.customer_combo.setCurrentIndex(idx)
        self.customer_combo.blockSignals(False)
        self._update_bon_state()

    def _selected_customer(self) -> Optional[dict]:
        cid = self.customer_combo.currentData()
        if cid is None:
            return None
        for cust in self._all_customers:
            if int(cust["id"]) == int(cid):
                return cust
        return None

    def _current_method(self) -> str:
        if self.radio_qris.isChecked():
            return "qris"
        if self.radio_bon.isChecked():
            return "bon"
        return "tunai"

    def _set_validation_error(self, message: str) -> None:
        if message:
            self.validation_label.setText(message)
            self.validation_label.setVisible(True)
        else:
            self.validation_label.clear()
            self.validation_label.setVisible(False)

    def _on_method_changed(self) -> None:
        method = self._current_method()
        if method == "tunai":
            self.method_stack.setCurrentIndex(0)
            self._update_tunai_state()
            self.cash_spin.setFocus()
            self.cash_spin.selectAll()
        elif method == "qris":
            self.method_stack.setCurrentIndex(1)
            self._update_qris_state()
        else:
            self.method_stack.setCurrentIndex(2)
            self._update_bon_state()

    def _update_tunai_state(self) -> None:
        if self._current_method() != "tunai":
            return
        bayar = round(float(self.cash_spin.value()), 2)
        diff = round(bayar - self.total_harga, 2)
        if diff >= 0:
            self.kembalian_label.setText(f"KEMBALIAN: {format_rupiah(diff)}")
            self.kembalian_label.setStyleSheet(
                f"background-color: {COLOR_STOCK_OK_BG}; color: {COLOR_STOCK_OK_FG}; "
                "border-radius: 8px; padding: 10px; font-size: 18px; font-weight: 800;"
            )
            self._set_validation_error("")
            self.confirm_btn.setEnabled(True)
        else:
            kurang = abs(diff)
            self.kembalian_label.setText(f"KURANG BAYAR: {format_rupiah(kurang)}")
            self.kembalian_label.setStyleSheet(
                f"background-color: {COLOR_STOCK_OUT_BG}; color: {COLOR_STOCK_OUT_FG}; "
                "border-radius: 8px; padding: 10px; font-size: 16px; font-weight: 700;"
            )
            self._set_validation_error(
                "Nominal uang tunai masih kurang dari total tagihan. "
                "Gunakan metode Bon jika pelanggan ingin berutang."
            )
            self.confirm_btn.setEnabled(False)

    def _update_qris_state(self) -> None:
        if self._current_method() != "qris":
            return
        confirmed = self.qris_confirm_cb.isChecked()
        self.confirm_btn.setEnabled(confirmed)
        self._set_validation_error(
            ""
            if confirmed
            else "Centang konfirmasi pembayaran QRIS terlebih dahulu sebelum menyimpan."
        )

    def _update_bon_state(self) -> None:
        if self._current_method() != "bon":
            return
        customer = self._selected_customer()
        if customer is None:
            self.bon_info_label.setText("Tidak ada pelanggan yang dipilih.")
            self._set_validation_error("Pilih pelanggan terlebih dahulu untuk transaksi Bon.")
            self.confirm_btn.setEnabled(False)
            return

        dp = round(float(self.dp_spin.value()), 2)
        sisa_nota = round(max(0.0, self.total_harga - dp), 2)
        total_utang_lama = round(float(customer["total_utang"]), 2)
        limit_utang = round(float(customer["limit_utang"]), 2)
        estimasi_total_utang = round(total_utang_lama + sisa_nota, 2)
        sisa_plafon = round(limit_utang - total_utang_lama, 2)

        self.bon_info_label.setText(
            f"Pelanggan: {customer['nama']}\n"
            f"Utang Saat Ini: {format_rupiah(total_utang_lama)}  |  "
            f"Limit Utang: {format_rupiah(limit_utang)}  |  "
            f"Sisa Plafon: {format_rupiah(max(0.0, sisa_plafon))}\n"
            f"Sisa Utang Nota Baru: {format_rupiah(sisa_nota)}  |  "
            f"Estimasi Total Utang Baru: {format_rupiah(estimasi_total_utang)}"
        )

        if estimasi_total_utang > limit_utang:
            self._set_validation_error(
                f"Estimasi total utang ({format_rupiah(estimasi_total_utang)}) melebihi "
                f"limit utang pelanggan ({format_rupiah(limit_utang)}). "
                "Tambahkan DP atau pilih pelanggan lain."
            )
            self.confirm_btn.setEnabled(False)
        else:
            self._set_validation_error("")
            self.confirm_btn.setEnabled(True)

    def _handle_confirm(self) -> None:
        method = self._current_method()
        customer_id: Optional[int] = None

        if method == "tunai":
            bayar = round(float(self.cash_spin.value()), 2)
            if bayar < self.total_harga:
                self._update_tunai_state()
                return
        elif method == "qris":
            if not self.qris_confirm_cb.isChecked():
                self._update_qris_state()
                return
            bayar = self.total_harga
        else:
            customer = self._selected_customer()
            if customer is None:
                self._update_bon_state()
                return
            customer_id = int(customer["id"])
            bayar = round(float(self.dp_spin.value()), 2)

        payload_items = [
            {"product_id": int(item["product_id"]), "qty": float(item["qty"])}
            for item in self.cart_items
        ]

        try:
            trx = transaction_repo.create_transaction(
                user_id=int(self.current_user["id"]),
                items=payload_items,
                metode_bayar=method,
                bayar=bayar,
                diskon=self.diskon,
                customer_id=customer_id,
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Validasi Transaksi", str(exc))
            return
        except Exception as exc:  # pragma: no cover
            QMessageBox.critical(self, "Kesalahan Database", str(exc))
            return

        self.completed_transaction = trx
        self.accept()


class HeldCartsDialog(QDialog):
    """Dialog daftar keranjang tertahan (F5) untuk dipanggil kembali ke Kasir atau dihapus."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.recalled_hold: Optional[dict] = None
        self._holds: list[dict] = []

        self.setWindowTitle("Daftar Nota Tertahan — Panggil Keranjang (F5)")
        self.setMinimumSize(760, 420)
        self._build_ui()
        self._load_holds()

    def _build_ui(self) -> None:
        from src.models import hold_repo  # lokal agar tidak circular

        self._hold_repo = hold_repo
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        hint = QLabel(
            "Pilih salah satu transaksi yang sedang ditahan (parkir) lalu klik "
            "'Panggil ke Keranjang' untuk melanjutkan pembayaran."
        )
        hint.setObjectName("MutedLabel")
        layout.addWidget(hint)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["Kode Hold", "Waktu", "Catatan / Pembeli", "Kasir", "Item", "Estimasi Total"]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        for col, w in ((0, 130), (1, 135), (3, 100), (4, 65), (5, 115)):
            self.table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.Interactive
            )
            self.table.setColumnWidth(col, w)
        self.table.doubleClicked.connect(self._handle_recall)
        layout.addWidget(self.table, 1)

        btn_row = QHBoxLayout()
        self.delete_btn = QPushButton("Hapus Nota Tertahan")
        self.delete_btn.setObjectName("DangerButton")
        self.delete_btn.clicked.connect(self._handle_delete)
        btn_row.addWidget(self.delete_btn)
        btn_row.addStretch(1)

        close_btn = QPushButton("Tutup")
        close_btn.clicked.connect(self.reject)
        self.recall_btn = QPushButton("Panggil ke Keranjang (Enter)")
        self.recall_btn.setObjectName("PrimaryButton")
        self.recall_btn.setDefault(True)
        self.recall_btn.clicked.connect(self._handle_recall)
        btn_row.addWidget(close_btn)
        btn_row.addWidget(self.recall_btn)
        layout.addLayout(btn_row)

    def _load_holds(self) -> None:
        self._holds = self._hold_repo.list_held_carts()
        self.table.setUpdatesEnabled(False)
        try:
            self.table.setRowCount(len(self._holds))
            for idx, hold in enumerate(self._holds):
                note_parts = []
                if hold.get("catatan"):
                    note_parts.append(str(hold["catatan"]))
                if hold.get("customer_nama"):
                    note_parts.append(f"[{hold['customer_nama']}]")
                note_text = " ".join(note_parts) or "-"
                vals = (
                    str(hold["kode_hold"]),
                    str(hold["created_at"]),
                    note_text,
                    str(hold.get("kasir_nama") or "-"),
                    f"{hold['item_count']} item",
                    format_rupiah(hold["total_estimasi"]),
                )
                for c_idx, txt in enumerate(vals):
                    cell = QTableWidgetItem(txt)
                    if c_idx == 5:
                        cell.setTextAlignment(
                            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                        )
                    elif c_idx == 4:
                        cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    self.table.setItem(idx, c_idx, cell)
        finally:
            self.table.setUpdatesEnabled(True)

        has_rows = len(self._holds) > 0
        self.recall_btn.setEnabled(has_rows)
        self.delete_btn.setEnabled(has_rows)
        if has_rows:
            self.table.selectRow(0)

    def _selected_hold(self) -> Optional[dict]:
        row = self.table.currentRow()
        if 0 <= row < len(self._holds):
            return self._holds[row]
        return None

    def _handle_recall(self) -> None:
        hold = self._selected_hold()
        if hold is None:
            return
        self.recalled_hold = hold
        self.accept()

    def _handle_delete(self) -> None:
        hold = self._selected_hold()
        if hold is None:
            return
        reply = QMessageBox.question(
            self,
            "Hapus Nota Tertahan?",
            f"Hapus keranjang tertahan '{hold['kode_hold']}' secara permanen?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        self._hold_repo.delete_held_cart(int(hold["id"]))
        self._load_holds()

