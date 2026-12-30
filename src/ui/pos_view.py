"""Tampilan Layar Kasir (POS) bergaya SID Retail PRO v5 dengan PySide6 (Qt6).

Tata letak 2-kolom bebas tabrakan (aman di layar 1366x768 hingga 125% DPI):
- Kolom Kiri  : Info Faktur & Pelanggan -> Baris Scan Barcode -> Tabel Keranjang Belanja (luas)
                -> Tombol Cepat Barang (scrollable)
- Kolom Kanan : Display Grand Total Jumbo LED -> Panel Pembayaran & Kembalian
                (Tunai / QRIS / Bon terpisah rapi dengan QStackedWidget) -> [F8] Simpan & Cetak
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
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from src import database
from src.models import (
    customer_repo,
    hold_repo,
    product_repo,
    promo_repo,
    shift_repo,
    transaction_repo,
)
from src.services import barcode_service, config_service, sound_service
from src.services.pricing_service import calculate_item_price
from src.ui.pos_dialogs import HeldCartsDialog, QuantityDialog, SearchProductDialog
from src.ui.return_dialogs import FindTransactionForReturnDialog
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


class PosView(QWidget):
    """Layar Kasir (POS) modern dengan Split Payment, Promo Otomatis, Poin, Multi-Satuan, & Touch Mode."""

    transaction_completed = Signal(dict)
    return_completed = Signal()
    reprint_requested = Signal()
    open_drawer_requested = Signal()
    navigate_requested = Signal(str)
    cart_updated = Signal(list, float, float, str)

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
        self._dp_touched: bool = False
        self._metode_bayar: str = "tunai"
        self._quick_category_id: Optional[int] = None
        self._auto_promo_discount: float = 0.0
        self._touch_mode: bool = False

        self._build_ui()
        self._setup_shortcuts()
        self.refresh_data()
        QTimer.singleShot(0, self.focus_barcode_input)

    def _build_ui(self) -> None:
        root_layout = QHBoxLayout(self)
        root_layout.setContentsMargins(10, 8, 10, 8)
        root_layout.setSpacing(10)

        # =====================================================================
        # KOLOM KIRI: Info Faktur, Scan Barcode, Tabel Keranjang, Tombol Cepat
        # =====================================================================
        left_col = QVBoxLayout()
        left_col.setSpacing(8)

        # --- 1. Kotak Info Faktur & Pelanggan ---
        info_card = QFrame()
        info_card.setObjectName("Card")
        info_layout = QGridLayout(info_card)
        info_layout.setContentsMargins(10, 8, 10, 8)
        info_layout.setHorizontalSpacing(8)
        info_layout.setVerticalSpacing(6)

        lbl_faktur = QLabel("No. Faktur:")
        lbl_faktur.setStyleSheet("font-weight: 700;")
        self.faktur_input = QLineEdit()
        self.faktur_input.setReadOnly(True)
        self.faktur_input.setStyleSheet("font-weight: 700;")

        lbl_kasir = QLabel("Kasir:")
        lbl_kasir.setStyleSheet("font-weight: 700;")
        self.kasir_input = QLineEdit(
            self.current_user.get("nama") or self.current_user.get("username", "")
        )
        self.kasir_input.setReadOnly(True)
        self.kasir_input.setStyleSheet("font-weight: 700;")

        lbl_plg = QLabel("Pelanggan:")
        lbl_plg.setStyleSheet("font-weight: 700;")
        self.customer_combo = QComboBox()
        self.customer_combo.currentIndexChanged.connect(self._recalculate_totals)

        self.shift_status_btn = QPushButton("Shift: Belum Dibuka")
        self.shift_status_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.shift_status_btn.setToolTip("Klik untuk membuka / menutup Shift Kasir")
        self.shift_status_btn.clicked.connect(
            lambda: self.navigate_requested.emit("shift")
        )

        info_layout.addWidget(lbl_faktur, 0, 0)
        info_layout.addWidget(self.faktur_input, 0, 1)
        info_layout.addWidget(lbl_kasir, 0, 2)
        info_layout.addWidget(self.kasir_input, 0, 3)
        info_layout.addWidget(self.shift_status_btn, 0, 4)
        info_layout.addWidget(lbl_plg, 1, 0)
        info_layout.addWidget(self.customer_combo, 1, 1, 1, 4)
        info_layout.setColumnStretch(1, 3)
        info_layout.setColumnStretch(3, 2)
        left_col.addWidget(info_card)

        # --- 2. Baris Scan Barcode + Qty Cepat + Tombol Shortcut ---
        scan_card = QFrame()
        scan_card.setObjectName("Card")
        scan_vbox = QVBoxLayout(scan_card)
        scan_vbox.setContentsMargins(10, 8, 10, 8)
        scan_vbox.setSpacing(6)

        scan_row = QHBoxLayout()
        scan_row.setSpacing(6)

        scan_lbl = QLabel("BARCODE:")
        scan_lbl.setStyleSheet("font-weight: 800; background: transparent;")

        self.barcode_input = QLineEdit()
        self.barcode_input.setPlaceholderText(
            "Scan barcode atau ketik nama barang lalu tekan Enter..."
        )
        self.barcode_input.setMinimumHeight(32)
        barcode_font = QFont()
        barcode_font.setPointSize(11)
        barcode_font.setBold(True)
        self.barcode_input.setFont(barcode_font)
        self.barcode_input.returnPressed.connect(self._handle_barcode_enter)

        self.quick_qty_spin = FlexDoubleSpinBox()
        self.quick_qty_spin.setRange(1.0, 10000.0)
        self.quick_qty_spin.setDecimals(0)
        self.quick_qty_spin.setValue(1.0)
        self.quick_qty_spin.setFixedWidth(68)
        self.quick_qty_spin.setMinimumHeight(32)
        self.quick_qty_spin.enter_pressed.connect(self._handle_barcode_enter)

        self.add_scan_btn = QPushButton("+ Masuk")
        self.add_scan_btn.setObjectName("PrimaryButton")
        self.add_scan_btn.setMinimumHeight(32)
        self.add_scan_btn.clicked.connect(self._handle_barcode_enter)

        scan_row.addWidget(scan_lbl)
        scan_row.addWidget(self.barcode_input, 1)
        scan_row.addWidget(QLabel("Qty:"))
        scan_row.addWidget(self.quick_qty_spin)
        scan_row.addWidget(self.add_scan_btn)

        shortcut_row = QHBoxLayout()
        shortcut_row.setSpacing(5)

        self.search_btn = QPushButton("[F1] Cari")
        self.search_btn.setMinimumHeight(28)
        self.search_btn.clicked.connect(self._open_search_dialog)

        self.edit_qty_btn = QPushButton("[F2] Qty")
        self.edit_qty_btn.setMinimumHeight(28)
        self.edit_qty_btn.clicked.connect(self._edit_selected_qty)

        self.hold_btn = QPushButton("[F4] Tahan")
        self.hold_btn.setMinimumHeight(28)
        self.hold_btn.setToolTip("Tahan / parkir keranjang belanja saat ini sementara")
        self.hold_btn.clicked.connect(self._handle_hold_cart)

        self.recall_btn = QPushButton("[F5] Panggil (0)")
        self.recall_btn.setMinimumHeight(28)
        self.recall_btn.setToolTip("Panggil kembali keranjang belanja yang ditahan")
        self.recall_btn.clicked.connect(self._handle_recall_cart)

        self.retur_void_btn = QPushButton("[F6] Retur/Void")
        self.retur_void_btn.setMinimumHeight(28)
        self.retur_void_btn.setToolTip("Retur barang atau batalkan nota (memerlukan otorisasi Admin)")
        self.retur_void_btn.clicked.connect(self._handle_open_return_dialog)

        self.open_drawer_btn = QPushButton("[F10] Laci")
        self.open_drawer_btn.setObjectName("WarningButton")
        self.open_drawer_btn.setMinimumHeight(28)
        self.open_drawer_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_drawer_btn.clicked.connect(self._handle_open_drawer)

        self.clear_btn = QPushButton("[Esc] Batal")
        self.clear_btn.setObjectName("DangerButton")
        self.clear_btn.setMinimumHeight(28)
        self.clear_btn.clicked.connect(self._handle_clear_cart)

        shortcut_row.addWidget(self.search_btn)
        shortcut_row.addWidget(self.edit_qty_btn)
        shortcut_row.addWidget(self.hold_btn)
        shortcut_row.addWidget(self.recall_btn)
        shortcut_row.addWidget(self.retur_void_btn)
        shortcut_row.addWidget(self.open_drawer_btn)
        shortcut_row.addStretch(1)
        shortcut_row.addWidget(self.clear_btn)

        scan_vbox.addLayout(scan_row)
        scan_vbox.addLayout(shortcut_row)
        left_col.addWidget(scan_card)

        # --- 3. Tabel Keranjang Belanja Kotak-Kotak Tegas ---
        self.cart_table = QTableWidget(0, 9)
        self.cart_table.setMinimumHeight(180)
        self.cart_table.setHorizontalHeaderLabels(
            [
                "No",
                "Kode",
                "Nama Barang",
                "Qty",
                "Sat",
                "Harga",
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
        self.cart_table.horizontalHeader().setMinimumSectionSize(32)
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
        ):
            self.cart_table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.ResizeToContents
            )
        self.cart_table.horizontalHeader().setSectionResizeMode(
            self.COL_AKSI, QHeaderView.ResizeMode.Fixed
        )
        self.cart_table.setColumnWidth(self.COL_AKSI, 70)
        self.cart_table.doubleClicked.connect(self._edit_selected_qty)
        left_col.addWidget(self.cart_table, 1)

        # --- 4. Tombol Cepat Barang + Filter Kategori (Rapi, Scrollable) ---
        quick_card = QFrame()
        quick_card.setObjectName("Card")
        quick_card.setMaximumHeight(168)
        quick_card_vbox = QVBoxLayout(quick_card)
        quick_card_vbox.setContentsMargins(10, 6, 10, 8)
        quick_card_vbox.setSpacing(6)

        quick_top = QHBoxLayout()
        quick_top.setSpacing(6)
        quick_hdr = QLabel("Barang Cepat:")
        quick_hdr.setStyleSheet("font-size: 12px; font-weight: 800; background: transparent;")
        quick_top.addWidget(quick_hdr)

        self.quick_cat_row = QHBoxLayout()
        self.quick_cat_row.setSpacing(4)
        self.quick_cat_group = QButtonGroup(self)
        self.quick_cat_group.setExclusive(True)
        quick_top.addLayout(self.quick_cat_row, 1)
        quick_card_vbox.addLayout(quick_top)

        quick_scroll = QScrollArea()
        quick_scroll.setWidgetResizable(True)
        quick_scroll.setFrameShape(QFrame.Shape.NoFrame)
        quick_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        quick_scroll.viewport().setStyleSheet("background: transparent;")
        quick_container = QWidget()
        quick_container.setObjectName("QuickContainer")
        quick_container.setStyleSheet("QWidget#QuickContainer { background: transparent; }")
        self.quick_grid_layout = QGridLayout(quick_container)
        self.quick_grid_layout.setContentsMargins(0, 0, 2, 0)
        self.quick_grid_layout.setSpacing(6)
        quick_scroll.setWidget(quick_container)
        quick_card_vbox.addWidget(quick_scroll, 1)

        left_col.addWidget(quick_card)
        root_layout.addLayout(left_col, 3)

        # =====================================================================
        # KOLOM KANAN: Display Total LED + Panel Pembayaran & Numpad Touch
        # =====================================================================
        right_widget = QWidget()
        right_widget.setMinimumWidth(368)
        right_widget.setMaximumWidth(450)
        right_col = QVBoxLayout(right_widget)
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(8)

        # --- A. Layar Display Grand Total Jumbo LED ---
        led_box = QFrame()
        led_box.setObjectName("LedTotalBox")
        led_layout = QVBoxLayout(led_box)
        led_layout.setContentsMargins(14, 10, 14, 10)
        led_layout.setSpacing(4)

        led_top = QHBoxLayout()
        led_caption = QLabel("TOTAL BELANJA (DISPLAY KASIR)")
        led_caption.setObjectName("LedTitleLabel")
        self.item_count_label = QLabel("0 item")
        self.item_count_label.setObjectName("LedTitleLabel")
        self.item_count_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        led_top.addWidget(led_caption)
        led_top.addStretch(1)
        led_top.addWidget(self.item_count_label)

        self.grand_total_label = QLabel("Rp 0")
        self.grand_total_label.setObjectName("LedTotalValue")
        self.grand_total_label.setAlignment(Qt.AlignmentFlag.AlignRight)

        led_bottom = QHBoxLayout()
        led_bottom.setSpacing(6)
        self.last_trx_label = QLabel("Siap scan barcode...")
        self.last_trx_label.setObjectName("LedMetaLabel")
        self.last_trx_label.setWordWrap(True)

        self.reprint_btn = QPushButton("[F9] Cetak Ulang")
        self.reprint_btn.setEnabled(False)
        self.reprint_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reprint_btn.clicked.connect(self._handle_reprint_last)

        led_bottom.addWidget(self.last_trx_label, 1)
        led_bottom.addWidget(self.reprint_btn)

        led_layout.addLayout(led_top)
        led_layout.addWidget(self.grand_total_label)
        led_layout.addLayout(led_bottom)
        right_col.addWidget(led_box)

        # --- B. Panel Pembayaran & Kembalian ---
        pay_card = QFrame()
        pay_card.setObjectName("Card")
        pay_outer = QVBoxLayout(pay_card)
        pay_outer.setContentsMargins(12, 10, 12, 10)
        pay_outer.setSpacing(6)

        pay_header = QLabel("PEMBAYARAN & KEMBALIAN")
        pay_header.setObjectName("SectionTitle")
        pay_outer.addWidget(pay_header)

        # Pilihan Metode Bayar (Tunai / QRIS / Bon / Split)
        method_row = QHBoxLayout()
        method_row.setSpacing(5)
        self.method_group = QButtonGroup(self)
        self.method_group.setExclusive(True)

        self.btn_tunai = QPushButton("1. Tunai")
        self.btn_qris = QPushButton("2. QRIS")
        self.btn_bon = QPushButton("3. Bon")
        self.btn_split = QPushButton("4. Split")
        for btn, key in (
            (self.btn_tunai, "tunai"),
            (self.btn_qris, "qris"),
            (self.btn_bon, "bon"),
            (self.btn_split, "split"),
        ):
            btn.setCheckable(True)
            btn.setProperty("methodButton", True)
            btn.setMinimumHeight(32)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, m=key: self._set_payment_method(m))
            self.method_group.addButton(btn)
            method_row.addWidget(btn)
        self.btn_tunai.setChecked(True)
        pay_outer.addLayout(method_row)

        # Ringkasan Sub Total, Promo Otomatis, Diskon, & Tukar Poin
        summary_form = QFormLayout()
        summary_form.setContentsMargins(0, 2, 0, 2)
        summary_form.setSpacing(5)

        self.subtotal_label = QLabel("Rp 0")
        self.subtotal_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.subtotal_label.setStyleSheet("font-size: 14px; font-weight: 800;")

        self.promo_info_label = QLabel("")
        self.promo_info_label.setStyleSheet(
            f"background-color: {COLOR_STOCK_OK_BG}; color: {COLOR_STOCK_OK_FG}; "
            "border-radius: 4px; padding: 3px 6px; font-size: 11px; font-weight: 700;"
        )
        self.promo_info_label.setVisible(False)
        self.promo_info_label.setWordWrap(True)

        self.diskon_spin = FlexDoubleSpinBox()
        self.diskon_spin.setRange(0.0, 100_000_000.0)
        self.diskon_spin.setDecimals(0)
        self.diskon_spin.setSingleStep(500.0)
        self.diskon_spin.setPrefix("Rp ")
        self.diskon_spin.setGroupSeparatorShown(True)
        self.diskon_spin.setMinimumHeight(28)
        self.diskon_spin.valueChanged.connect(self._on_diskon_changed)

        poin_row = QHBoxLayout()
        self.redeem_poin_spin = QSpinBox()
        self.redeem_poin_spin.setRange(0, 0)
        self.redeem_poin_spin.setSuffix(" poin")
        self.redeem_poin_spin.setEnabled(False)
        self.redeem_poin_spin.valueChanged.connect(self._on_diskon_changed)
        self.poin_avail_label = QLabel("Pilih member")
        self.poin_avail_label.setObjectName("MutedLabel")
        poin_row.addWidget(self.redeem_poin_spin)
        poin_row.addWidget(self.poin_avail_label, 1)

        summary_form.addRow("Sub Total:", self.subtotal_label)
        summary_form.addRow("Diskon (Rp):", self.diskon_spin)
        summary_form.addRow("Tukar Poin:", poin_row)
        pay_outer.addLayout(summary_form)
        pay_outer.addWidget(self.promo_info_label)

        divider = QFrame()
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setStyleSheet("color: #64748B;")
        pay_outer.addWidget(divider)

        # Area Metode Spesifik + Virtual Numpad dibungkus QScrollArea agar bebas tumpang tindih di layar 768px
        pay_body_scroll = QScrollArea()
        pay_body_scroll.setWidgetResizable(True)
        pay_body_scroll.setFrameShape(QFrame.Shape.NoFrame)
        pay_body_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        pay_body_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        pay_body_scroll.viewport().setStyleSheet("background: transparent;")

        pay_body_widget = QWidget()
        pay_body_widget.setObjectName("PayBodyContainer")
        pay_body_widget.setStyleSheet("QWidget#PayBodyContainer { background: transparent; }")
        pay_body_vbox = QVBoxLayout(pay_body_widget)
        pay_body_vbox.setContentsMargins(0, 0, 2, 0)
        pay_body_vbox.setSpacing(6)

        self.method_stack = QStackedWidget()
        self.method_stack.setStyleSheet("QStackedWidget { background: transparent; }")
        self.method_stack.addWidget(self._build_tunai_page())
        self.method_stack.addWidget(self._build_qris_page())
        self.method_stack.addWidget(self._build_bon_page())
        self.method_stack.addWidget(self._build_split_page())
        pay_body_vbox.addWidget(self.method_stack)

        # Virtual Numpad (Muncul saat Mode Layar Sentuh / Touch Mode aktif)
        self.touch_numpad_frame = self._build_touch_numpad()
        self.touch_numpad_frame.setVisible(False)
        pay_body_vbox.addWidget(self.touch_numpad_frame)
        pay_body_vbox.addStretch(1)

        pay_body_scroll.setWidget(pay_body_widget)
        pay_outer.addWidget(pay_body_scroll, 1)

        # Tombol Utama Simpan & Cetak (Selalu Tetap di Bawah)
        self.pay_btn = QPushButton("[F8] SIMPAN && CETAK STRUK")
        self.pay_btn.setObjectName("SuccessButton")
        self.pay_btn.setMinimumHeight(42)
        self.pay_btn.setStyleSheet("font-size: 14px; font-weight: 800;")
        self.pay_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pay_btn.clicked.connect(self._handle_checkout)
        pay_outer.addWidget(self.pay_btn)

        right_col.addWidget(pay_card, 1)
        root_layout.addWidget(right_widget)

    def _build_touch_numpad(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("TouchNumpad")
        frame.setStyleSheet("QFrame#TouchNumpad { background: transparent; border: none; }")
        grid = QGridLayout(frame)
        grid.setContentsMargins(0, 2, 0, 2)
        grid.setSpacing(4)
        keys = [
            ("7", 0, 0), ("8", 0, 1), ("9", 0, 2), ("⌫", 0, 3),
            ("4", 1, 0), ("5", 1, 1), ("6", 1, 2), ("C", 1, 3),
            ("1", 2, 0), ("2", 2, 1), ("3", 2, 2), ("000", 2, 3),
            ("0", 3, 0), (".", 3, 1), ("Scan/Enter", 3, 2, 1, 2),
        ]
        for entry in keys:
            lbl, r, c = entry[0], entry[1], entry[2]
            rs = entry[3] if len(entry) > 3 else 1
            cs = entry[4] if len(entry) > 4 else 1
            btn = QPushButton(lbl)
            btn.setProperty("numpadBtn", True)
            if lbl == "Scan/Enter":
                btn.setObjectName("PrimaryButton")
            btn.clicked.connect(lambda _ch=False, k=lbl: self._on_numpad_press(k))
            grid.addWidget(btn, r, c, rs, cs)
        return frame

    def _on_numpad_press(self, key: str) -> None:
        if key == "Scan/Enter":
            if self.barcode_input.text().strip():
                self._handle_barcode_enter()
            else:
                self._handle_checkout()
            return
        cur = self.barcode_input.text()
        if key == "C":
            self.barcode_input.clear()
        elif key == "⌫":
            self.barcode_input.setText(cur[:-1])
        else:
            self.barcode_input.setText(cur + key)
        self.barcode_input.setFocus()

    def set_touch_mode(self, enabled: bool) -> None:
        """Mengaktifkan / menonaktifkan Mode Layar Sentuh (tombol besar + Numpad Virtual)."""
        self._touch_mode = bool(enabled)
        self.touch_numpad_frame.setVisible(self._touch_mode)
        self.pay_btn.setMinimumHeight(52 if self._touch_mode else 42)
        for btn in (self.btn_tunai, self.btn_qris, self.btn_bon, self.btn_split):
            btn.setMinimumHeight(40 if self._touch_mode else 32)

    def _build_tunai_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("TunaiPage")
        page.setStyleSheet("QWidget#TunaiPage { background: transparent; }")
        vbox = QVBoxLayout(page)
        vbox.setContentsMargins(0, 4, 0, 4)
        vbox.setSpacing(8)

        bayar_lbl = QLabel("Uang Tunai Diterima:")
        bayar_lbl.setStyleSheet("font-weight: 700; background: transparent;")
        vbox.addWidget(bayar_lbl)

        self.bayar_spin = FlexDoubleSpinBox()
        self.bayar_spin.setRange(0.0, 1_000_000_000.0)
        self.bayar_spin.setDecimals(0)
        self.bayar_spin.setSingleStep(1000.0)
        self.bayar_spin.setPrefix("Rp ")
        self.bayar_spin.setGroupSeparatorShown(True)
        self.bayar_spin.setMinimumHeight(36)
        bayar_font = QFont()
        bayar_font.setPointSize(13)
        bayar_font.setBold(True)
        self.bayar_spin.setFont(bayar_font)
        self.bayar_spin.valueChanged.connect(self._on_bayar_changed)
        self.bayar_spin.enter_pressed.connect(self._handle_checkout)
        vbox.addWidget(self.bayar_spin)

        # Tombol nominal cepat
        quick_cash_row = QHBoxLayout()
        quick_cash_row.setSpacing(6)
        self.btn_cash_pas = QPushButton("Uang Pas")
        self.btn_cash_pas.setMinimumHeight(30)
        self.btn_cash_pas.clicked.connect(
            lambda: self._set_quick_cash(self._current_grand_total())
        )
        quick_cash_row.addWidget(self.btn_cash_pas)
        for lbl, amt in (("20rb", 20000.0), ("50rb", 50000.0), ("100rb", 100000.0)):
            qbtn = QPushButton(lbl)
            qbtn.setMinimumHeight(30)
            qbtn.clicked.connect(lambda _c=False, v=amt: self._set_quick_cash(v))
            quick_cash_row.addWidget(qbtn)
        vbox.addLayout(quick_cash_row)

        # Kotak Kembalian / Kurang Bayar
        self.tunai_result_box = QFrame()
        self.tunai_result_box.setObjectName("TunaiResultBox")
        self.tunai_result_box.setStyleSheet(
            f"QFrame#TunaiResultBox {{ background-color: {COLOR_STOCK_OK_BG}; "
            "border: 1px solid #86EFAC; border-radius: 4px; }"
        )
        res_layout = QHBoxLayout(self.tunai_result_box)
        res_layout.setContentsMargins(10, 8, 10, 8)
        self.tunai_result_title = QLabel("KEMBALIAN:")
        self.tunai_result_title.setStyleSheet(
            f"font-size: 12px; font-weight: 800; color: {COLOR_STOCK_OK_FG}; border: none; background: transparent;"
        )
        self.tunai_result_value = QLabel("Rp 0")
        self.tunai_result_value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.tunai_result_value.setStyleSheet(
            f"font-size: 18px; font-weight: 800; color: {COLOR_STOCK_OK_FG}; border: none; background: transparent;"
        )
        res_layout.addWidget(self.tunai_result_title)
        res_layout.addWidget(self.tunai_result_value, 1)
        vbox.addWidget(self.tunai_result_box)

        vbox.addStretch(1)
        return page

    def _build_qris_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("QrisPage")
        page.setStyleSheet("QWidget#QrisPage { background: transparent; }")
        vbox = QVBoxLayout(page)
        vbox.setContentsMargins(0, 4, 0, 4)
        vbox.setSpacing(8)

        self.qris_amount_label = QLabel("Tagihan QRIS: Rp 0")
        self.qris_amount_label.setStyleSheet(
            "background-color: #EFF6FF; color: #1E3A8A; border: 1px solid #93C5FD; "
            "border-radius: 4px; padding: 8px 10px; font-size: 14px; font-weight: 800;"
        )
        vbox.addWidget(self.qris_amount_label)

        self.qris_confirm_cb = QCheckBox("Dana QRIS sudah masuk sesuai total tagihan")
        self.qris_confirm_cb.setStyleSheet("font-weight: 700;")
        self.qris_confirm_cb.toggled.connect(self._recalculate_totals)
        vbox.addWidget(self.qris_confirm_cb)

        qris_sound_row = QHBoxLayout()
        qris_sound_row.setSpacing(6)
        self.qris_sound_cb = QCheckBox("Notifikasi suara QRIS")
        self.qris_sound_cb.setChecked(True)
        self.test_qris_sound_btn = QPushButton("Tes Suara QRIS")
        self.test_qris_sound_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.test_qris_sound_btn.clicked.connect(self._handle_test_qris_sound)
        qris_sound_row.addWidget(self.qris_sound_cb)
        qris_sound_row.addStretch(1)
        qris_sound_row.addWidget(self.test_qris_sound_btn)
        vbox.addLayout(qris_sound_row)

        self.qris_status_box = QLabel("STATUS: Belum Dikonfirmasi")
        self.qris_status_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qris_status_box.setStyleSheet(
            f"background-color: {COLOR_STOCK_LOW_BG}; color: {COLOR_STOCK_LOW_FG}; "
            "border: 1px solid #FCD34D; border-radius: 4px; padding: 8px; "
            "font-size: 13px; font-weight: 800;"
        )
        vbox.addWidget(self.qris_status_box)

        vbox.addStretch(1)
        return page

    def _build_bon_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("BonPage")
        page.setStyleSheet("QWidget#BonPage { background: transparent; }")
        vbox = QVBoxLayout(page)
        vbox.setContentsMargins(0, 4, 0, 4)
        vbox.setSpacing(8)

        dp_lbl = QLabel("DP / Bayar Awal (Rp 0 jika Bon Penuh):")
        dp_lbl.setStyleSheet("font-weight: 700; background: transparent;")
        vbox.addWidget(dp_lbl)

        self.dp_spin = FlexDoubleSpinBox()
        self.dp_spin.setRange(0.0, 1_000_000_000.0)
        self.dp_spin.setDecimals(0)
        self.dp_spin.setSingleStep(5000.0)
        self.dp_spin.setPrefix("Rp ")
        self.dp_spin.setGroupSeparatorShown(True)
        self.dp_spin.setMinimumHeight(34)
        self.dp_spin.valueChanged.connect(self._on_dp_changed)
        self.dp_spin.enter_pressed.connect(self._handle_checkout)
        vbox.addWidget(self.dp_spin)

        # Kotak Sisa Utang Nota
        self.bon_result_box = QFrame()
        self.bon_result_box.setObjectName("BonResultBox")
        self.bon_result_box.setStyleSheet(
            f"QFrame#BonResultBox {{ background-color: {COLOR_STOCK_LOW_BG}; "
            "border: 1px solid #FCD34D; border-radius: 4px; }"
        )
        bon_res_layout = QHBoxLayout(self.bon_result_box)
        bon_res_layout.setContentsMargins(10, 8, 10, 8)
        bon_res_title = QLabel("SISA UTANG NOTA:")
        bon_res_title.setStyleSheet(
            f"font-size: 12px; font-weight: 800; color: {COLOR_STOCK_LOW_FG}; border: none; background: transparent;"
        )
        self.bon_sisa_value = QLabel("Rp 0")
        self.bon_sisa_value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.bon_sisa_value.setStyleSheet(
            f"font-size: 17px; font-weight: 800; color: {COLOR_STOCK_LOW_FG}; border: none; background: transparent;"
        )
        bon_res_layout.addWidget(bon_res_title)
        bon_res_layout.addWidget(self.bon_sisa_value, 1)
        vbox.addWidget(self.bon_result_box)

        self.bon_status_label = QLabel("")
        self.bon_status_label.setWordWrap(True)
        vbox.addWidget(self.bon_status_label)

        vbox.addStretch(1)
        return page

    def _build_split_page(self) -> QWidget:
        """Halaman Pembayaran Gabungan / Split Payment (Tunai + QRIS + Sisa Bon) v1.5.8."""
        page = QWidget()
        page.setObjectName("SplitPage")
        page.setStyleSheet("QWidget#SplitPage { background: transparent; }")
        vbox = QVBoxLayout(page)
        vbox.setContentsMargins(0, 4, 0, 4)
        vbox.setSpacing(6)

        form = QFormLayout()
        form.setSpacing(6)

        self.split_tunai_spin = FlexDoubleSpinBox()
        self.split_tunai_spin.setRange(0.0, 1_000_000_000.0)
        self.split_tunai_spin.setDecimals(0)
        self.split_tunai_spin.setPrefix("Rp ")
        self.split_tunai_spin.setGroupSeparatorShown(True)
        self.split_tunai_spin.valueChanged.connect(self._recalculate_totals)

        self.split_qris_spin = FlexDoubleSpinBox()
        self.split_qris_spin.setRange(0.0, 1_000_000_000.0)
        self.split_qris_spin.setDecimals(0)
        self.split_qris_spin.setPrefix("Rp ")
        self.split_qris_spin.setGroupSeparatorShown(True)
        self.split_qris_spin.valueChanged.connect(self._recalculate_totals)

        self.split_bon_cb = QCheckBox("Catat kekurangan sebagai Bon pelanggan")
        self.split_bon_cb.toggled.connect(self._recalculate_totals)

        form.addRow("Bayar Tunai:", self.split_tunai_spin)
        form.addRow("Bayar QRIS:", self.split_qris_spin)
        vbox.addLayout(form)
        vbox.addWidget(self.split_bon_cb)

        self.split_status_label = QLabel("Masukkan nominal Tunai & QRIS.")
        self.split_status_label.setWordWrap(True)
        self.split_status_label.setStyleSheet("font-weight: 700; padding: 4px 0;")
        vbox.addWidget(self.split_status_label)

        vbox.addStretch(1)
        return page

    def _setup_shortcuts(self) -> None:
        self.shortcut_search = QShortcut(QKeySequence("F1"), self)
        self.shortcut_search.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.shortcut_search.activated.connect(self._open_search_dialog)

        self.shortcut_qty = QShortcut(QKeySequence("F2"), self)
        self.shortcut_qty.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.shortcut_qty.activated.connect(self._edit_selected_qty)

        self.shortcut_hold = QShortcut(QKeySequence("F4"), self)
        self.shortcut_hold.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.shortcut_hold.activated.connect(self._handle_hold_cart)

        self.shortcut_recall = QShortcut(QKeySequence("F5"), self)
        self.shortcut_recall.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.shortcut_recall.activated.connect(self._handle_recall_cart)

        self.shortcut_retur = QShortcut(QKeySequence("F6"), self)
        self.shortcut_retur.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.shortcut_retur.activated.connect(self._handle_open_return_dialog)

        self.shortcut_pay = QShortcut(QKeySequence("F8"), self)
        self.shortcut_pay.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.shortcut_pay.activated.connect(self._handle_checkout)

        self.shortcut_reprint = QShortcut(QKeySequence("F9"), self)
        self.shortcut_reprint.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.shortcut_reprint.activated.connect(self._handle_reprint_last)

        self.shortcut_drawer = QShortcut(QKeySequence("F10"), self)
        self.shortcut_drawer.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.shortcut_drawer.activated.connect(self._handle_open_drawer)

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
            poin_c = int(cust.get("poin", 0))
            label = (
                f"{cust['nama']} — Utang: {format_rupiah(cust['total_utang'])} "
                f"/ Limit: {format_rupiah(cust['limit_utang'])} • Poin: {poin_c}"
            )
            self.customer_combo.addItem(label, int(cust["id"]))

        if selected_id is not None:
            found = self.customer_combo.findData(selected_id)
            self.customer_combo.setCurrentIndex(found if found >= 0 else 0)
        else:
            self.customer_combo.setCurrentIndex(0)
        self.customer_combo.blockSignals(False)

    def _rebuild_quick_category_pills(self) -> None:
        while self.quick_cat_row.count():
            item = self.quick_cat_row.takeAt(0)
            w = item.widget()
            if w is not None:
                self.quick_cat_group.removeButton(w)
                w.setParent(None)
                w.deleteLater()

        cats = product_repo.list_categories()[:5]
        entries: list[tuple[str, Optional[int]]] = [("Semua", None)] + [
            (str(c["nama_kategori"])[:14], int(c["id"])) for c in cats
        ]
        for lbl, cid in entries:
            btn = QPushButton(lbl)
            btn.setCheckable(True)
            btn.setProperty("catPill", True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            if cid == self._quick_category_id:
                btn.setChecked(True)
            btn.clicked.connect(lambda _c=False, cat_id=cid: self._select_quick_category(cat_id))
            self.quick_cat_group.addButton(btn)
            self.quick_cat_row.addWidget(btn)
        self.quick_cat_row.addStretch(1)

    def _select_quick_category(self, category_id: Optional[int]) -> None:
        self._quick_category_id = category_id
        self._rebuild_quick_products_grid(rebuild_pills=False)

    def _rebuild_quick_products_grid(self, rebuild_pills: bool = True) -> None:
        if rebuild_pills:
            self._rebuild_quick_category_pills()
        while self.quick_grid_layout.count():
            item = self.quick_grid_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

        products = product_repo.list_products(
            category_id=self._quick_category_id, active_only=True, limit=12
        )
        if not products:
            empty_box = QWidget()
            empty_box.setStyleSheet("background: transparent;")
            empty_vbox = QVBoxLayout(empty_box)
            empty_vbox.setContentsMargins(8, 6, 8, 6)
            empty_vbox.setSpacing(6)
            empty_vbox.setAlignment(Qt.AlignmentFlag.AlignCenter)

            msg = QLabel(
                "Belum ada barang pada kategori ini. Tambahkan produk atau import dari Excel/CSV/PDF."
                if self._quick_category_id is not None
                else "Belum ada barang di database. Tambahkan produk baru atau import dari Excel/CSV/PDF."
            )
            msg.setObjectName("MutedLabel")
            msg.setAlignment(Qt.AlignmentFlag.AlignCenter)
            msg.setWordWrap(True)
            empty_vbox.addWidget(msg)

            open_products_btn = QPushButton("Buka Master Barang / Import")
            open_products_btn.setObjectName("PrimaryButton")
            open_products_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            open_products_btn.clicked.connect(
                lambda: self.navigate_requested.emit("products")
            )
            empty_vbox.addWidget(open_products_btn, 0, Qt.AlignmentFlag.AlignCenter)
            self.quick_grid_layout.addWidget(empty_box, 0, 0)
            return

        tiers_map = product_repo.get_tiers_map([int(p["id"]) for p in products])
        cols = 3
        for idx, prod in enumerate(products):
            is_curah = int(prod["is_curah"])
            stok = float(prod["stok"])
            tiers = tiers_map.get(int(prod["id"]), [])
            tag = " [Curah]" if is_curah else (" [Grosir]" if tiers else "")
            text = (
                f"{prod['nama']}{tag}\n"
                f"{format_rupiah(prod['harga_jual'])} • "
                f"Stok: {format_qty(stok, is_curah)} {prod['satuan']}"
            )
            btn = QPushButton(text)
            btn.setProperty("quickItemButton", True)
            btn.setMinimumHeight(48 if self._touch_mode else 42)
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

    def _update_shift_badge(self) -> None:
        active = shift_repo.get_active_shift()
        if active is not None:
            self.shift_status_btn.setText(f"Shift: {active['kode_shift']}")
            self.shift_status_btn.setStyleSheet(
                f"background-color: {COLOR_STOCK_OK_BG}; color: {COLOR_STOCK_OK_FG}; "
                "border: 1px solid #86EFAC; border-radius: 4px; padding: 3px 8px; "
                "font-size: 11px; font-weight: 800;"
            )
        else:
            self.shift_status_btn.setText("Shift: Belum Buka")
            self.shift_status_btn.setStyleSheet(
                f"background-color: {COLOR_STOCK_LOW_BG}; color: {COLOR_STOCK_LOW_FG}; "
                "border: 1px solid #FCD34D; border-radius: 4px; padding: 3px 8px; "
                "font-size: 11px; font-weight: 700;"
            )

    def refresh_data(self) -> None:
        """Menyegarkan nomor faktur, daftar pelanggan, tombol cepat barang, badge hold & shift, & keranjang."""
        self.faktur_input.setText(self._preview_next_faktur())
        self._load_customers_combo()
        self._rebuild_quick_products_grid()
        self._update_hold_badge()
        self._update_shift_badge()

        if self._cart:
            with closing(database.get_connection()) as conn:
                for entry in self._cart:
                    fresh = product_repo.get_product(int(entry["product_id"]))
                    if fresh is not None:
                        entry["stok_tersedia"] = float(fresh["stok"])
                        try:
                            priced = calculate_item_price(
                                conn,
                                int(entry["product_id"]),
                                float(entry["qty"]),
                                unit_id=entry.get("unit_id"),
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
            matched_unit = product.get("matched_unit")
            unit_id = int(matched_unit["id"]) if matched_unit is not None else None
            qty_hint = int(self.quick_qty_spin.value())
            self.quick_qty_spin.setValue(1.0)
            is_curah_base = int(product["is_curah"]) == 1 and unit_id is None
            self._add_product_to_cart(
                product,
                add_qty=None if is_curah_base else float(max(1, qty_hint)),
                unit_id=unit_id,
            )
            QTimer.singleShot(0, self.focus_barcode_input)
            return

        # Coba urai barcode timbangan digital (prefiks 20–29, mis. 210012301250C -> PLU 00123, berat 1.25 kg)
        scale_info = barcode_service.parse_scale_barcode(raw_text)
        if scale_info is not None:
            scale_prod = (
                product_repo.get_by_barcode(scale_info["plu"], active_only=True)
                or product_repo.get_by_barcode(scale_info["plu_short"], active_only=True)
            )
            if scale_prod is not None:
                if scale_info["mode"] == "weight" and scale_info["weight_kg"]:
                    add_kg = float(scale_info["weight_kg"])
                else:
                    harga = float(scale_prod["harga_jual"] or 0.0)
                    add_kg = round(float(scale_info["price_rp"]) / harga, 3) if harga > 0 else 1.0
                self._add_product_to_cart(scale_prod, add_qty=add_kg, unit_id=None)
                QTimer.singleShot(0, self.focus_barcode_input)
                return

        self._open_search_dialog(initial_keyword=raw_text)
        QTimer.singleShot(0, self.focus_barcode_input)

    def _open_search_dialog(self, initial_keyword: str = "") -> None:
        keyword = initial_keyword if isinstance(initial_keyword, str) else ""
        dialog = SearchProductDialog(initial_keyword=keyword, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.selected_product is not None:
            self._add_product_to_cart(dialog.selected_product)
        QTimer.singleShot(0, self.focus_barcode_input)

    def _find_cart_index(
        self, product_id: int, unit_id: Optional[int] = None
    ) -> Optional[int]:
        for idx, item in enumerate(self._cart):
            if int(item["product_id"]) == int(product_id) and item.get("unit_id") == unit_id:
                return idx
        return None

    def _cart_base_qty_for_product(
        self, product_id: int, exclude_idx: Optional[int] = None
    ) -> float:
        total = 0.0
        for idx, item in enumerate(self._cart):
            if idx == exclude_idx:
                continue
            if int(item["product_id"]) == int(product_id):
                base = item.get("base_qty")
                if base is None:
                    base = float(item["qty"]) * float(item.get("unit_conversion", 1.0))
                total += float(base)
        return round(total, 4)

    def _resolve_unit_meta(
        self, product: dict, unit_id: Optional[int]
    ) -> tuple[float, str, Optional[str]]:
        if unit_id is None:
            return 1.0, str(product["satuan"]), product.get("barcode")
        matched = product.get("matched_unit")
        if matched is not None and int(matched["id"]) == int(unit_id):
            return (
                float(matched["konversi"]),
                str(matched["nama_satuan"]),
                matched.get("barcode") or product.get("barcode"),
            )
        for u in product_repo.get_product_units(int(product["id"])):
            if int(u["id"]) == int(unit_id):
                return (
                    float(u["konversi"]),
                    str(u["nama_satuan"]),
                    u.get("barcode") or product.get("barcode"),
                )
        return 1.0, str(product["satuan"]), product.get("barcode")

    def _add_product_to_cart(
        self,
        product: dict,
        add_qty: Optional[float] = None,
        unit_id: Optional[int] = None,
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

        existing_idx = self._find_cart_index(product_id, unit_id)
        existing_qty = float(self._cart[existing_idx]["qty"]) if existing_idx is not None else 0.0
        other_base_qty = self._cart_base_qty_for_product(product_id, exclude_idx=existing_idx)
        remaining_base_for_line = round(available_stok - other_base_qty, 4)

        if is_curah and add_qty is None and unit_id is None:
            remaining_stok = round(remaining_base_for_line - existing_qty, 3)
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
                selected_unit_id=None,
                parent=self,
            )
            if qty_dialog.exec() != QDialog.DialogCode.Accepted:
                return
            chosen_qty = qty_dialog.get_quantity()
            chosen_unit_id = qty_dialog.get_unit_id()
            if chosen_unit_id is not None:
                self._add_product_to_cart(
                    product, add_qty=chosen_qty, unit_id=chosen_unit_id
                )
                return
            target_qty = round(existing_qty + chosen_qty, 3)
        else:
            unit_conv, unit_name, _bc = self._resolve_unit_meta(product, unit_id)
            step_qty = 1.0 if add_qty is None else float(add_qty)
            is_decimal_line = is_curah and unit_id is None
            target_qty = (
                round(existing_qty + step_qty, 3)
                if is_decimal_line
                else float(int(round(existing_qty)) + int(round(step_qty)))
            )
            needed_base_qty = round(target_qty * unit_conv, 4)
            if needed_base_qty > remaining_base_for_line + 1e-9:
                QMessageBox.warning(
                    self,
                    "Stok Tidak Cukup",
                    f"Stok '{product['nama']}' tersisa "
                    f"{format_qty(max(0.0, remaining_base_for_line), product['is_curah'])} {product['satuan']}, "
                    f"tidak cukup untuk {format_qty(target_qty, 1 if is_decimal_line else 0)} {unit_name} "
                    f"({format_qty(needed_base_qty, product['is_curah'])} {product['satuan']}).",
                )
                return

        self._upsert_cart_item(product, target_qty, existing_idx, unit_id=unit_id)

    def _upsert_cart_item(
        self,
        product: dict,
        new_qty: float,
        existing_idx: Optional[int],
        unit_id: Optional[int] = None,
    ) -> None:
        product_id = int(product["id"])
        duplicate_idx = self._find_cart_index(product_id, unit_id)
        merge_into_duplicate = (
            existing_idx is not None
            and duplicate_idx is not None
            and duplicate_idx != existing_idx
        )
        effective_qty = new_qty
        if merge_into_duplicate:
            effective_qty = round(float(self._cart[duplicate_idx]["qty"]) + float(new_qty), 3)

        try:
            with closing(database.get_connection()) as conn:
                priced = calculate_item_price(conn, product_id, effective_qty, unit_id=unit_id)
        except ValueError as exc:
            QMessageBox.warning(self, "Validasi Harga/Qty", str(exc))
            return

        _conv, _uname, display_barcode = self._resolve_unit_meta(product, unit_id)
        entry = {
            "product_id": product_id,
            "unit_id": priced["unit_id"],
            "unit_name": priced["unit_name"],
            "unit_conversion": priced["unit_conversion"],
            "base_qty": priced["base_qty"],
            "barcode": display_barcode or "-",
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

        if merge_into_duplicate and duplicate_idx is not None and existing_idx is not None:
            self._cart[duplicate_idx] = entry
            self._cart.pop(existing_idx)
            focus_row = duplicate_idx if duplicate_idx < existing_idx else duplicate_idx - 1
        elif existing_idx is not None:
            self._cart[existing_idx] = entry
            focus_row = existing_idx
        else:
            self._cart.append(entry)
            focus_row = len(self._cart) - 1

        self._render_cart_table(select_row=focus_row)
        self._recalculate_totals()

    def _render_cart_table(self, select_row: Optional[int] = None) -> None:
        self.cart_table.clearContents()
        self.cart_table.setRowCount(0)
        self.cart_table.setRowCount(len(self._cart))

        bold_font = QFont()
        bold_font.setBold(True)

        for row_idx, item in enumerate(self._cart):
            is_curah = int(item["is_curah"])
            is_grosir = bool(item["is_grosir"])
            unit_conv = float(item.get("unit_conversion") or 1.0)
            unit_name = str(item.get("unit_name") or item["satuan"])
            is_multi_unit = unit_conv != 1.0
            satuan_disp = (
                f"{unit_name} (×{format_qty(unit_conv, is_curah)})"
                if is_multi_unit
                else unit_name
            )
            status_disp = "GROSIR" if is_grosir else ("MULTI" if is_multi_unit else "Normal")

            values = [
                str(row_idx + 1),
                item["barcode"],
                item["nama"],
                format_qty(item["qty"], 0 if is_multi_unit else is_curah),
                satuan_disp,
                format_rupiah(item["harga_satuan"]),
                status_disp,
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
                    elif is_multi_unit:
                        cell.setFont(bold_font)
                        cell.setBackground(QColor("#EFF6FF"))
                        cell.setForeground(QColor("#1D4ED8"))
                        base_qty_str = format_qty(
                            float(item.get("base_qty", float(item["qty"]) * unit_conv)),
                            is_curah,
                        )
                        cell.setToolTip(
                            f"Multi-satuan: potong stok {base_qty_str} {item['satuan']}"
                        )
                    else:
                        cell.setForeground(QColor("#64748B"))

                self.cart_table.setItem(row_idx, col_idx, cell)

            del_btn = QPushButton("Hapus")
            del_btn.setObjectName("TableDangerButton")
            del_btn.setStyleSheet(
                "QPushButton#TableDangerButton { background-color: #DC2626; color: #FFFFFF; "
                "border: 1px solid #991B1B; border-radius: 3px; font-size: 11px; "
                "font-weight: 700; padding: 0px 2px; margin: 3px 3px; }"
                "QPushButton#TableDangerButton:hover { background-color: #B91C1C; }"
            )
            del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            del_btn.clicked.connect(
                lambda _checked=False, pid=int(item["product_id"]), uid=item.get("unit_id"): (
                    self._remove_cart_item(pid, uid)
                )
            )
            self.cart_table.setCellWidget(row_idx, self.COL_AKSI, del_btn)
            self.cart_table.setRowHeight(row_idx, 34)

        if select_row is not None and 0 <= select_row < len(self._cart):
            self.cart_table.selectRow(select_row)

    def _remove_cart_item(self, product_id: int, unit_id: Optional[int] = None) -> None:
        idx = self._find_cart_index(product_id, unit_id)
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
        pid = int(entry["product_id"])
        fresh_product = product_repo.get_product(pid)
        if fresh_product is None:
            QMessageBox.warning(self, "Produk Tidak Ditemukan", "Produk sudah dihapus.")
            return

        other_base = self._cart_base_qty_for_product(pid, exclude_idx=row)
        max_base_for_line = max(0.0, round(float(fresh_product["stok"]) - other_base, 4))

        dialog = QuantityDialog(
            product=fresh_product,
            initial_qty=float(entry["qty"]),
            max_qty=max_base_for_line,
            title=f"Ubah Qty / Satuan (F2) — {fresh_product['nama']}",
            selected_unit_id=entry.get("unit_id"),
            parent=self,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            new_qty = dialog.get_quantity()
            new_unit_id = dialog.get_unit_id()
            self._upsert_cart_item(
                fresh_product, new_qty, existing_idx=row, unit_id=new_unit_id
            )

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
        self._dp_touched = False

        if method == "tunai":
            self.method_stack.setCurrentIndex(0)
        elif method == "qris":
            self.method_stack.setCurrentIndex(1)
        elif method == "bon":
            self.method_stack.setCurrentIndex(2)
            current = self._selected_customer()
            if current is None or float(current["limit_utang"]) <= 0:
                for cust in self._customers_cache:
                    if float(cust["limit_utang"]) > 0:
                        combo_idx = self.customer_combo.findData(int(cust["id"]))
                        if combo_idx >= 0:
                            self.customer_combo.setCurrentIndex(combo_idx)
                        break
        else:
            self.method_stack.setCurrentIndex(3)
            gt = self._current_grand_total()
            if self.split_tunai_spin.value() == 0 and self.split_qris_spin.value() == 0 and gt > 0:
                half = round(gt / 2.0, 0)
                self.split_tunai_spin.blockSignals(True)
                self.split_qris_spin.blockSignals(True)
                self.split_tunai_spin.setValue(half)
                self.split_qris_spin.setValue(max(0.0, gt - half))
                self.split_tunai_spin.blockSignals(False)
                self.split_qris_spin.blockSignals(False)

        self._recalculate_totals()

    def _set_quick_cash(self, amount: float) -> None:
        self._bayar_touched = True
        self.bayar_spin.setValue(float(amount))

    def _on_diskon_changed(self) -> None:
        self._bayar_touched = False
        self._dp_touched = False
        self._recalculate_totals()

    def _on_bayar_changed(self) -> None:
        self._bayar_touched = True
        self._recalculate_totals()

    def _on_dp_changed(self) -> None:
        self._dp_touched = True
        self._recalculate_totals()

    def _current_subtotal(self) -> float:
        return round(sum(float(item["subtotal"]) for item in self._cart), 2)

    def _current_poin_discount(self) -> float:
        redeem = int(self.redeem_poin_spin.value())
        if redeem <= 0:
            return 0.0
        cfg = config_service.load_config()
        val_per_poin = float(cfg.get("poin_nilai_per_poin", 100.0))
        return round(redeem * val_per_poin, 2)

    def _current_total_discount(self) -> float:
        subtotal = self._current_subtotal()
        manual_and_promo = round(float(self.diskon_spin.value()) + self._auto_promo_discount, 2)
        poin_disc = self._current_poin_discount()
        return round(min(subtotal, manual_and_promo + poin_disc), 2)

    def _current_grand_total(self) -> float:
        subtotal = self._current_subtotal()
        return round(max(0.0, subtotal - self._current_total_discount()), 2)

    def _recalculate_totals(self) -> None:
        subtotal = self._current_subtotal()

        # Evaluasi promo aktif otomatis (v1.5.7)
        promo_eval = promo_repo.evaluate_cart_promos(self._cart)
        self._auto_promo_discount = float(promo_eval["total_promo_discount"])
        applied_promos = promo_eval["applied_promos"]
        if self._auto_promo_discount > 0 and applied_promos:
            names = ", ".join({p["promo_nama"] for p in applied_promos})
            self.promo_info_label.setText(
                f"Promo Aktif ({names}): -{format_rupiah(self._auto_promo_discount)}"
            )
            self.promo_info_label.setVisible(True)
        else:
            self.promo_info_label.setVisible(False)

        # Update batas penukaran poin member terpilih
        cust = self._selected_customer()
        cfg = config_service.load_config()
        poin_enabled = bool(cfg.get("poin_enabled", True))
        val_per_poin = float(cfg.get("poin_nilai_per_poin", 100.0))
        self.redeem_poin_spin.blockSignals(True)
        if poin_enabled and cust is not None and int(cust.get("poin", 0)) > 0:
            avail_p = int(cust.get("poin", 0))
            self.redeem_poin_spin.setEnabled(True)
            self.redeem_poin_spin.setMaximum(avail_p)
            if self.redeem_poin_spin.value() > avail_p:
                self.redeem_poin_spin.setValue(avail_p)
            red_val = self.redeem_poin_spin.value() * val_per_poin
            self.poin_avail_label.setText(
                f"Tersedia {avail_p} poin (-{format_rupiah(red_val)})"
                if red_val > 0
                else f"Tersedia {avail_p} poin (1p={format_rupiah(val_per_poin)})"
            )
        else:
            self.redeem_poin_spin.setValue(0)
            self.redeem_poin_spin.setMaximum(0)
            self.redeem_poin_spin.setEnabled(False)
            self.poin_avail_label.setText(
                "0 poin" if cust is not None else "Pilih member"
            )
        self.redeem_poin_spin.blockSignals(False)

        max_manual_disc = max(0.0, round(subtotal - self._auto_promo_discount, 2))
        self.diskon_spin.blockSignals(True)
        self.diskon_spin.setMaximum(max_manual_disc)
        if self.diskon_spin.value() > max_manual_disc:
            self.diskon_spin.setValue(max_manual_disc)
        self.diskon_spin.blockSignals(False)

        grand_total = self._current_grand_total()
        self.item_count_label.setText(f"{len(self._cart)} item")
        self.subtotal_label.setText(format_rupiah(subtotal))
        self.grand_total_label.setText(format_rupiah(grand_total))
        self.qris_amount_label.setText(f"Tagihan QRIS: {format_rupiah(grand_total)}")

        # Sinkronkan nilai default bayar & DP
        self.bayar_spin.blockSignals(True)
        if not self._bayar_touched:
            self.bayar_spin.setValue(grand_total)
        self.bayar_spin.blockSignals(False)

        self.dp_spin.blockSignals(True)
        self.dp_spin.setMaximum(grand_total)
        if not self._dp_touched:
            self.dp_spin.setValue(0.0)
        elif self.dp_spin.value() > grand_total:
            self.dp_spin.setValue(grand_total)
        self.dp_spin.blockSignals(False)

        has_items = len(self._cart) > 0
        can_checkout = has_items

        if self._metode_bayar == "tunai":
            bayar_val = round(float(self.bayar_spin.value()), 2)
            diff = round(bayar_val - grand_total, 2)
            if diff >= 0:
                self.tunai_result_box.setStyleSheet(
                    f"QFrame#TunaiResultBox {{ background-color: {COLOR_STOCK_OK_BG}; "
                    "border: 1px solid #86EFAC; border-radius: 4px; }"
                )
                self.tunai_result_title.setText("KEMBALIAN:")
                self.tunai_result_title.setStyleSheet(
                    f"font-size: 12px; font-weight: 800; color: {COLOR_STOCK_OK_FG}; border: none; background: transparent;"
                )
                self.tunai_result_value.setText(format_rupiah(diff))
                self.tunai_result_value.setStyleSheet(
                    f"font-size: 18px; font-weight: 800; color: {COLOR_STOCK_OK_FG}; border: none; background: transparent;"
                )
            else:
                self.tunai_result_box.setStyleSheet(
                    f"QFrame#TunaiResultBox {{ background-color: {COLOR_STOCK_OUT_BG}; "
                    "border: 1px solid #FCA5A5; border-radius: 4px; }"
                )
                self.tunai_result_title.setText("KURANG BAYAR:")
                self.tunai_result_title.setStyleSheet(
                    f"font-size: 12px; font-weight: 800; color: {COLOR_STOCK_OUT_FG}; border: none; background: transparent;"
                )
                self.tunai_result_value.setText(format_rupiah(abs(diff)))
                self.tunai_result_value.setStyleSheet(
                    f"font-size: 18px; font-weight: 800; color: {COLOR_STOCK_OUT_FG}; border: none; background: transparent;"
                )
                can_checkout = False
        elif self._metode_bayar == "qris":
            if self.qris_confirm_cb.isChecked():
                self.qris_status_box.setText("STATUS: LUNAS — Siap Simpan & Bunyikan Suara")
                self.qris_status_box.setStyleSheet(
                    f"background-color: {COLOR_STOCK_OK_BG}; color: {COLOR_STOCK_OK_FG}; "
                    "border: 1px solid #86EFAC; border-radius: 4px; padding: 8px; "
                    "font-size: 13px; font-weight: 800;"
                )
            else:
                self.qris_status_box.setText("STATUS: Centang Konfirmasi Dana QRIS Dulu")
                self.qris_status_box.setStyleSheet(
                    f"background-color: {COLOR_STOCK_LOW_BG}; color: {COLOR_STOCK_LOW_FG}; "
                    "border: 1px solid #FCD34D; border-radius: 4px; padding: 8px; "
                    "font-size: 13px; font-weight: 800;"
                )
                can_checkout = False
        elif self._metode_bayar == "bon":
            dp_val = round(float(self.dp_spin.value()), 2)
            sisa_nota = round(max(0.0, grand_total - min(grand_total, dp_val)), 2)
            self.bon_sisa_value.setText(format_rupiah(sisa_nota))
            if cust is None:
                msg = (
                    "Belum ada pelanggan terdaftar. Tambahkan pelanggan di menu Piutang / Bon."
                    if not self._customers_cache
                    else "Pilih pelanggan (bukan Pelanggan Umum) di bagian atas untuk transaksi Bon."
                )
                self.bon_status_label.setText(msg)
                self.bon_status_label.setObjectName("ErrorLabel")
                self.bon_status_label.style().unpolish(self.bon_status_label)
                self.bon_status_label.style().polish(self.bon_status_label)
                can_checkout = False
            else:
                total_utang = round(float(cust["total_utang"]), 2)
                limit_utang = round(float(cust["limit_utang"]), 2)
                projected = round(total_utang + sisa_nota, 2)
                if sisa_nota > 0 and projected > limit_utang:
                    self.bon_result_box.setStyleSheet(
                        f"QFrame#BonResultBox {{ background-color: {COLOR_STOCK_OUT_BG}; "
                        "border: 1px solid #FCA5A5; border-radius: 4px; }"
                    )
                    self.bon_sisa_value.setStyleSheet(
                        f"font-size: 17px; font-weight: 800; color: {COLOR_STOCK_OUT_FG}; border: none; background: transparent;"
                    )
                    self.bon_status_label.setText(
                        f"MELEBIHI LIMIT! Estimasi utang {cust['nama']} "
                        f"({format_rupiah(projected)}) > Limit ({format_rupiah(limit_utang)})."
                    )
                    self.bon_status_label.setObjectName("ErrorLabel")
                    can_checkout = False
                else:
                    self.bon_result_box.setStyleSheet(
                        f"QFrame#BonResultBox {{ background-color: {COLOR_STOCK_LOW_BG}; "
                        "border: 1px solid #FCD34D; border-radius: 4px; }"
                    )
                    self.bon_sisa_value.setStyleSheet(
                        f"font-size: 17px; font-weight: 800; color: {COLOR_STOCK_LOW_FG}; border: none; background: transparent;"
                    )
                    self.bon_status_label.setText(
                        f"Pelanggan: {cust['nama']}\n"
                        f"Estimasi Total Utang: {format_rupiah(projected)} / "
                        f"Limit: {format_rupiah(limit_utang)}"
                    )
                    self.bon_status_label.setObjectName("MutedLabel")
                self.bon_status_label.style().unpolish(self.bon_status_label)
                self.bon_status_label.style().polish(self.bon_status_label)
        else:
            # Mode Split Payment (Gabungan Tunai + QRIS + opsional Bon)
            s_tunai = round(float(self.split_tunai_spin.value()), 2)
            s_qris = round(float(self.split_qris_spin.value()), 2)
            paid_sum = round(s_tunai + s_qris, 2)
            shortfall = round(grand_total - paid_sum, 2)
            if shortfall <= 0:
                kembalian = abs(shortfall)
                self.split_status_label.setText(
                    f"LUNAS GABUNGAN (Tunai {format_rupiah(s_tunai)} + QRIS {format_rupiah(s_qris)})"
                    + (f" • Kembalian: {format_rupiah(kembalian)}" if kembalian > 0 else "")
                )
                self.split_status_label.setStyleSheet(
                    f"color: {COLOR_STOCK_OK_FG}; font-weight: 800;"
                )
            elif self.split_bon_cb.isChecked():
                if cust is None:
                    self.split_status_label.setText("Pilih pelanggan terdaftar untuk sisa Bon.")
                    self.split_status_label.setStyleSheet("color: #EF4444; font-weight: 800;")
                    can_checkout = False
                elif float(cust["total_utang"]) + shortfall > float(cust["limit_utang"]):
                    self.split_status_label.setText(
                        f"Sisa Bon {format_rupiah(shortfall)} melebihi limit utang {cust['nama']}!"
                    )
                    self.split_status_label.setStyleSheet("color: #EF4444; font-weight: 800;")
                    can_checkout = False
                else:
                    self.split_status_label.setText(
                        f"Tunai {format_rupiah(s_tunai)} + QRIS {format_rupiah(s_qris)} + Bon {format_rupiah(shortfall)}"
                    )
                    self.split_status_label.setStyleSheet(
                        f"color: {COLOR_STOCK_LOW_FG}; font-weight: 800;"
                    )
            else:
                self.split_status_label.setText(
                    f"Kurang bayar {format_rupiah(shortfall)} (tambahkan nominal atau centang Bon)."
                )
                self.split_status_label.setStyleSheet("color: #EF4444; font-weight: 800;")
                can_checkout = False

        self.pay_btn.setEnabled(can_checkout)
        self.edit_qty_btn.setEnabled(has_items)
        # Kirim update real-time ke Layar Pembeli (CustomerDisplayWindow)
        self.cart_updated.emit(
            list(self._cart),
            grand_total,
            self._current_total_discount(),
            self._metode_bayar,
        )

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
        self._auto_promo_discount = 0.0
        self.diskon_spin.setValue(0.0)
        self.redeem_poin_spin.setValue(0)
        self._bayar_touched = False
        self._dp_touched = False
        self.qris_confirm_cb.setChecked(False)
        self.split_tunai_spin.setValue(0.0)
        self.split_qris_spin.setValue(0.0)
        self.split_bon_cb.setChecked(False)
        self._metode_bayar = "tunai"
        self.btn_tunai.setChecked(True)
        self.method_stack.setCurrentIndex(0)
        self.customer_combo.setCurrentIndex(0)
        self._render_cart_table()
        self._recalculate_totals()

    def _handle_checkout(self) -> None:
        # Pastikan angka yang baru diketik di spinbox langsung terbaca sebelum validasi F8
        self.diskon_spin.interpretText()
        self.bayar_spin.interpretText()
        self.dp_spin.interpretText()
        self.split_tunai_spin.interpretText()
        self.split_qris_spin.interpretText()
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

        diskon_non_poin = round(float(self.diskon_spin.value()) + self._auto_promo_discount, 2)
        redeem_poin = int(self.redeem_poin_spin.value())
        grand_total = self._current_grand_total()
        method = self._metode_bayar
        cust = self._selected_customer()
        customer_id: Optional[int] = int(cust["id"]) if cust is not None else None
        split_payload: Optional[list[dict]] = None

        if method == "tunai":
            bayar = round(float(self.bayar_spin.value()), 2)
        elif method == "qris":
            bayar = grand_total
        elif method == "bon":
            if cust is None:
                QMessageBox.warning(self, "Validasi Bon", "Pilih pelanggan terlebih dahulu.")
                return
            bayar = round(float(self.dp_spin.value()), 2)
        else:
            s_tunai = round(float(self.split_tunai_spin.value()), 2)
            s_qris = round(float(self.split_qris_spin.value()), 2)
            shortfall = round(max(0.0, grand_total - (s_tunai + s_qris)), 2)
            split_payload = []
            if s_tunai > 0:
                split_payload.append({"metode": "tunai", "jumlah": s_tunai})
            if s_qris > 0:
                split_payload.append({"metode": "qris", "jumlah": s_qris})
            if shortfall > 0 and self.split_bon_cb.isChecked():
                split_payload.append({"metode": "bon", "jumlah": shortfall})
            bayar = round(s_tunai + s_qris, 2)

        grosir_flags = [bool(item["is_grosir"]) for item in self._cart]
        payload_items = [
            {
                "product_id": int(item["product_id"]),
                "qty": float(item["qty"]),
                "unit_id": item.get("unit_id"),
            }
            for item in self._cart
        ]
        cfg = config_service.load_config()

        try:
            trx = transaction_repo.create_transaction(
                user_id=int(self.current_user["id"]),
                items=payload_items,
                metode_bayar="tunai" if method == "split" else method,
                bayar=bayar,
                diskon=diskon_non_poin,
                customer_id=customer_id,
                split_payments=split_payload,
                poin_redeemed=redeem_poin,
                poin_rupiah_per_poin=float(cfg.get("poin_rupiah_per_poin", 10000.0)),
                poin_nilai_per_poin=float(cfg.get("poin_nilai_per_poin", 100.0)),
                poin_enabled=bool(cfg.get("poin_enabled", True)),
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
        for idx_item, trx_item in enumerate(trx.get("items", [])):
            trx_item["is_grosir"] = (
                grosir_flags[idx_item] if idx_item < len(grosir_flags) else False
            )

        self._reset_cart()
        self.refresh_data()

        metode = "SPLIT" if int(trx.get("is_split", 0)) == 1 else str(trx["metode_bayar"]).upper()
        lines = [
            f"Nomor Struk: {trx['nomor_struk']}",
            f"Metode Bayar: {metode} ({str(trx['status_bayar']).upper()})",
            f"Total Belanja: {format_rupiah(trx['total_harga'])}",
            f"Dibayar: {format_rupiah(trx['bayar'])}",
        ]
        if float(trx.get("kembalian", 0.0)) > 0:
            lines.append(f"Kembalian: {format_rupiah(trx['kembalian'])}")
        elif float(trx["sisa_utang"]) > 0:
            lines.append(f"Sisa Utang Nota: {format_rupiah(trx['sisa_utang'])}")
        if int(trx.get("poin_earned", 0)) > 0:
            lines.append(f"Poin Member Didapat: +{trx['poin_earned']} poin")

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

    def _handle_open_drawer(self) -> None:
        self.open_drawer_requested.emit()
        QTimer.singleShot(0, self.focus_barcode_input)

    def _update_hold_badge(self) -> None:
        count = hold_repo.count_held_carts()
        self.recall_btn.setText(f"[F5] Panggil ({count})")

    def _handle_hold_cart(self) -> None:
        if not self._cart:
            QMessageBox.information(
                self,
                "Keranjang Kosong",
                "Tambahkan barang ke keranjang terlebih dahulu sebelum menahan transaksi.",
            )
            QTimer.singleShot(0, self.focus_barcode_input)
            return

        catatan, ok = QInputDialog.getText(
            self,
            "Tahan Transaksi (F4)",
            "Catatan / nama pembeli untuk menandai keranjang ini (opsional):",
        )
        if not ok:
            QTimer.singleShot(0, self.focus_barcode_input)
            return

        cust = self._selected_customer()
        customer_id = int(cust["id"]) if cust is not None else None
        diskon = round(float(self.diskon_spin.value()), 2)

        try:
            saved = hold_repo.hold_cart(
                user_id=int(self.current_user["id"]),
                items=self._cart,
                diskon=diskon,
                customer_id=customer_id,
                catatan=catatan,
            )
        except Exception as exc:
            QMessageBox.critical(self, "Gagal Menahan Transaksi", str(exc))
            return

        self._reset_cart()
        self._update_hold_badge()
        self.last_trx_label.setText(
            f"Ditahan: {saved.get('kode_hold', '')} ({saved.get('item_count', 0)} item)"
        )
        QTimer.singleShot(0, self.focus_barcode_input)

    def _restore_held_cart(self, hold_data: dict) -> bool:
        """Memuat ulang item dari nota tertahan ke keranjang aktif dengan validasi harga & stok terbaru."""
        items_raw = hold_data.get("items") or []
        restored: list[dict] = []
        skipped_notes: list[str] = []
        allocated_base: dict[int, float] = {}

        with closing(database.get_connection()) as conn:
            for item in items_raw:
                pid = int(item["product_id"])
                req_qty = float(item["qty"])
                raw_uid = item.get("unit_id")
                unit_id: Optional[int] = int(raw_uid) if raw_uid is not None else None

                fresh = product_repo.get_product(pid)
                if fresh is None or int(fresh.get("is_active", 1)) == 0:
                    skipped_notes.append(f"- {item.get('nama', pid)}: produk sudah nonaktif/dihapus.")
                    continue
                avail_total = float(fresh["stok"])
                remaining_base = round(avail_total - allocated_base.get(pid, 0.0), 4)
                if remaining_base <= 0:
                    skipped_notes.append(f"- {fresh['nama']}: stok habis.")
                    continue

                unit_conv = 1.0
                display_bc = fresh.get("barcode") or "-"
                if unit_id is not None:
                    unit_row = conn.execute(
                        "SELECT * FROM product_units WHERE id = ? AND product_id = ?;",
                        (unit_id, pid),
                    ).fetchone()
                    if unit_row is None:
                        skipped_notes.append(
                            f"- {fresh['nama']}: satuan '{item.get('unit_name', '')}' sudah dihapus, dikembalikan ke satuan dasar."
                        )
                        unit_id = None
                    else:
                        unit_conv = float(unit_row["konversi"])
                        display_bc = unit_row["barcode"] or display_bc

                max_in_unit = remaining_base / unit_conv if unit_conv > 0 else 0.0
                use_qty = min(req_qty, max_in_unit)
                if int(fresh["is_curah"]) == 0 or unit_id is not None:
                    use_qty = float(int(use_qty + 1e-9))
                if use_qty <= 0:
                    skipped_notes.append(f"- {fresh['nama']}: stok tidak mencukupi.")
                    continue
                if use_qty < req_qty:
                    skipped_notes.append(
                        f"- {fresh['nama']}: qty disesuaikan dari {req_qty} menjadi {use_qty} (mengikuti stok)."
                    )
                priced = calculate_item_price(conn, pid, use_qty, unit_id=unit_id)
                allocated_base[pid] = round(
                    allocated_base.get(pid, 0.0) + float(priced["base_qty"]), 4
                )
                restored.append(
                    {
                        "product_id": pid,
                        "unit_id": priced["unit_id"],
                        "unit_name": priced["unit_name"],
                        "unit_conversion": priced["unit_conversion"],
                        "base_qty": priced["base_qty"],
                        "barcode": display_bc,
                        "nama": fresh["nama"],
                        "satuan": fresh["satuan"],
                        "is_curah": int(fresh["is_curah"]),
                        "stok_tersedia": avail_total,
                        "qty": priced["qty"],
                        "harga_beli": priced["harga_beli"],
                        "harga_satuan": priced["harga_satuan"],
                        "is_grosir": priced["is_grosir"],
                        "tier_min_qty": priced["tier_min_qty"],
                        "subtotal": priced["subtotal"],
                    }
                )

        if not restored:
            QMessageBox.warning(
                self,
                "Tidak Dapat Memanggil Nota",
                "Semua item pada nota tertahan ini sudah habis atau tidak aktif:\n"
                + "\n".join(skipped_notes),
            )
            return False

        self._reset_cart()
        self._cart = restored
        if hold_data.get("customer_id") is not None:
            idx = self.customer_combo.findData(int(hold_data["customer_id"]))
            if idx >= 0:
                self.customer_combo.setCurrentIndex(idx)
        restored_subtotal = self._current_subtotal()
        self.diskon_spin.setMaximum(restored_subtotal)
        self.diskon_spin.setValue(min(restored_subtotal, float(hold_data.get("diskon", 0.0))))
        self._render_cart_table(select_row=0)
        self._recalculate_totals()

        hold_repo.delete_held_cart(int(hold_data["id"]))
        self._update_hold_badge()
        self.last_trx_label.setText(f"Dipanggil: {hold_data.get('kode_hold', '')}")

        if skipped_notes:
            QMessageBox.information(
                self,
                "Catatan Penyesuaian Stok",
                "Sebagian item disesuaikan dengan stok terbaru:\n" + "\n".join(skipped_notes),
            )
        return True

    def _handle_recall_cart(self) -> None:
        if hold_repo.count_held_carts() == 0:
            QMessageBox.information(
                self,
                "Tidak Ada Nota Tertahan",
                "Saat ini belum ada keranjang transaksi yang ditahan (tekan F4 untuk menahan keranjang).",
            )
            QTimer.singleShot(0, self.focus_barcode_input)
            return

        if self._cart:
            reply = QMessageBox.question(
                self,
                "Keranjang Aktif Masih Terisi",
                "Keranjang saat ini masih berisi barang. Tahan dulu atau kosongkan?\n"
                "Klik 'Yes' untuk mengganti keranjang saat ini dengan nota tertahan yang dipilih.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                QTimer.singleShot(0, self.focus_barcode_input)
                return

        dialog = HeldCartsDialog(parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.recalled_hold is not None:
            self._restore_held_cart(dialog.recalled_hold)
        else:
            self._update_hold_badge()
        QTimer.singleShot(0, self.focus_barcode_input)

    def _handle_open_return_dialog(self) -> None:
        dialog = FindTransactionForReturnDialog(current_user=self.current_user, parent=self)
        dialog.exec()
        if dialog.changed:
            self.refresh_data()
            self.return_completed.emit()
        QTimer.singleShot(0, self.focus_barcode_input)


