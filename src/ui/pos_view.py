"""Tampilan Layar Kasir (POS) bergaya SID Retail PRO v5 dengan PySide6 (Qt6).

Tata letak:
- Atas Kiri : Info Faktur & Pilihan Pelanggan
- Atas Kanan: Display Grand Total Jumbo (LED) + Cetak Ulang (F9)
- Baris Scan: Input Kode/Barcode (auto-focus) + Qty Cepat + F1 Cari + F2 Qty + Esc Batal
- Tengah    : Tabel Keranjang Belanja kotak-kotak tegas (9 kolom)
- Bawah Kiri: Tombol Cepat Barang (klik cepat produk populer/curah/grosir)
- Bawah Kanan: Panel Pembayaran & Kembalian Langsung (Tunai / QRIS / Bon) + [F8] Simpan & Cetak
"""

from contextlib import closing
from datetime import datetime
from typing import Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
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

from src import database
from src.models import customer_repo, product_repo, transaction_repo
from src.services import sound_service
from src.services.pricing_service import calculate_item_price
from src.ui.pos_dialogs import QuantityDialog, SearchProductDialog
from src.ui.styles import (
    COLOR_STOCK_OK_BG,
    COLOR_STOCK_OK_FG,
    COLOR_STOCK_OUT_FG,
    format_qty,
    format_rupiah,
)
from src.ui.widgets import FlexDoubleSpinBox


class PosView(QWidget):
    """Layar Kasir (POS) gaya SID Retail PRO v5 dengan pembayaran langsung & shortcut lengkap."""

    transaction_completed = Signal(dict)
    reprint_requested = Signal()
    navigate_requested = Signal(str)

    COL_NO = 0
    COL_BARCODE = 1
    COL_NAMA = 2
    COL_QTY = 3
    COL_SATUAN = 4
    COL_HARGA = 5
    COL_STATUS = 6
    COL_SUBTOTAL = 7
    COL_AKSI = 8

    def __init__(self, current_user: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.current_user = current_user
        self._cart: list[dict] = []
        self._customers_cache: list[dict] = []
        self._bayar_touched: bool = False
        self._metode_bayar: str = "tunai"

        self._build_ui()
        self._setup_shortcuts()
        self.refresh_data()
        QTimer.singleShot(0, self.focus_barcode_input)

    def _build_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(10, 10, 10, 10)
        root_layout.setSpacing(8)

        # =====================================================================
        # 1. HEADER ATAS: Info Faktur (Kiri) + Display Total Jumbo LED (Kanan)
        # =====================================================================
        top_row = QHBoxLayout()
        top_row.setSpacing(8)

        # --- Kiri: Kotak Info Faktur & Pelanggan ---
        info_group = QGroupBox("Info Faktur & Pelanggan")
        info_form = QFormLayout(info_group)
        info_form.setContentsMargins(10, 8, 10, 8)
        info_form.setSpacing(6)

        faktur_kasir_row = QHBoxLayout()
        faktur_kasir_row.setSpacing(8)
        self.faktur_input = QLineEdit()
        self.faktur_input.setReadOnly(True)
        self.faktur_input.setStyleSheet("font-weight: 700;")

        self.kasir_input = QLineEdit(
            self.current_user.get("nama") or self.current_user.get("username", "")
        )
        self.kasir_input.setReadOnly(True)
        self.kasir_input.setStyleSheet("font-weight: 700;")

        faktur_kasir_row.addWidget(self.faktur_input, 1)
        faktur_kasir_row.addWidget(QLabel("Kasir:"))
        faktur_kasir_row.addWidget(self.kasir_input, 1)

        self.customer_combo = QComboBox()
        self.customer_combo.currentIndexChanged.connect(self._recalculate_totals)

        info_form.addRow("No. Faktur:", faktur_kasir_row)
        info_form.addRow("Pelanggan:", self.customer_combo)
        top_row.addWidget(info_group, 1)

        # --- Kanan: Layar Display Grand Total Jumbo ---
        led_box = QFrame()
        led_box.setObjectName("LedTotalBox")
        led_layout = QVBoxLayout(led_box)
        led_layout.setContentsMargins(14, 10, 14, 10)
        led_layout.setSpacing(4)

        led_top = QHBoxLayout()
        led_caption = QLabel("TOTAL BELANJA (DISPLAY KASIR)")
        led_caption.setObjectName("LedTotalCaption")
        self.item_count_label = QLabel("0 item")
        self.item_count_label.setObjectName("LedTotalCaption")
        self.item_count_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        led_top.addWidget(led_caption)
        led_top.addStretch(1)
        led_top.addWidget(self.item_count_label)

        self.grand_total_label = QLabel("Rp 0")
        self.grand_total_label.setObjectName("LedTotalValue")
        self.grand_total_label.setAlignment(Qt.AlignmentFlag.AlignRight)

        led_bottom = QHBoxLayout()
        self.last_trx_label = QLabel("Siap scan barcode...")
        self.last_trx_label.setObjectName("LedMetaLabel")

        self.reprint_btn = QPushButton("[F9] Cetak Ulang")
        self.reprint_btn.setEnabled(False)
        self.reprint_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reprint_btn.clicked.connect(self._handle_reprint_last)

        led_bottom.addWidget(self.last_trx_label, 1)
        led_bottom.addWidget(self.reprint_btn)

        led_layout.addLayout(led_top)
        led_layout.addWidget(self.grand_total_label)
        led_layout.addLayout(led_bottom)
        top_row.addWidget(led_box, 1)

        root_layout.addLayout(top_row)

        # =====================================================================
        # 2. BARIS INPUT KODE / BARCODE + QTY CEPAT + SHORTCUT BUTTONS
        # =====================================================================
        scan_card = QFrame()
        scan_card.setObjectName("Card")
        scan_layout = QHBoxLayout(scan_card)
        scan_layout.setContentsMargins(10, 8, 10, 8)
        scan_layout.setSpacing(8)

        scan_lbl = QLabel("KODE / BARCODE:")
        scan_lbl.setStyleSheet("font-weight: 800; color: #1E3A8A;")

        self.barcode_input = QLineEdit()
        self.barcode_input.setPlaceholderText(
            "Scan barcode atau ketik nama barang lalu tekan Enter..."
        )
        self.barcode_input.setMinimumHeight(34)
        barcode_font = QFont()
        barcode_font.setPointSize(11)
        barcode_font.setBold(True)
        self.barcode_input.setFont(barcode_font)
        self.barcode_input.returnPressed.connect(self._handle_barcode_enter)

        self.quick_qty_spin = FlexDoubleSpinBox()
        self.quick_qty_spin.setRange(1.0, 10000.0)
        self.quick_qty_spin.setDecimals(0)
        self.quick_qty_spin.setValue(1.0)
        self.quick_qty_spin.setFixedWidth(74)
        self.quick_qty_spin.setMinimumHeight(32)
        self.quick_qty_spin.enter_pressed.connect(self._handle_barcode_enter)

        self.add_scan_btn = QPushButton("+ Masuk")
        self.add_scan_btn.setObjectName("PrimaryButton")
        self.add_scan_btn.setMinimumHeight(32)
        self.add_scan_btn.clicked.connect(self._handle_barcode_enter)

        self.search_btn = QPushButton("[F1] Cari Barang")
        self.search_btn.setMinimumHeight(32)
        self.search_btn.clicked.connect(self._open_search_dialog)

        self.edit_qty_btn = QPushButton("[F2] Ubah Qty")
        self.edit_qty_btn.setMinimumHeight(32)
        self.edit_qty_btn.clicked.connect(self._edit_selected_qty)

        self.clear_btn = QPushButton("[Esc] Batal")
        self.clear_btn.setObjectName("DangerButton")
        self.clear_btn.setMinimumHeight(32)
        self.clear_btn.clicked.connect(self._handle_clear_cart)

        scan_layout.addWidget(scan_lbl)
        scan_layout.addWidget(self.barcode_input, 1)
        scan_layout.addWidget(QLabel("Qty:"))
        scan_layout.addWidget(self.quick_qty_spin)
        scan_layout.addWidget(self.add_scan_btn)
        scan_layout.addWidget(self.search_btn)
        scan_layout.addWidget(self.edit_qty_btn)
        scan_layout.addWidget(self.clear_btn)
        root_layout.addWidget(scan_card)

        # =====================================================================
        # 3. TABEL KERANJANG BELANJA KOTAK-KOTAK TEGAS
        # =====================================================================
        self.cart_table = QTableWidget(0, 9)
        self.cart_table.setMinimumHeight(180)
        self.cart_table.setHorizontalHeaderLabels(
            [
                "No",
                "Kode / Barcode",
                "Nama Barang",
                "Qty",
                "Satuan",
                "Harga Satuan",
                "Status",
                "Subtotal",
                "Aksi",
            ]
        )
        self.cart_table.setShowGrid(True)
        self.cart_table.setAlternatingRowColors(True)
        self.cart_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.cart_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.cart_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.cart_table.verticalHeader().setVisible(False)
        self.cart_table.horizontalHeader().setSectionResizeMode(
            self.COL_NAMA, QHeaderView.ResizeMode.Stretch
        )
        for col in (
            self.COL_NO,
            self.COL_BARCODE,
            self.COL_QTY,
            self.COL_SATUAN,
            self.COL_HARGA,
            self.COL_STATUS,
            self.COL_SUBTOTAL,
            self.COL_AKSI,
        ):
            self.cart_table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.ResizeToContents
            )
        self.cart_table.doubleClicked.connect(self._edit_selected_qty)
        root_layout.addWidget(self.cart_table, 1)

        # =====================================================================
        # 4. PANEL BAWAH: Tombol Cepat Barang (Kiri) + Pembayaran Langsung (Kanan)
        # =====================================================================
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(8)

        # --- Bawah Kiri: Tombol Cepat Barang ---
        quick_group = QGroupBox("Tombol Cepat Barang (Klik Langsung untuk Tambah)")
        self.quick_grid_layout = QGridLayout(quick_group)
        self.quick_grid_layout.setContentsMargins(8, 6, 8, 6)
        self.quick_grid_layout.setSpacing(6)
        bottom_row.addWidget(quick_group, 3)

        # --- Bawah Kanan: Pembayaran & Kembalian Langsung ---
        pay_group = QGroupBox("Pembayaran & Kembalian")
        pay_vbox = QVBoxLayout(pay_group)
        pay_vbox.setContentsMargins(10, 6, 10, 8)
        pay_vbox.setSpacing(6)

        # Pilihan Metode Bayar (Tunai / QRIS / Bon)
        method_row = QHBoxLayout()
        method_row.setSpacing(6)
        self.method_group = QButtonGroup(self)
        self.method_group.setExclusive(True)

        self.btn_tunai = QPushButton("1. Tunai")
        self.btn_qris = QPushButton("2. QRIS")
        self.btn_bon = QPushButton("3. Bon / Piutang")
        for btn, key in (
            (self.btn_tunai, "tunai"),
            (self.btn_qris, "qris"),
            (self.btn_bon, "bon"),
        ):
            btn.setCheckable(True)
            btn.setProperty("methodButton", True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, m=key: self._set_payment_method(m))
            self.method_group.addButton(btn)
            method_row.addWidget(btn)
        self.btn_tunai.setChecked(True)
        pay_vbox.addLayout(method_row)

        # Form Nominal Pembayaran
        pay_form = QFormLayout()
        pay_form.setSpacing(5)

        self.subtotal_label = QLabel("Rp 0")
        self.subtotal_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.subtotal_label.setStyleSheet("font-weight: 700;")

        self.diskon_spin = FlexDoubleSpinBox()
        self.diskon_spin.setRange(0.0, 100_000_000.0)
        self.diskon_spin.setDecimals(0)
        self.diskon_spin.setSingleStep(500.0)
        self.diskon_spin.setPrefix("Rp ")
        self.diskon_spin.setGroupSeparatorShown(True)
        self.diskon_spin.valueChanged.connect(self._on_diskon_changed)

        self.bayar_title_label = QLabel("Bayar Tunai:")
        self.bayar_spin = FlexDoubleSpinBox()
        self.bayar_spin.setRange(0.0, 1_000_000_000.0)
        self.bayar_spin.setDecimals(0)
        self.bayar_spin.setSingleStep(1000.0)
        self.bayar_spin.setPrefix("Rp ")
        self.bayar_spin.setGroupSeparatorShown(True)
        bayar_font = QFont()
        bayar_font.setPointSize(11)
        bayar_font.setBold(True)
        self.bayar_spin.setFont(bayar_font)
        self.bayar_spin.valueChanged.connect(self._on_bayar_changed)
        self.bayar_spin.enter_pressed.connect(self._handle_checkout)

        # Tombol nominal cepat (khusus tunai)
        self.quick_cash_widget = QWidget()
        quick_cash_row = QHBoxLayout(self.quick_cash_widget)
        quick_cash_row.setContentsMargins(0, 0, 0, 0)
        quick_cash_row.setSpacing(4)
        self.btn_cash_pas = QPushButton("Pas")
        self.btn_cash_pas.clicked.connect(lambda: self._set_quick_cash(self._current_grand_total()))
        quick_cash_row.addWidget(self.btn_cash_pas)
        for lbl, amt in (("20rb", 20000.0), ("50rb", 50000.0), ("100rb", 100000.0)):
            qbtn = QPushButton(lbl)
            qbtn.clicked.connect(lambda _c=False, v=amt: self._set_quick_cash(v))
            quick_cash_row.addWidget(qbtn)

        # Kontrol konfirmasi & notifikasi suara QRIS
        self.qris_controls_widget = QWidget()
        qris_vbox = QVBoxLayout(self.qris_controls_widget)
        qris_vbox.setContentsMargins(0, 0, 0, 0)
        qris_vbox.setSpacing(4)

        self.qris_confirm_cb = QCheckBox("Dana QRIS sudah masuk sesuai total tagihan")
        self.qris_confirm_cb.setStyleSheet("font-weight: 700;")
        self.qris_confirm_cb.toggled.connect(self._recalculate_totals)

        qris_sound_row = QHBoxLayout()
        qris_sound_row.setContentsMargins(0, 0, 0, 0)
        qris_sound_row.setSpacing(6)
        self.qris_sound_cb = QCheckBox("Notifikasi suara QRIS")
        self.qris_sound_cb.setChecked(True)
        self.test_qris_sound_btn = QPushButton("Tes Suara QRIS")
        self.test_qris_sound_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.test_qris_sound_btn.clicked.connect(self._handle_test_qris_sound)
        qris_sound_row.addWidget(self.qris_sound_cb)
        qris_sound_row.addWidget(self.test_qris_sound_btn)
        qris_sound_row.addStretch(1)

        qris_vbox.addWidget(self.qris_confirm_cb)
        qris_vbox.addLayout(qris_sound_row)
        self.qris_controls_widget.setVisible(False)

        self.change_title_label = QLabel("Kembalian:")
        self.change_title_label.setStyleSheet("font-weight: 800;")
        self.change_value_label = QLabel("Rp 0")
        self.change_value_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.change_value_label.setStyleSheet(
            f"font-size: 16px; font-weight: 800; color: {COLOR_STOCK_OK_FG};"
        )

        pay_form.addRow("Sub Total:", self.subtotal_label)
        pay_form.addRow("Diskon (Rp):", self.diskon_spin)
        pay_form.addRow(self.bayar_title_label, self.bayar_spin)
        pay_form.addRow("", self.quick_cash_widget)
        pay_form.addRow("", self.qris_controls_widget)
        pay_form.addRow(self.change_title_label, self.change_value_label)
        pay_vbox.addLayout(pay_form)

        self.bon_status_label = QLabel("")
        self.bon_status_label.setWordWrap(True)
        self.bon_status_label.setVisible(False)
        pay_vbox.addWidget(self.bon_status_label)

        self.pay_btn = QPushButton("[F8] SIMPAN && CETAK STRUK")
        self.pay_btn.setObjectName("SuccessButton")
        self.pay_btn.setMinimumHeight(38)
        self.pay_btn.setStyleSheet("font-size: 13px; font-weight: 800;")
        self.pay_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pay_btn.clicked.connect(self._handle_checkout)
        pay_vbox.addWidget(self.pay_btn)

        bottom_row.addWidget(pay_group, 2)
        root_layout.addLayout(bottom_row)

    def _setup_shortcuts(self) -> None:
        self.shortcut_search = QShortcut(QKeySequence("F1"), self)
        self.shortcut_search.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.shortcut_search.activated.connect(self._open_search_dialog)

        self.shortcut_qty = QShortcut(QKeySequence("F2"), self)
        self.shortcut_qty.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.shortcut_qty.activated.connect(self._edit_selected_qty)

        self.shortcut_pay = QShortcut(QKeySequence("F8"), self)
        self.shortcut_pay.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.shortcut_pay.activated.connect(self._handle_checkout)

        self.shortcut_reprint = QShortcut(QKeySequence("F9"), self)
        self.shortcut_reprint.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.shortcut_reprint.activated.connect(self._handle_reprint_last)

        self.shortcut_cancel = QShortcut(QKeySequence("Esc"), self)
        self.shortcut_cancel.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.shortcut_cancel.activated.connect(self._handle_clear_cart)

    def focus_barcode_input(self) -> None:
        """Mengembalikan fokus kursor ke kolom scan barcode."""
        self.barcode_input.setFocus(Qt.FocusReason.OtherFocusReason)
        self.barcode_input.selectAll()

    def _preview_next_faktur(self) -> str:
        date_str = datetime.now().strftime("%Y%m%d")
        prefix = f"TRX-{date_str}-"
        next_seq = 1
        with closing(database.get_connection()) as conn:
            row = conn.execute(
                """
                SELECT nomor_struk FROM transactions
                WHERE nomor_struk LIKE ?
                ORDER BY nomor_struk DESC LIMIT 1;
                """,
                (f"{prefix}%",),
            ).fetchone()
            if row is not None:
                try:
                    next_seq = int(str(row["nomor_struk"]).rsplit("-", 1)[-1]) + 1
                except ValueError:
                    next_seq = 1
        return f"{prefix}{next_seq:04d}"

    def _load_customers_combo(self) -> None:
        selected_id = self.customer_combo.currentData()
        self._customers_cache = customer_repo.list_customers()

        self.customer_combo.blockSignals(True)
        self.customer_combo.clear()
        self.customer_combo.addItem("— Pelanggan Umum (Tunai / QRIS) —", None)

        for cust in self._customers_cache:
            label = (
                f"{cust['nama']} — Utang: {format_rupiah(cust['total_utang'])} "
                f"/ Limit: {format_rupiah(cust['limit_utang'])}"
            )
            self.customer_combo.addItem(label, int(cust["id"]))

        if selected_id is not None:
            found = self.customer_combo.findData(selected_id)
            self.customer_combo.setCurrentIndex(found if found >= 0 else 0)
        else:
            self.customer_combo.setCurrentIndex(0)
        self.customer_combo.blockSignals(False)

    def _rebuild_quick_products_grid(self) -> None:
        while self.quick_grid_layout.count():
            item = self.quick_grid_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        products = product_repo.list_products(active_only=True)[:9]
        if not products:
            empty_box = QWidget()
            empty_vbox = QVBoxLayout(empty_box)
            empty_vbox.setContentsMargins(12, 12, 12, 12)
            empty_vbox.setSpacing(8)
            empty_vbox.setAlignment(Qt.AlignmentFlag.AlignCenter)

            msg = QLabel(
                "Belum ada barang di database.\n"
                "Tambahkan produk baru atau import dari Excel/CSV terlebih dahulu."
            )
            msg.setObjectName("MutedLabel")
            msg.setAlignment(Qt.AlignmentFlag.AlignCenter)
            msg.setWordWrap(True)
            empty_vbox.addWidget(msg)

            open_products_btn = QPushButton("Buka Master Barang / Import Excel")
            open_products_btn.setObjectName("PrimaryButton")
            open_products_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            open_products_btn.clicked.connect(
                lambda: self.navigate_requested.emit("products")
            )
            empty_vbox.addWidget(open_products_btn, 0, Qt.AlignmentFlag.AlignCenter)
            self.quick_grid_layout.addWidget(empty_box, 0, 0)
            return

        cols = 3
        for idx, prod in enumerate(products):
            is_curah = int(prod["is_curah"])
            stok = float(prod["stok"])
            tiers = product_repo.get_product_tiers(int(prod["id"]))
            tag = " [Curah]" if is_curah else (" [Grosir]" if tiers else "")
            text = (
                f"{prod['nama']}{tag}\n"
                f"{format_rupiah(prod['harga_jual'])} • "
                f"Stok: {format_qty(stok, is_curah)} {prod['satuan']}"
            )
            btn = QPushButton(text)
            btn.setProperty("quickItemButton", True)
            btn.setMinimumHeight(44)
            btn.setEnabled(stok > 0)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(
                lambda _c=False, pid=int(prod["id"]): self._quick_add_by_id(pid)
            )
            self.quick_grid_layout.addWidget(btn, idx // cols, idx % cols)

    def _quick_add_by_id(self, product_id: int) -> None:
        fresh = product_repo.get_product(product_id)
        if fresh is not None:
            self._add_product_to_cart(fresh)
        QTimer.singleShot(0, self.focus_barcode_input)

    def refresh_data(self) -> None:
        """Menyegarkan nomor faktur, daftar pelanggan, tombol cepat barang, & keranjang."""
        self.faktur_input.setText(self._preview_next_faktur())
        self._load_customers_combo()
        self._rebuild_quick_products_grid()

        if self._cart:
            with closing(database.get_connection()) as conn:
                for entry in self._cart:
                    fresh = product_repo.get_product(int(entry["product_id"]))
                    if fresh is not None:
                        entry["stok_tersedia"] = float(fresh["stok"])
                        try:
                            priced = calculate_item_price(
                                conn, int(entry["product_id"]), float(entry["qty"])
                            )
                            entry.update(priced)
                        except ValueError:
                            pass
        self._render_cart_table()
        self._recalculate_totals()
        QTimer.singleShot(0, self.focus_barcode_input)

    def _handle_barcode_enter(self) -> None:
        raw_text = self.barcode_input.text().strip()
        self.barcode_input.clear()
        if not raw_text:
            self._open_search_dialog("")
            return

        product = product_repo.get_by_barcode(raw_text, active_only=True)
        if product is not None:
            qty_hint = int(self.quick_qty_spin.value())
            self.quick_qty_spin.setValue(1.0)
            self._add_product_to_cart(
                product,
                add_qty=None if int(product["is_curah"]) == 1 else float(max(1, qty_hint)),
            )
        else:
            self._open_search_dialog(initial_keyword=raw_text)

        QTimer.singleShot(0, self.focus_barcode_input)

    def _open_search_dialog(self, initial_keyword: str = "") -> None:
        keyword = initial_keyword if isinstance(initial_keyword, str) else ""
        dialog = SearchProductDialog(initial_keyword=keyword, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.selected_product is not None:
            self._add_product_to_cart(dialog.selected_product)
        QTimer.singleShot(0, self.focus_barcode_input)

    def _find_cart_index(self, product_id: int) -> Optional[int]:
        for idx, item in enumerate(self._cart):
            if int(item["product_id"]) == int(product_id):
                return idx
        return None

    def _add_product_to_cart(
        self,
        product: dict,
        add_qty: Optional[float] = None,
    ) -> None:
        product_id = int(product["id"])
        is_curah = int(product["is_curah"]) == 1
        available_stok = float(product["stok"])

        if available_stok <= 0:
            QMessageBox.warning(
                self,
                "Stok Habis",
                f"Produk '{product['nama']}' sedang habis (stok = 0).",
            )
            return

        existing_idx = self._find_cart_index(product_id)
        existing_qty = float(self._cart[existing_idx]["qty"]) if existing_idx is not None else 0.0

        if is_curah and add_qty is None:
            remaining_stok = round(available_stok - existing_qty, 3)
            if remaining_stok <= 0:
                QMessageBox.warning(
                    self,
                    "Stok Maksimal",
                    f"Seluruh stok '{product['nama']}' ({format_qty(available_stok, 1)} "
                    f"{product['satuan']}) sudah berada di keranjang.",
                )
                return

            qty_dialog = QuantityDialog(
                product=product,
                initial_qty=min(1.0, remaining_stok),
                max_qty=remaining_stok,
                title=f"Input Timbangan / Curah — {product['nama']}",
                parent=self,
            )
            if qty_dialog.exec() != QDialog.DialogCode.Accepted:
                return
            chosen_qty = qty_dialog.get_quantity()
            target_qty = round(existing_qty + chosen_qty, 3)
        else:
            step_qty = 1.0 if add_qty is None else float(add_qty)
            target_qty = (
                round(existing_qty + step_qty, 3)
                if is_curah
                else float(int(existing_qty) + int(step_qty))
            )
            if target_qty > available_stok:
                QMessageBox.warning(
                    self,
                    "Stok Tidak Cukup",
                    f"Stok '{product['nama']}' hanya tersedia "
                    f"{format_qty(available_stok, product['is_curah'])} {product['satuan']}.",
                )
                return

        self._upsert_cart_item(product, target_qty, existing_idx)

    def _upsert_cart_item(
        self,
        product: dict,
        new_qty: float,
        existing_idx: Optional[int],
    ) -> None:
        product_id = int(product["id"])
        try:
            with closing(database.get_connection()) as conn:
                priced = calculate_item_price(conn, product_id, new_qty)
        except ValueError as exc:
            QMessageBox.warning(self, "Validasi Harga/Qty", str(exc))
            return

        entry = {
            "product_id": product_id,
            "barcode": product.get("barcode") or "-",
            "nama": product["nama"],
            "satuan": product["satuan"],
            "is_curah": int(product["is_curah"]),
            "stok_tersedia": float(product["stok"]),
            "qty": priced["qty"],
            "harga_beli": priced["harga_beli"],
            "harga_satuan": priced["harga_satuan"],
            "is_grosir": priced["is_grosir"],
            "tier_min_qty": priced["tier_min_qty"],
            "subtotal": priced["subtotal"],
        }

        if existing_idx is not None:
            self._cart[existing_idx] = entry
            focus_row = existing_idx
        else:
            self._cart.append(entry)
            focus_row = len(self._cart) - 1

        self._render_cart_table(select_row=focus_row)
        self._recalculate_totals()

    def _render_cart_table(self, select_row: Optional[int] = None) -> None:
        self.cart_table.setRowCount(len(self._cart))

        bold_font = QFont()
        bold_font.setBold(True)

        for row_idx, item in enumerate(self._cart):
            is_curah = int(item["is_curah"])
            is_grosir = bool(item["is_grosir"])

            values = [
                str(row_idx + 1),
                item["barcode"],
                item["nama"],
                format_qty(item["qty"], is_curah),
                item["satuan"],
                format_rupiah(item["harga_satuan"]),
                "GROSIR" if is_grosir else "Normal",
                format_rupiah(item["subtotal"]),
            ]

            for col_idx, text in enumerate(values):
                cell = QTableWidgetItem(text)
                if col_idx in (self.COL_QTY, self.COL_HARGA, self.COL_SUBTOTAL):
                    cell.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                elif col_idx in (self.COL_NO, self.COL_SATUAN, self.COL_STATUS):
                    cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

                if col_idx in (self.COL_NO, self.COL_SUBTOTAL):
                    cell.setFont(bold_font)

                if col_idx == self.COL_STATUS:
                    if is_grosir:
                        cell.setFont(bold_font)
                        cell.setBackground(QColor(COLOR_STOCK_OK_BG))
                        cell.setForeground(QColor(COLOR_STOCK_OK_FG))
                        tier_qty = item.get("tier_min_qty")
                        if tier_qty is not None:
                            cell.setToolTip(
                                f"Harga grosir aktif (min qty ≥ {format_qty(tier_qty, is_curah)})"
                            )
                    else:
                        cell.setForeground(QColor("#64748B"))

                self.cart_table.setItem(row_idx, col_idx, cell)

            del_btn = QPushButton("Hapus")
            del_btn.setObjectName("DangerButton")
            del_btn.setFixedHeight(26)
            del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            del_btn.clicked.connect(
                lambda _checked=False, pid=int(item["product_id"]): self._remove_cart_item(pid)
            )
            self.cart_table.setCellWidget(row_idx, self.COL_AKSI, del_btn)
            self.cart_table.setRowHeight(row_idx, 34)

        if select_row is not None and 0 <= select_row < len(self._cart):
            self.cart_table.selectRow(select_row)

    def _remove_cart_item(self, product_id: int) -> None:
        idx = self._find_cart_index(product_id)
        if idx is None:
            return
        self._cart.pop(idx)
        next_row = min(idx, len(self._cart) - 1) if self._cart else None
        self._render_cart_table(select_row=next_row)
        self._recalculate_totals()
        QTimer.singleShot(0, self.focus_barcode_input)

    def _edit_selected_qty(self) -> None:
        if not self._cart:
            QMessageBox.information(
                self,
                "Keranjang Kosong",
                "Tambahkan barang ke keranjang terlebih dahulu.",
            )
            QTimer.singleShot(0, self.focus_barcode_input)
            return

        row = self.cart_table.currentRow()
        if not (0 <= row < len(self._cart)):
            row = len(self._cart) - 1
            self.cart_table.selectRow(row)

        entry = self._cart[row]
        fresh_product = product_repo.get_product(int(entry["product_id"]))
        if fresh_product is None:
            QMessageBox.warning(self, "Produk Tidak Ditemukan", "Produk sudah dihapus.")
            return

        dialog = QuantityDialog(
            product=fresh_product,
            initial_qty=float(entry["qty"]),
            max_qty=float(fresh_product["stok"]),
            title=f"Ubah Qty (F2) — {fresh_product['nama']}",
            parent=self,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            new_qty = dialog.get_quantity()
            self._upsert_cart_item(fresh_product, new_qty, existing_idx=row)

        QTimer.singleShot(0, self.focus_barcode_input)

    def _selected_customer(self) -> Optional[dict]:
        cid = self.customer_combo.currentData()
        if cid is None:
            return None
        for cust in self._customers_cache:
            if int(cust["id"]) == int(cid):
                return cust
        return None

    def _set_payment_method(self, method: str) -> None:
        self._metode_bayar = method
        self._bayar_touched = False

        if method == "bon":
            current = self._selected_customer()
            if current is None or float(current["limit_utang"]) <= 0:
                for cust in self._customers_cache:
                    if float(cust["limit_utang"]) > 0:
                        combo_idx = self.customer_combo.findData(int(cust["id"]))
                        if combo_idx >= 0:
                            self.customer_combo.setCurrentIndex(combo_idx)
                        break

        self._recalculate_totals()

    def _set_quick_cash(self, amount: float) -> None:
        self._bayar_touched = True
        self.bayar_spin.setValue(float(amount))

    def _on_diskon_changed(self) -> None:
        self._bayar_touched = False
        self._recalculate_totals()

    def _on_bayar_changed(self) -> None:
        self._bayar_touched = True
        self._recalculate_totals()

    def _current_subtotal(self) -> float:
        return round(sum(float(item["subtotal"]) for item in self._cart), 2)

    def _current_grand_total(self) -> float:
        subtotal = self._current_subtotal()
        diskon = min(subtotal, round(float(self.diskon_spin.value()), 2))
        return round(max(0.0, subtotal - diskon), 2)

    def _recalculate_totals(self) -> None:
        subtotal = self._current_subtotal()
        self.diskon_spin.blockSignals(True)
        self.diskon_spin.setMaximum(subtotal)
        if self.diskon_spin.value() > subtotal:
            self.diskon_spin.setValue(subtotal)
        self.diskon_spin.blockSignals(False)

        grand_total = self._current_grand_total()
        self.item_count_label.setText(f"{len(self._cart)} item")
        self.subtotal_label.setText(format_rupiah(subtotal))
        self.grand_total_label.setText(format_rupiah(grand_total))

        is_tunai = self._metode_bayar == "tunai"
        is_qris = self._metode_bayar == "qris"
        is_bon = self._metode_bayar == "bon"

        self.bayar_title_label.setVisible(not is_qris)
        self.bayar_spin.setVisible(not is_qris)
        self.quick_cash_widget.setVisible(is_tunai)
        self.qris_controls_widget.setVisible(is_qris)

        self.bayar_spin.blockSignals(True)
        if is_bon:
            self.bayar_title_label.setText("DP / Bayar Awal:")
            self.bayar_spin.setMaximum(grand_total)
            if not self._bayar_touched:
                self.bayar_spin.setValue(0.0)
        elif is_tunai:
            self.bayar_title_label.setText("Bayar Tunai:")
            self.bayar_spin.setMaximum(1_000_000_000.0)
            if not self._bayar_touched:
                self.bayar_spin.setValue(grand_total)
        self.bayar_spin.blockSignals(False)

        bayar_val = round(float(self.bayar_spin.value()), 2)
        has_items = len(self._cart) > 0
        can_checkout = has_items

        if is_tunai:
            self.bon_status_label.setVisible(False)
            self.change_title_label.setText("Kembalian:")
            diff = round(bayar_val - grand_total, 2)
            if diff >= 0:
                self.change_value_label.setText(format_rupiah(diff))
                self.change_value_label.setStyleSheet(
                    f"font-size: 16px; font-weight: 800; color: {COLOR_STOCK_OK_FG};"
                )
            else:
                self.change_value_label.setText(f"Kurang {format_rupiah(abs(diff))}")
                self.change_value_label.setStyleSheet(
                    f"font-size: 15px; font-weight: 800; color: {COLOR_STOCK_OUT_FG};"
                )
                can_checkout = False
        elif is_qris:
            self.bon_status_label.setVisible(False)
            self.change_title_label.setText("Status QRIS:")
            if self.qris_confirm_cb.isChecked():
                self.change_value_label.setText("LUNAS (Siap Simpan)")
                self.change_value_label.setStyleSheet(
                    f"font-size: 14px; font-weight: 800; color: {COLOR_STOCK_OK_FG};"
                )
            else:
                self.change_value_label.setText("Belum Dikonfirmasi")
                self.change_value_label.setStyleSheet(
                    "font-size: 14px; font-weight: 800; color: #B45309;"
                )
                can_checkout = False
        else:
            self.change_title_label.setText("Sisa Utang Nota:")
            sisa_nota = round(max(0.0, grand_total - min(grand_total, bayar_val)), 2)
            self.change_value_label.setText(format_rupiah(sisa_nota))
            cust = self._selected_customer()
            if cust is None:
                msg = (
                    "Belum ada pelanggan terdaftar. Tambahkan pelanggan di menu Piutang / Bon."
                    if not self._customers_cache
                    else "Pilih pelanggan (bukan Pelanggan Umum) untuk transaksi Bon."
                )
                self.bon_status_label.setText(msg)
                self.bon_status_label.setObjectName("ErrorLabel")
                self.bon_status_label.style().unpolish(self.bon_status_label)
                self.bon_status_label.style().polish(self.bon_status_label)
                self.bon_status_label.setVisible(True)
                can_checkout = False
            else:
                total_utang = round(float(cust["total_utang"]), 2)
                limit_utang = round(float(cust["limit_utang"]), 2)
                projected = round(total_utang + sisa_nota, 2)
                if sisa_nota > 0 and projected > limit_utang:
                    self.change_value_label.setStyleSheet(
                        f"font-size: 16px; font-weight: 800; color: {COLOR_STOCK_OUT_FG};"
                    )
                    self.bon_status_label.setText(
                        f"MELEBIHI LIMIT! Estimasi utang {cust['nama']} "
                        f"({format_rupiah(projected)}) > Limit ({format_rupiah(limit_utang)})."
                    )
                    self.bon_status_label.setObjectName("ErrorLabel")
                    can_checkout = False
                else:
                    self.change_value_label.setStyleSheet(
                        "font-size: 16px; font-weight: 800; color: #B45309;"
                    )
                    self.bon_status_label.setText(
                        f"Pelanggan: {cust['nama']} • Estimasi Utang: "
                        f"{format_rupiah(projected)} / Limit: {format_rupiah(limit_utang)}"
                    )
                    self.bon_status_label.setObjectName("MutedLabel")
                self.bon_status_label.style().unpolish(self.bon_status_label)
                self.bon_status_label.style().polish(self.bon_status_label)
                self.bon_status_label.setVisible(True)

        self.pay_btn.setEnabled(can_checkout)
        self.edit_qty_btn.setEnabled(has_items)

    def _handle_clear_cart(self) -> None:
        if not self._cart:
            self.barcode_input.clear()
            self.focus_barcode_input()
            return

        reply = QMessageBox.question(
            self,
            "Batalkan Transaksi?",
            "Kosongkan seluruh barang di keranjang belanja saat ini?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._reset_cart()

        QTimer.singleShot(0, self.focus_barcode_input)

    def _reset_cart(self) -> None:
        self._cart.clear()
        self.diskon_spin.setValue(0.0)
        self._bayar_touched = False
        self.qris_confirm_cb.setChecked(False)
        self._metode_bayar = "tunai"
        self.btn_tunai.setChecked(True)
        self.customer_combo.setCurrentIndex(0)
        self._render_cart_table()
        self._recalculate_totals()

    def _handle_checkout(self) -> None:
        # Pastikan angka yang baru diketik di spinbox langsung terbaca sebelum validasi F8
        self.diskon_spin.interpretText()
        self.bayar_spin.interpretText()
        self._recalculate_totals()

        if not self._cart:
            QMessageBox.information(
                self,
                "Keranjang Kosong",
                "Scan atau pilih barang terlebih dahulu sebelum menyimpan transaksi.",
            )
            QTimer.singleShot(0, self.focus_barcode_input)
            return

        if not self.pay_btn.isEnabled():
            QMessageBox.warning(
                self,
                "Pembayaran Belum Valid",
                "Periksa nominal bayar, konfirmasi QRIS, atau batas limit utang pelanggan.",
            )
            return

        diskon = round(float(self.diskon_spin.value()), 2)
        grand_total = self._current_grand_total()
        method = self._metode_bayar
        cust = self._selected_customer()
        customer_id: Optional[int] = int(cust["id"]) if cust is not None else None

        if method == "tunai":
            bayar = round(float(self.bayar_spin.value()), 2)
        elif method == "qris":
            bayar = grand_total
        else:
            if cust is None:
                QMessageBox.warning(self, "Validasi Bon", "Pilih pelanggan terlebih dahulu.")
                return
            bayar = round(float(self.bayar_spin.value()), 2)

        grosir_map = {
            int(item["product_id"]): bool(item["is_grosir"]) for item in self._cart
        }
        payload_items = [
            {"product_id": int(item["product_id"]), "qty": float(item["qty"])}
            for item in self._cart
        ]

        try:
            trx = transaction_repo.create_transaction(
                user_id=int(self.current_user["id"]),
                items=payload_items,
                metode_bayar=method,
                bayar=bayar,
                diskon=diskon,
                customer_id=customer_id,
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Validasi Transaksi", str(exc))
            return
        except Exception as exc:  # pragma: no cover
            QMessageBox.critical(self, "Kesalahan Database", str(exc))
            return

        trx["kasir_nama"] = self.current_user.get("nama") or self.current_user.get(
            "username", ""
        )
        trx["qris_sound_enabled"] = self.qris_sound_cb.isChecked()
        if trx.get("customer_id") is not None:
            fresh_cust = customer_repo.get_customer(int(trx["customer_id"]))
            if fresh_cust is not None:
                trx["customer_nama"] = fresh_cust["nama"]
        for trx_item in trx.get("items", []):
            trx_item["is_grosir"] = grosir_map.get(int(trx_item["product_id"]), False)

        self._reset_cart()
        self.refresh_data()

        metode = str(trx["metode_bayar"]).upper()
        lines = [
            f"Nomor Struk: {trx['nomor_struk']}",
            f"Metode Bayar: {metode} ({str(trx['status_bayar']).upper()})",
            f"Total Belanja: {format_rupiah(trx['total_harga'])}",
            f"Dibayar: {format_rupiah(trx['bayar'])}",
        ]
        if trx["metode_bayar"] == "tunai":
            lines.append(f"Kembalian: {format_rupiah(trx['kembalian'])}")
        elif float(trx["sisa_utang"]) > 0:
            lines.append(f"Sisa Utang Nota: {format_rupiah(trx['sisa_utang'])}")

        self.last_trx_label.setText(
            f"Nota terakhir: {trx['nomor_struk']} • "
            f"{format_rupiah(trx['total_harga'])} ({metode})"
        )
        self.reprint_btn.setEnabled(True)
        self.transaction_completed.emit(trx)

        QMessageBox.information(
            self,
            "Transaksi Berhasil",
            "\n".join(lines),
        )
        QTimer.singleShot(0, self.focus_barcode_input)

    def _handle_test_qris_sound(self) -> None:
        sample_amount = self._current_grand_total() or 25000.0
        result = sound_service.play_qris_notification(
            amount=sample_amount,
            speak_text=True,
            async_play=True,
        )
        self.last_trx_label.setText(f"Tes suara QRIS: {result['announcement']}")
        QTimer.singleShot(0, self.focus_barcode_input)

    def _handle_reprint_last(self) -> None:
        if not self.reprint_btn.isEnabled():
            return
        self.reprint_requested.emit()
        QTimer.singleShot(0, self.focus_barcode_input)
