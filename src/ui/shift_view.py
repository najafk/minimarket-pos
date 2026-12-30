"""Tampilan Manajemen Shift Kasir, Kas Operasional (Masuk/Keluar/Setor), & Tutup Laci (v1.5.2)."""

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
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
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from src.models import shift_repo
from src.ui.styles import (
    COLOR_STOCK_LOW_BG,
    COLOR_STOCK_LOW_FG,
    COLOR_STOCK_OK_BG,
    COLOR_STOCK_OK_FG,
    COLOR_STOCK_OUT_BG,
    COLOR_STOCK_OUT_FG,
    format_rupiah,
)
from src.ui.widgets import FlexDoubleSpinBox


class ShiftView(QWidget):
    """Halaman Buka Shift, Kas Masuk/Keluar/Setor, Tutup Kasir (Rekonsiliasi Laci), & Riwayat Shift."""

    shift_changed = Signal()
    print_shift_requested = Signal(dict, str)

    def __init__(self, current_user: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.current_user = current_user
        self._active_summary: Optional[dict] = None
        self._history_rows: list[dict] = []
        self._build_ui()
        self.refresh_data()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        # === Header ===
        header_row = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel("Shift Kasir & Tutup Laci (X/Z Report)")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            "Catat modal awal laci saat mulai jaga, kas keluar/masuk operasional, "
            "hitung selisih uang fisik saat tutup kasir, dan cetak struk X/Z Report."
        )
        subtitle.setObjectName("MutedLabel")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        header_row.addLayout(title_box, 1)

        self.refresh_btn = QPushButton("Refresh Data")
        self.refresh_btn.clicked.connect(self.refresh_data)
        header_row.addWidget(self.refresh_btn)
        layout.addLayout(header_row)

        # === Tab Shift Aktif & Riwayat Shift ===
        self.tabs = QTabWidget()

        # Tab 1: Shift Aktif / Buka Shift
        active_tab = QWidget()
        active_layout = QVBoxLayout(active_tab)
        active_layout.setContentsMargins(10, 10, 10, 10)
        active_layout.setSpacing(10)

        self.shift_stack = QStackedWidget()
        self.shift_stack.addWidget(self._build_open_shift_page())
        self.shift_stack.addWidget(self._build_active_shift_page())
        active_layout.addWidget(self.shift_stack, 1)

        # Tab 2: Riwayat Shift
        history_tab = QWidget()
        history_layout = QVBoxLayout(history_tab)
        history_layout.setContentsMargins(10, 10, 10, 10)
        history_layout.setSpacing(8)

        hist_bar = QHBoxLayout()
        hist_hint = QLabel("Pilih salah satu shift untuk mencetak ulang X-Report / Z-Report.")
        hist_hint.setObjectName("MutedLabel")
        self.reprint_shift_btn = QPushButton("Cetak Ulang Laporan Shift")
        self.reprint_shift_btn.setObjectName("PrimaryButton")
        self.reprint_shift_btn.clicked.connect(self._handle_reprint_history_shift)
        hist_bar.addWidget(hist_hint, 1)
        hist_bar.addWidget(self.reprint_shift_btn)
        history_layout.addLayout(hist_bar)

        self.history_table = QTableWidget(0, 9)
        self.history_table.setHorizontalHeaderLabels(
            [
                "Kode Shift",
                "Kasir",
                "Buka",
                "Tutup",
                "Modal Awal",
                "Ekspektasi",
                "Uang Fisik",
                "Selisih",
                "Status",
            ]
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
            1, QHeaderView.ResizeMode.Stretch
        )
        for col, w in (
            (0, 125),
            (2, 132),
            (3, 132),
            (4, 98),
            (5, 105),
            (6, 105),
            (7, 105),
            (8, 75),
        ):
            self.history_table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.Interactive
            )
            self.history_table.setColumnWidth(col, w)
        history_layout.addWidget(self.history_table, 1)

        self.tabs.addTab(active_tab, "Shift Aktif & Tutup Laci")
        self.tabs.addTab(history_tab, "Riwayat Shift (0)")
        layout.addWidget(self.tabs, 1)

    def _build_open_shift_page(self) -> QWidget:
        page = QWidget()
        vbox = QVBoxLayout(page)
        vbox.setContentsMargins(0, 8, 0, 8)
        vbox.setSpacing(12)

        card = QGroupBox("Buka Shift Kasir Baru")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(16, 14, 16, 14)
        card_layout.setSpacing(10)

        desc = QLabel(
            "Belum ada shift kasir yang aktif saat ini. Masukkan jumlah uang receh / modal awal "
            "di dalam laci kasir sebelum mulai bertransaksi agar penghitungan tutup kasir otomatis akurat."
        )
        desc.setObjectName("MutedLabel")
        desc.setWordWrap(True)
        card_layout.addWidget(desc)

        form = QFormLayout()
        form.setSpacing(10)

        self.open_operator_lbl = QLabel(
            f"{self.current_user.get('nama', '-')} ({str(self.current_user.get('role', '')).upper()})"
        )
        self.open_operator_lbl.setStyleSheet("font-weight: 700;")

        self.modal_awal_spin = FlexDoubleSpinBox()
        self.modal_awal_spin.setRange(0.0, 1_000_000_000.0)
        self.modal_awal_spin.setDecimals(0)
        self.modal_awal_spin.setSingleStep(50000.0)
        self.modal_awal_spin.setPrefix("Rp ")
        self.modal_awal_spin.setGroupSeparatorShown(True)
        self.modal_awal_spin.setMinimumHeight(36)
        self.modal_awal_spin.setValue(0.0)

        self.open_note_input = QLineEdit()
        self.open_note_input.setPlaceholderText("Contoh: Shift Pagi / Shift Sore (opsional)")

        form.addRow("Kasir / Operator:", self.open_operator_lbl)
        form.addRow("Modal Awal Laci (Rp) *:", self.modal_awal_spin)
        form.addRow("Catatan Shift:", self.open_note_input)
        card_layout.addLayout(form)

        btn_row = QHBoxLayout()
        self.open_shift_btn = QPushButton("Buka Shift Kasir Sekarang")
        self.open_shift_btn.setObjectName("SuccessButton")
        self.open_shift_btn.setMinimumHeight(40)
        self.open_shift_btn.setMinimumWidth(220)
        self.open_shift_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_shift_btn.clicked.connect(self._handle_open_shift)
        btn_row.addWidget(self.open_shift_btn)
        btn_row.addStretch(1)
        card_layout.addLayout(btn_row)

        vbox.addWidget(card)
        vbox.addStretch(1)
        return page

    def _create_kpi_card(
        self, grid: QGridLayout, col: int, title: str, accent: str
    ) -> tuple[QLabel, QLabel]:
        card = QFrame()
        card.setObjectName("Card")
        card.setStyleSheet(
            f"QFrame#Card {{ background-color: #FFFFFF; border: 1px solid #CBD5E1; "
            f"border-left: 4px solid {accent}; border-radius: 5px; }}"
        )
        vbox = QVBoxLayout(card)
        vbox.setContentsMargins(10, 8, 10, 8)
        vbox.setSpacing(3)

        t_lbl = QLabel(title)
        t_lbl.setStyleSheet("font-size: 11px; font-weight: 800; color: #475569;")
        v_lbl = QLabel("Rp 0")
        v_lbl.setStyleSheet("font-size: 17px; font-weight: 800; color: #0F172A;")
        s_lbl = QLabel("")
        s_lbl.setStyleSheet("font-size: 11px; color: #64748B;")
        vbox.addWidget(t_lbl)
        vbox.addWidget(v_lbl)
        vbox.addWidget(s_lbl)
        grid.addWidget(card, 0, col)
        return v_lbl, s_lbl

    def _build_active_shift_page(self) -> QWidget:
        page = QWidget()
        vbox = QVBoxLayout(page)
        vbox.setContentsMargins(0, 0, 0, 0)
        vbox.setSpacing(10)

        # Banner Info Shift Aktif
        self.active_banner = QLabel("")
        self.active_banner.setStyleSheet(
            f"background-color: {COLOR_STOCK_OK_BG}; color: {COLOR_STOCK_OK_FG}; "
            "border: 1px solid #86EFAC; border-radius: 5px; padding: 8px 12px; font-weight: 700;"
        )
        self.active_banner.setWordWrap(True)
        vbox.addWidget(self.active_banner)

        # 4 Kartu KPI Live
        kpi_grid = QGridLayout()
        kpi_grid.setSpacing(8)
        self.kpi_ekspektasi = self._create_kpi_card(kpi_grid, 0, "EKSPEKTASI UANG LACI", "#1D4ED8")
        self.kpi_tunai = self._create_kpi_card(kpi_grid, 1, "TUNAI + BAYAR BON", "#15803D")
        self.kpi_qris_bon = self._create_kpi_card(kpi_grid, 2, "QRIS & BON BARU", "#0D9488")
        self.kpi_keluar = self._create_kpi_card(kpi_grid, 3, "KAS KELUAR & REFUND", "#DC2626")
        vbox.addLayout(kpi_grid)

        # Dua Kolom Bawah: Kiri = Kas Operasional, Kanan = Tutup Shift & Rekonsiliasi
        cols = QHBoxLayout()
        cols.setSpacing(10)

        # Kiri: Kas Masuk / Keluar / Setor
        cash_group = QGroupBox("Catat Kas Operasional Laci (Di Luar Penjualan)")
        cash_layout = QVBoxLayout(cash_group)
        cash_layout.setSpacing(8)

        cash_form = QFormLayout()
        cash_form.setSpacing(6)
        self.cash_tipe_combo = QComboBox()
        self.cash_tipe_combo.addItem("Kas Keluar (Plastik / Operasional)", "keluar")
        self.cash_tipe_combo.addItem("Setor Tunai ke Pemilik / Brankas", "setor")
        self.cash_tipe_combo.addItem("Kas Masuk (Tambah Uang Receh)", "masuk")

        self.cash_amount_spin = FlexDoubleSpinBox()
        self.cash_amount_spin.setRange(0.0, 1_000_000_000.0)
        self.cash_amount_spin.setDecimals(0)
        self.cash_amount_spin.setSingleStep(5000.0)
        self.cash_amount_spin.setPrefix("Rp ")
        self.cash_amount_spin.setGroupSeparatorShown(True)

        self.cash_desc_input = QLineEdit()
        self.cash_desc_input.setPlaceholderText("Contoh: Beli kresek / Setor ke pemilik")

        self.add_cash_btn = QPushButton("+ Simpan Mutasi Kas")
        self.add_cash_btn.setObjectName("PrimaryButton")
        self.add_cash_btn.clicked.connect(self._handle_add_cash_movement)

        cash_form.addRow("Jenis:", self.cash_tipe_combo)
        cash_form.addRow("Nominal:", self.cash_amount_spin)
        cash_form.addRow("Keterangan *:", self.cash_desc_input)
        cash_form.addRow("", self.add_cash_btn)
        cash_layout.addLayout(cash_form)

        self.movements_table = QTableWidget(0, 4)
        self.movements_table.setHorizontalHeaderLabels(
            ["Waktu", "Jenis", "Nominal", "Keterangan"]
        )
        self.movements_table.setAlternatingRowColors(True)
        self.movements_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.movements_table.verticalHeader().setVisible(False)
        self.movements_table.verticalHeader().setDefaultSectionSize(28)
        self.movements_table.horizontalHeader().setSectionResizeMode(
            3, QHeaderView.ResizeMode.Stretch
        )
        for col, w in ((0, 125), (1, 68), (2, 98)):
            self.movements_table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.Interactive
            )
            self.movements_table.setColumnWidth(col, w)
        cash_layout.addWidget(self.movements_table, 1)
        cols.addWidget(cash_group, 1)

        # Kanan: Tutup Shift & Rekonsiliasi Laci
        close_group = QGroupBox("Tutup Shift && Rekonsiliasi Uang Laci")
        close_layout = QVBoxLayout(close_group)
        close_layout.setSpacing(8)

        self.breakdown_label = QLabel("")
        self.breakdown_label.setStyleSheet(
            "background-color: #F8FAFC; border: 1px solid #CBD5E1; border-radius: 5px; "
            "padding: 8px 10px; font-family: 'Consolas', monospace; font-size: 12px;"
        )
        self.breakdown_label.setWordWrap(True)
        close_layout.addWidget(self.breakdown_label)

        close_form = QFormLayout()
        close_form.setSpacing(8)

        fisik_row = QHBoxLayout()
        self.fisik_spin = FlexDoubleSpinBox()
        self.fisik_spin.setRange(0.0, 1_000_000_000.0)
        self.fisik_spin.setDecimals(0)
        self.fisik_spin.setSingleStep(10000.0)
        self.fisik_spin.setPrefix("Rp ")
        self.fisik_spin.setGroupSeparatorShown(True)
        self.fisik_spin.setMinimumHeight(36)
        fisik_font = QFont()
        fisik_font.setPointSize(12)
        fisik_font.setBold(True)
        self.fisik_spin.setFont(fisik_font)
        self.fisik_spin.valueChanged.connect(self._update_selisih_preview)

        self.match_expected_btn = QPushButton("Pas")
        self.match_expected_btn.setToolTip("Isi otomatis sama dengan Ekspektasi Laci")
        self.match_expected_btn.clicked.connect(self._fill_expected_cash)
        fisik_row.addWidget(self.fisik_spin, 1)
        fisik_row.addWidget(self.match_expected_btn)

        self.close_note_input = QLineEdit()
        self.close_note_input.setPlaceholderText("Catatan tutup shift (opsional)...")

        close_form.addRow("Uang Fisik di Laci *:", fisik_row)
        close_form.addRow("Catatan Tutup:", self.close_note_input)
        close_layout.addLayout(close_form)

        self.selisih_box = QLabel("SELISIH LACI: Rp 0 (KLOP)")
        self.selisih_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.selisih_box.setMinimumHeight(40)
        close_layout.addWidget(self.selisih_box)

        action_row = QHBoxLayout()
        self.x_report_btn = QPushButton("Cetak X-Report (Sementara)")
        self.x_report_btn.clicked.connect(self._handle_print_x_report)

        self.close_shift_btn = QPushButton("Tutup Shift && Cetak Z-Report")
        self.close_shift_btn.setObjectName("DangerButton")
        self.close_shift_btn.setMinimumHeight(38)
        self.close_shift_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_shift_btn.clicked.connect(self._handle_close_shift)

        action_row.addWidget(self.x_report_btn)
        action_row.addWidget(self.close_shift_btn, 1)
        close_layout.addLayout(action_row)
        close_layout.addStretch(1)

        cols.addWidget(close_group, 1)
        vbox.addLayout(cols, 1)
        return page

    def refresh_data(self) -> None:
        """Memuat ulang status shift aktif, kas operasional, dan riwayat shift."""
        active = shift_repo.get_active_shift()
        if active is None:
            self._active_summary = None
            self.shift_stack.setCurrentIndex(0)
        else:
            summary = shift_repo.calculate_shift_summary(int(active["id"]))
            self._active_summary = summary
            self.shift_stack.setCurrentIndex(1)
            self._populate_active_shift(summary)
            self._load_movements_table(int(active["id"]))

        self._load_history_table()

    def _populate_active_shift(self, s: dict) -> None:
        self.active_banner.setText(
            f"SHIFT AKTIF: {s['kode_shift']}   •   Kasir: {s.get('kasir_nama', '-')}   •   "
            f"Buka: {s['opened_at']}   •   Modal Awal: {format_rupiah(s['modal_awal'])}"
        )

        self.kpi_ekspektasi[0].setText(format_rupiah(s["ekspektasi_tunai"]))
        self.kpi_ekspektasi[1].setText(f"{s['jumlah_transaksi']} nota valid ({s.get('jumlah_void', 0)} void)")

        tunai_plus_bon = float(s["total_tunai_sistem"]) + float(s["total_bayar_bon_tunai"])
        self.kpi_tunai[0].setText(format_rupiah(tunai_plus_bon))
        self.kpi_tunai[1].setText(
            f"Jual Tunai: {format_rupiah(s['total_tunai_sistem'])} | Bayar Bon: {format_rupiah(s['total_bayar_bon_tunai'])}"
        )

        self.kpi_qris_bon[0].setText(format_rupiah(s["total_qris_sistem"]))
        self.kpi_qris_bon[1].setText(f"Piutang/Bon Baru: {format_rupiah(s['total_bon_sistem'])}")

        total_out = float(s["total_kas_keluar"]) + float(s["total_refund_tunai"])
        self.kpi_keluar[0].setText(format_rupiah(total_out))
        self.kpi_keluar[1].setText(
            f"Kas Keluar: {format_rupiah(s['total_kas_keluar'])} | Refund: {format_rupiah(s['total_refund_tunai'])}"
        )

        self.breakdown_label.setText(
            f"Modal Awal Laci     : {format_rupiah(s['modal_awal'])}\n"
            f"+ Penjualan Tunai/DP: {format_rupiah(s['total_tunai_sistem'])}\n"
            f"+ Pelunasan Bon     : {format_rupiah(s['total_bayar_bon_tunai'])}\n"
            f"+ Kas Masuk         : {format_rupiah(s['total_kas_masuk'])}\n"
            f"- Kas Keluar/Setor  : {format_rupiah(s['total_kas_keluar'])}\n"
            f"- Refund Retur/Void : {format_rupiah(s['total_refund_tunai'])}\n"
            f"-----------------------------------\n"
            f"EKSPEKTASI LACI     : {format_rupiah(s['ekspektasi_tunai'])}"
        )
        self._update_selisih_preview()

    def _fill_expected_cash(self) -> None:
        if self._active_summary is not None:
            self.fisik_spin.setValue(max(0.0, float(self._active_summary["ekspektasi_tunai"])))

    def _update_selisih_preview(self) -> None:
        if self._active_summary is None:
            return
        ekspektasi = round(float(self._active_summary["ekspektasi_tunai"]), 2)
        fisik = round(float(self.fisik_spin.value()), 2)
        selisih = round(fisik - ekspektasi, 2)
        if selisih == 0:
            self.selisih_box.setText("SELISIH LACI: Rp 0 (KLOP)")
            self.selisih_box.setStyleSheet(
                f"background-color: {COLOR_STOCK_OK_BG}; color: {COLOR_STOCK_OK_FG}; "
                "border: 1px solid #86EFAC; border-radius: 5px; font-size: 14px; font-weight: 800;"
            )
        elif selisih > 0:
            self.selisih_box.setText(f"SELISIH LACI: +{format_rupiah(selisih)} (LEBIH)")
            self.selisih_box.setStyleSheet(
                f"background-color: {COLOR_STOCK_LOW_BG}; color: {COLOR_STOCK_LOW_FG}; "
                "border: 1px solid #FCD34D; border-radius: 5px; font-size: 14px; font-weight: 800;"
            )
        else:
            self.selisih_box.setText(f"SELISIH LACI: -{format_rupiah(abs(selisih))} (KURANG)")
            self.selisih_box.setStyleSheet(
                f"background-color: {COLOR_STOCK_OUT_BG}; color: {COLOR_STOCK_OUT_FG}; "
                "border: 1px solid #FCA5A5; border-radius: 5px; font-size: 14px; font-weight: 800;"
            )

    def _load_movements_table(self, shift_id: int) -> None:
        rows = shift_repo.list_cash_movements(shift_id)
        self.movements_table.setUpdatesEnabled(False)
        try:
            self.movements_table.setRowCount(len(rows))
            for idx, mv in enumerate(rows):
                tipe = str(mv["tipe"]).upper()
                prefix = "+" if mv["tipe"] == "masuk" else "-"
                vals = (
                    mv["created_at"],
                    tipe,
                    f"{prefix}{format_rupiah(mv['jumlah'])}",
                    mv["keterangan"],
                )
                for c_idx, txt in enumerate(vals):
                    item = QTableWidgetItem(txt)
                    if c_idx == 1:
                        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    elif c_idx == 2:
                        item.setTextAlignment(
                            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                        )
                    self.movements_table.setItem(idx, c_idx, item)
        finally:
            self.movements_table.setUpdatesEnabled(True)

    def _load_history_table(self) -> None:
        rows = shift_repo.list_shifts(limit=100)
        self._history_rows = rows
        self.tabs.setTabText(1, f"Riwayat Shift ({len(rows)})")

        bold_font = QFont()
        bold_font.setBold(True)
        bg_ok, fg_ok = QColor(COLOR_STOCK_OK_BG), QColor(COLOR_STOCK_OK_FG)
        bg_low, fg_low = QColor(COLOR_STOCK_LOW_BG), QColor(COLOR_STOCK_LOW_FG)
        bg_out, fg_out = QColor(COLOR_STOCK_OUT_BG), QColor(COLOR_STOCK_OUT_FG)

        self.history_table.setUpdatesEnabled(False)
        try:
            self.history_table.setRowCount(len(rows))
            for idx, sh in enumerate(rows):
                is_closed = str(sh["status"]) == "closed"
                selisih = sh.get("selisih")
                if is_closed and selisih is not None:
                    sel_val = float(selisih)
                    sel_text = (
                        "Rp 0 (KLOP)"
                        if sel_val == 0
                        else (f"+{format_rupiah(sel_val)}" if sel_val > 0 else f"-{format_rupiah(abs(sel_val))}")
                    )
                else:
                    sel_val = None
                    sel_text = "-"

                fisik_text = (
                    format_rupiah(sh["uang_fisik_akhir"])
                    if sh.get("uang_fisik_akhir") is not None
                    else "-"
                )
                vals = (
                    sh["kode_shift"],
                    sh.get("kasir_nama") or "-",
                    sh["opened_at"],
                    sh.get("closed_at") or "(Aktif)",
                    format_rupiah(sh["modal_awal"]),
                    format_rupiah(sh["ekspektasi_tunai"]),
                    fisik_text,
                    sel_text,
                    "TUTUP" if is_closed else "AKTIF",
                )
                for c_idx, txt in enumerate(vals):
                    item = QTableWidgetItem(txt)
                    if c_idx in (4, 5, 6, 7):
                        item.setTextAlignment(
                            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                        )
                    elif c_idx == 8:
                        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                        item.setFont(bold_font)
                    if c_idx == 7 and sel_val is not None:
                        item.setFont(bold_font)
                        if sel_val == 0:
                            item.setBackground(bg_ok)
                            item.setForeground(fg_ok)
                        elif sel_val > 0:
                            item.setBackground(bg_low)
                            item.setForeground(fg_low)
                        else:
                            item.setBackground(bg_out)
                            item.setForeground(fg_out)
                    self.history_table.setItem(idx, c_idx, item)
        finally:
            self.history_table.setUpdatesEnabled(True)

    def _handle_open_shift(self) -> None:
        self.modal_awal_spin.interpretText()
        modal = float(self.modal_awal_spin.value())
        catatan = self.open_note_input.text().strip()
        try:
            opened = shift_repo.open_shift(
                user_id=int(self.current_user["id"]),
                modal_awal=modal,
                catatan=catatan,
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Validasi Buka Shift", str(exc))
            return
        except Exception as exc:  # pragma: no cover
            QMessageBox.critical(self, "Kesalahan Database", str(exc))
            return

        self.modal_awal_spin.setValue(0.0)
        self.open_note_input.clear()
        self.fisik_spin.setValue(float(opened["ekspektasi_tunai"]))
        self.refresh_data()
        self.shift_changed.emit()
        QMessageBox.information(
            self,
            "Shift Kasir Dibuka",
            f"Shift {opened['kode_shift']} berhasil dibuka dengan modal awal {format_rupiah(opened['modal_awal'])}.",
        )

    def _handle_add_cash_movement(self) -> None:
        if self._active_summary is None:
            return
        self.cash_amount_spin.interpretText()
        tipe = str(self.cash_tipe_combo.currentData())
        jumlah = float(self.cash_amount_spin.value())
        ket = self.cash_desc_input.text().strip()
        try:
            shift_repo.add_cash_movement(
                shift_id=int(self._active_summary["id"]),
                tipe=tipe,
                jumlah=jumlah,
                keterangan=ket,
                user_id=int(self.current_user["id"]),
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Validasi Mutasi Kas", str(exc))
            return
        except Exception as exc:  # pragma: no cover
            QMessageBox.critical(self, "Kesalahan Database", str(exc))
            return

        self.cash_amount_spin.setValue(0.0)
        self.cash_desc_input.clear()
        self.refresh_data()

    def _handle_print_x_report(self) -> None:
        if self._active_summary is None:
            return
        fresh = shift_repo.calculate_shift_summary(int(self._active_summary["id"]))
        self.print_shift_requested.emit(fresh, "X-REPORT (SHIFT AKTIF)")

    def _handle_close_shift(self) -> None:
        if self._active_summary is None:
            return
        self.fisik_spin.interpretText()
        fisik = round(float(self.fisik_spin.value()), 2)
        ekspektasi = round(float(self._active_summary["ekspektasi_tunai"]), 2)
        selisih = round(fisik - ekspektasi, 2)
        status_sel = "KLOP" if selisih == 0 else ("LEBIH" if selisih > 0 else "KURANG")

        reply = QMessageBox.question(
            self,
            "Konfirmasi Tutup Shift",
            (
                f"Tutup shift {self._active_summary['kode_shift']} sekarang?\n\n"
                f"Ekspektasi Laci: {format_rupiah(ekspektasi)}\n"
                f"Uang Fisik Akhir: {format_rupiah(fisik)}\n"
                f"Selisih: {format_rupiah(selisih)} ({status_sel})"
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        try:
            closed = shift_repo.close_shift(
                shift_id=int(self._active_summary["id"]),
                uang_fisik_akhir=fisik,
                catatan=self.close_note_input.text().strip(),
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Gagal Menutup Shift", str(exc))
            return
        except Exception as exc:  # pragma: no cover
            QMessageBox.critical(self, "Kesalahan Database", str(exc))
            return

        self.close_note_input.clear()
        self.refresh_data()
        self.shift_changed.emit()
        self.print_shift_requested.emit(closed, "Z-REPORT (TUTUP SHIFT)")

    def _handle_reprint_history_shift(self) -> None:
        row = self.history_table.currentRow()
        if not (0 <= row < len(self._history_rows)):
            QMessageBox.information(
                self,
                "Pilih Shift",
                "Pilih salah satu shift pada tabel Riwayat Shift terlebih dahulu.",
            )
            return
        sh = self._history_rows[row]
        full = shift_repo.calculate_shift_summary(int(sh["id"]))
        rep_type = (
            "Z-REPORT (CETAK ULANG)"
            if str(full["status"]) == "closed"
            else "X-REPORT (SHIFT AKTIF)"
        )
        self.print_shift_requested.emit(full, rep_type)
