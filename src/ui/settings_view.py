"""Halaman Pengaturan (Khusus Admin): Profil Toko, Printer Thermal, & Kelola Akun Pengguna."""

from datetime import datetime
import sqlite3
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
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
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from src.models import audit_repo, user_repo
from src.services import backup_service, config_service, printer_service
from src.ui.widgets import FlexDoubleSpinBox


class AddUserDialog(QDialog):
    """Dialog tambah akun pengguna baru (Kasir atau Admin)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Tambah Akun Pengguna Baru")
        self.setMinimumWidth(420)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        form = QFormLayout()
        form.setSpacing(8)

        self.nama_input = QLineEdit()
        self.nama_input.setPlaceholderText("Contoh: Kasir Shift Pagi / Rina")

        self.username_input = QLineEdit()
        self.username_input.setPlaceholderText("Username login tanpa spasi (mis. kasir1)")

        self.role_combo = QComboBox()
        self.role_combo.addItem("Kasir (Operasional Penjualan & Piutang)", "kasir")
        self.role_combo.addItem("Admin / Pemilik (Akses Penuh)", "admin")

        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("Minimal 4 karakter")
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)

        self.confirm_input = QLineEdit()
        self.confirm_input.setPlaceholderText("Ketik ulang password")
        self.confirm_input.setEchoMode(QLineEdit.EchoMode.Password)

        form.addRow("Nama Lengkap *:", self.nama_input)
        form.addRow("Username *:", self.username_input)
        form.addRow("Peran (Role) *:", self.role_combo)
        form.addRow("Password *:", self.password_input)
        form.addRow("Ulangi Password *:", self.confirm_input)
        layout.addLayout(form)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel_btn = QPushButton("Batal")
        cancel_btn.setAutoDefault(False)
        cancel_btn.clicked.connect(self.reject)

        save_btn = QPushButton("Simpan Akun")
        save_btn.setObjectName("PrimaryButton")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self._handle_save)

        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(save_btn)
        layout.addLayout(btn_row)

        self.nama_input.setFocus()

    def _handle_save(self) -> None:
        nama = self.nama_input.text().strip()
        username = self.username_input.text().strip()
        role = str(self.role_combo.currentData())
        password = self.password_input.text()
        confirm = self.confirm_input.text()

        if not nama:
            QMessageBox.warning(self, "Validasi", "Nama lengkap wajib diisi.")
            return
        if not username or " " in username:
            QMessageBox.warning(
                self, "Validasi", "Username wajib diisi tanpa spasi."
            )
            return
        if len(password) < 4:
            QMessageBox.warning(self, "Validasi", "Password minimal 4 karakter.")
            return
        if password != confirm:
            QMessageBox.warning(self, "Validasi", "Konfirmasi password tidak cocok.")
            return

        try:
            user_repo.create_user(
                nama=nama,
                username=username,
                plain_password=password,
                role=role,
            )
        except sqlite3.IntegrityError:
            QMessageBox.warning(self, "Duplikat", f"Username '{username}' sudah dipakai.")
            return
        except ValueError as exc:
            QMessageBox.warning(self, "Validasi", str(exc))
            return

        self.accept()


class SettingsView(QWidget):
    """Halaman Pengaturan Admin: Profil Toko, Printer Thermal & Laci Kasir, dan Kelola Akun."""

    config_updated = Signal(dict)

    def __init__(
        self,
        current_user: dict,
        config: dict,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.current_user = current_user
        self._config = dict(config)
        self._users_rows: list[dict] = []
        self._build_ui()
        self.refresh_data()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)

        title = QLabel("Pengaturan Toko, Printer, Laci Kasir & Akun")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            "Ubah identitas toko pada struk, atur printer thermal + laci kasir (RJ11), "
            "dan kelola akun kasir langsung dari aplikasi."
        )
        subtitle.setObjectName("MutedLabel")
        layout.addWidget(title)
        layout.addWidget(subtitle)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_store_tab(), "1. Profil Toko && Struk")
        self.tabs.addTab(self._build_printer_tab(), "2. Printer Thermal && Laci Kasir")
        self.tabs.addTab(self._build_users_tab(), "3. Kelola Akun (Admin && Kasir)")
        layout.addWidget(self.tabs, 1)

    def _build_store_tab(self) -> QWidget:
        tab = QWidget()
        vbox = QVBoxLayout(tab)
        vbox.setContentsMargins(14, 14, 14, 14)
        vbox.setSpacing(12)

        group = QGroupBox("Identitas Toko (Dicetak pada Header && Footer Struk)")
        form = QFormLayout(group)
        form.setSpacing(10)

        self.store_name_input = QLineEdit()
        self.store_address_input = QLineEdit()
        self.store_phone_input = QLineEdit()
        self.store_footer_input = QTextEdit()
        self.store_footer_input.setMaximumHeight(80)
        self.store_footer_input.setPlaceholderText(
            "Contoh: Terima kasih atas kunjungan Anda!"
        )

        form.addRow("Nama Toko *:", self.store_name_input)
        form.addRow("Alamat Toko:", self.store_address_input)
        form.addRow("No. Telepon:", self.store_phone_input)
        form.addRow("Catatan Kaki Struk:", self.store_footer_input)
        vbox.addWidget(group)

        btn_row = QHBoxLayout()
        save_btn = QPushButton("Simpan Pengaturan Toko")
        save_btn.setObjectName("PrimaryButton")
        save_btn.setMinimumHeight(36)
        save_btn.clicked.connect(self._handle_save_config)
        btn_row.addWidget(save_btn)
        btn_row.addStretch(1)
        vbox.addLayout(btn_row)
        vbox.addStretch(1)
        return tab

    def _build_printer_tab(self) -> QWidget:
        outer = QWidget()
        outer_layout = QVBoxLayout(outer)
        outer_layout.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        tab = QWidget()
        vbox = QVBoxLayout(tab)
        vbox.setContentsMargins(14, 12, 14, 12)
        vbox.setSpacing(10)

        # === 1. Koneksi Printer Thermal ===
        printer_group = QGroupBox("Koneksi Printer Thermal (58mm / 80mm)")
        p_form = QFormLayout(printer_group)
        p_form.setSpacing(8)

        self.mode_combo = QComboBox()
        self.mode_combo.addItem(
            "Simulasi File Struk (Simpan ke folder data/receipts/)", "simulate"
        )
        self.mode_combo.addItem(
            "Printer Windows — Pilih Nama Printer (Direkomendasikan, tanpa VID/PID)",
            "windows",
        )
        self.mode_combo.addItem(
            "Printer Thermal USB Langsung (python-escpos via VID/PID)", "usb"
        )
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)

        win_printer_row = QHBoxLayout()
        win_printer_row.setSpacing(6)
        self.win_printer_combo = QComboBox()
        self.win_printer_combo.setEditable(True)
        self.win_printer_combo.lineEdit().setPlaceholderText(
            "Pilih atau ketik nama printer Windows (mis. POS-58 / XP-58 / EPSON TM-T82)"
        )
        self.detect_printer_btn = QPushButton("Muat Printer Windows")
        self.detect_printer_btn.clicked.connect(self._load_windows_printers)
        win_printer_row.addWidget(self.win_printer_combo, 1)
        win_printer_row.addWidget(self.detect_printer_btn)

        self.paper_combo = QComboBox()
        self.paper_combo.addItem("58 mm (32 karakter/baris)", 58)
        self.paper_combo.addItem("80 mm (48 karakter/baris)", 80)

        usb_row = QHBoxLayout()
        usb_row.setSpacing(8)
        self.vid_input = QLineEdit()
        self.vid_input.setPlaceholderText("VID hex, mis. 0x0416")
        self.pid_input = QLineEdit()
        self.pid_input.setPlaceholderText("PID hex, mis. 0x5011")
        usb_row.addWidget(QLabel("VID:"))
        usb_row.addWidget(self.vid_input, 1)
        usb_row.addWidget(QLabel("PID:"))
        usb_row.addWidget(self.pid_input, 1)

        p_form.addRow("Mode Koneksi:", self.mode_combo)
        p_form.addRow("Printer Windows:", win_printer_row)
        p_form.addRow("Lebar Kertas:", self.paper_combo)
        p_form.addRow("USB VID / PID:", usb_row)
        vbox.addWidget(printer_group)

        # === 2. Pengaturan Laci Kasir (Cash Drawer RJ11) & Suara QRIS ===
        drawer_group = QGroupBox("Laci Kasir (Cash Drawer RJ11) && Notifikasi Suara")
        d_form = QFormLayout(drawer_group)
        d_form.setSpacing(8)

        self.drawer_mode_combo = QComboBox()
        self.drawer_mode_combo.addItem(
            "Print Struk + Buka Laci Kasir (Jika Printer & Laci Terhubung RJ11)",
            "print_and_drawer",
        )
        self.drawer_mode_combo.addItem(
            "Hanya Cetak Struk (Tanpa Buka Laci Kasir)",
            "print_only",
        )
        self.drawer_mode_combo.addItem(
            "Hanya Buka Laci Kasir (Tanpa Cetak Struk)",
            "drawer_only",
        )
        self.drawer_mode_combo.currentIndexChanged.connect(self._on_drawer_mode_changed)

        drawer_hint = QLabel(
            "Jika laci kasir terhubung ke port RJ11 di belakang printer thermal, "
            "cukup pilih 'Print Struk + Buka Laci Kasir' — 1 pengaturan otomatis mencetak "
            "struk sekaligus membuka laci kasir (atau tekan [F10] di layar Kasir untuk buka manual)."
        )
        drawer_hint.setObjectName("MutedLabel")
        drawer_hint.setWordWrap(True)

        self.drawer_pin_combo = QComboBox()
        self.drawer_pin_combo.addItem(
            "Pin 2 — Standar (Xprinter, Epson, Panda, VSC, Eppos, Iware)", 2
        )
        self.drawer_pin_combo.addItem("Pin 5 — Alternatif", 5)

        self.drawer_trigger_combo = QComboBox()
        self.drawer_trigger_combo.addItem(
            "Otomatis saat Tunai & Bon ber-DP (QRIS tidak buka laci)", "cash_only"
        )
        self.drawer_trigger_combo.addItem(
            "Otomatis untuk Semua Transaksi (Tunai, QRIS, Bon)", "all"
        )

        self.qris_sound_cb = QCheckBox(
            "Aktifkan notifikasi suara ding-dong & terbilang otomatis saat QRIS masuk"
        )

        d_form.addRow("Aksi Saat Transaksi:", self.drawer_mode_combo)
        d_form.addRow("", drawer_hint)
        d_form.addRow("Pin Laci RJ11:", self.drawer_pin_combo)
        d_form.addRow("Pemicu Buka Laci:", self.drawer_trigger_combo)
        d_form.addRow("Suara QRIS:", self.qris_sound_cb)
        vbox.addWidget(drawer_group)

        # === 3. Tampilan, Tema & Mode Layar Sentuh (v1.6.0) ===
        ui_group = QGroupBox("Tampilan, Tema Aplikasi && Mode Layar Sentuh (v1.6.0)")
        ui_form = QFormLayout(ui_group)
        ui_form.setSpacing(8)
        self.theme_combo = QComboBox()
        self.theme_combo.addItem("Clean Retail (Terang Modern — Disarankan)", "clean_retail")
        self.theme_combo.addItem("Dark POS (Mode Gelap — Toko Malam / 24 Jam)", "dark_pos")
        self.theme_combo.addItem("Classic Retail Pro (Kotak-Kotak Kontras Tinggi)", "classic_pro")
        self.touch_mode_cb = QCheckBox(
            "Aktifkan Mode Layar Sentuh di Kasir (tombol besar + Numpad Virtual)"
        )
        ui_form.addRow("Tema Tampilan:", self.theme_combo)
        ui_form.addRow("Layar Sentuh:", self.touch_mode_cb)
        vbox.addWidget(ui_group)

        # === 4. Struk Berlogo, Rangkap Bon, & Poin Member (v1.5.7 & v1.5.9) ===
        extra_group = QGroupBox("Kustomisasi Struk Berlogo && Poin Member")
        ex_form = QFormLayout(extra_group)
        ex_form.setSpacing(8)

        logo_row = QHBoxLayout()
        self.logo_path_input = QLineEdit()
        self.logo_path_input.setPlaceholderText("Opsional: pilih file gambar logo toko (.png/.bmp)")
        btn_logo = QPushButton("Pilih Logo...")
        btn_logo.setFixedWidth(100)
        btn_logo.clicked.connect(self._handle_pick_logo)
        btn_clear_logo = QPushButton("Hapus")
        btn_clear_logo.setFixedWidth(65)
        btn_clear_logo.clicked.connect(self.logo_path_input.clear)
        logo_row.addWidget(self.logo_path_input, 1)
        logo_row.addWidget(btn_logo)
        logo_row.addWidget(btn_clear_logo)

        self.bon_copies_combo = QComboBox()
        self.bon_copies_combo.addItem("1 Rangkap (Standar)", 1)
        self.bon_copies_combo.addItem("2 Rangkap Khusus Transaksi Bon (Asli & Arsip Toko)", 2)

        self.poin_enabled_cb = QCheckBox("Aktifkan Poin Member otomatis untuk pelanggan terdaftar")
        poin_row = QHBoxLayout()
        self.poin_rp_spin = FlexDoubleSpinBox()
        self.poin_rp_spin.setRange(1000.0, 10_000_000.0)
        self.poin_rp_spin.setDecimals(0)
        self.poin_rp_spin.setPrefix("Rp ")
        self.poin_rp_spin.setGroupSeparatorShown(True)
        self.poin_val_spin = FlexDoubleSpinBox()
        self.poin_val_spin.setRange(1.0, 100_000.0)
        self.poin_val_spin.setDecimals(0)
        self.poin_val_spin.setPrefix("Rp ")
        self.poin_val_spin.setGroupSeparatorShown(True)
        poin_row.addWidget(QLabel("1 Poin tiap belanja:"))
        poin_row.addWidget(self.poin_rp_spin)
        poin_row.addWidget(QLabel("Nilai tukar 1 Poin:"))
        poin_row.addWidget(self.poin_val_spin)

        ex_form.addRow("Logo Struk:", logo_row)
        ex_form.addRow("Rangkap Struk Bon:", self.bon_copies_combo)
        ex_form.addRow("Poin Member:", self.poin_enabled_cb)
        ex_form.addRow("Aturan Poin:", poin_row)
        vbox.addWidget(extra_group)

        # === 5. Auto-Backup Terjadwal (v1.5.9) ===
        bk_group = QGroupBox("Auto-Backup Database Terjadwal")
        bk_form = QFormLayout(bk_group)
        bk_form.setSpacing(8)
        self.auto_backup_cb = QCheckBox("Jalankan backup SQLite otomatis saat aplikasi dibuka")

        bk_dir_row = QHBoxLayout()
        self.backup_dir_input = QLineEdit()
        self.backup_dir_input.setPlaceholderText("Kosongkan = folder data/backups (atau pilih Google Drive / Flashdisk)")
        btn_bk_dir = QPushButton("Pilih Folder...")
        btn_bk_dir.setFixedWidth(100)
        btn_bk_dir.clicked.connect(self._handle_pick_backup_dir)
        btn_bk_now = QPushButton("Backup Sekarang")
        btn_bk_now.setObjectName("SuccessButton")
        btn_bk_now.clicked.connect(self._handle_run_auto_backup_now)
        bk_dir_row.addWidget(self.backup_dir_input, 1)
        bk_dir_row.addWidget(btn_bk_dir)
        bk_dir_row.addWidget(btn_bk_now)

        self.backup_keep_spin = QSpinBox()
        self.backup_keep_spin.setRange(1, 365)
        self.backup_keep_spin.setSuffix(" file backup terakhir")

        bk_form.addRow("Status:", self.auto_backup_cb)
        bk_form.addRow("Folder Backup:", bk_dir_row)
        bk_form.addRow("Rotasi Otomatis:", self.backup_keep_spin)
        vbox.addWidget(bk_group)
        vbox.addStretch(1)

        scroll.setWidget(tab)
        outer_layout.addWidget(scroll, 1)

        # === 3. Tombol Simpan & Tes Perangkat (Selalu Terlihat di Bawah) ===
        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(14, 8, 14, 10)
        btn_row.setSpacing(8)
        save_btn = QPushButton("Simpan Pengaturan")
        save_btn.setObjectName("PrimaryButton")
        save_btn.setMinimumHeight(36)
        save_btn.clicked.connect(self._handle_save_config)

        test_combo_btn = QPushButton("Tes Print + Buka Laci")
        test_combo_btn.setObjectName("SuccessButton")
        test_combo_btn.setMinimumHeight(36)
        test_combo_btn.clicked.connect(self._handle_test_print)

        test_drawer_btn = QPushButton("Tes Buka Laci Saja")
        test_drawer_btn.setObjectName("WarningButton")
        test_drawer_btn.setMinimumHeight(36)
        test_drawer_btn.clicked.connect(self._handle_test_drawer)

        btn_row.addWidget(save_btn)
        btn_row.addWidget(test_combo_btn)
        btn_row.addWidget(test_drawer_btn)
        btn_row.addStretch(1)
        outer_layout.addLayout(btn_row)
        return outer

    def _build_users_tab(self) -> QWidget:
        tab = QWidget()
        vbox = QVBoxLayout(tab)
        vbox.setContentsMargins(14, 14, 14, 14)
        vbox.setSpacing(10)

        action_row = QHBoxLayout()
        add_btn = QPushButton("+ Tambah Akun Kasir / Admin")
        add_btn.setObjectName("PrimaryButton")
        add_btn.clicked.connect(self._handle_add_user)

        pwd_btn = QPushButton("Ganti Password Terpilih")
        pwd_btn.clicked.connect(self._handle_change_password)

        del_btn = QPushButton("Hapus Akun Terpilih")
        del_btn.setObjectName("DangerButton")
        del_btn.clicked.connect(self._handle_delete_user)

        action_row.addWidget(add_btn)
        action_row.addWidget(pwd_btn)
        action_row.addWidget(del_btn)
        action_row.addStretch(1)
        vbox.addLayout(action_row)

        self.users_table = QTableWidget(0, 4)
        self.users_table.setHorizontalHeaderLabels(
            ["Nama Lengkap", "Username", "Peran (Role)", "Dibuat Pada"]
        )
        self.users_table.setAlternatingRowColors(True)
        self.users_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.users_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.users_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.users_table.verticalHeader().setVisible(False)
        self.users_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )
        for col in (1, 2, 3):
            self.users_table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.ResizeToContents
            )
        vbox.addWidget(self.users_table, 1)
        return tab

    def _load_windows_printers(self, silent: bool = False) -> None:
        current_text = self.win_printer_combo.currentText().strip()
        printers = printer_service.list_windows_printers()
        self.win_printer_combo.blockSignals(True)
        self.win_printer_combo.clear()
        for name in printers:
            self.win_printer_combo.addItem(name)
        if current_text:
            idx = self.win_printer_combo.findText(current_text)
            if idx >= 0:
                self.win_printer_combo.setCurrentIndex(idx)
            else:
                self.win_printer_combo.setEditText(current_text)
        self.win_printer_combo.blockSignals(False)

        if not silent:
            if printers:
                QMessageBox.information(
                    self,
                    "Printer Windows Terdeteksi",
                    f"Ditemukan {len(printers)} printer di Windows:\n• "
                    + "\n• ".join(printers),
                )
            else:
                QMessageBox.information(
                    self,
                    "Daftar Printer Windows",
                    "Tidak ada printer Windows terdeteksi otomatis. "
                    "Pastikan driver printer thermal sudah terpasang, atau ketik nama printernya secara manual.",
                )

    def refresh_data(self) -> None:
        self._config = config_service.load_config()
        store = self._config.get("store_info") or {}

        self.store_name_input.setText(str(store.get("nama") or ""))
        self.store_address_input.setText(str(store.get("alamat") or ""))
        self.store_phone_input.setText(str(store.get("telepon") or ""))
        self.store_footer_input.setPlainText(str(store.get("footer") or ""))

        mode_idx = self.mode_combo.findData(self._config.get("mode", "simulate"))
        if mode_idx >= 0:
            self.mode_combo.setCurrentIndex(mode_idx)

        self._load_windows_printers(silent=True)
        saved_win_printer = str(self._config.get("windows_printer_name") or "").strip()
        if saved_win_printer:
            idx = self.win_printer_combo.findText(saved_win_printer)
            if idx >= 0:
                self.win_printer_combo.setCurrentIndex(idx)
            else:
                self.win_printer_combo.setEditText(saved_win_printer)

        paper_idx = self.paper_combo.findData(int(self._config.get("paper_width", 58)))
        if paper_idx >= 0:
            self.paper_combo.setCurrentIndex(paper_idx)

        self.vid_input.setText(config_service.format_usb_id(self._config.get("usb_vendor_id")))
        self.pid_input.setText(config_service.format_usb_id(self._config.get("usb_product_id")))

        drawer_idx = self.drawer_mode_combo.findData(
            self._config.get("drawer_mode", "print_only")
        )
        if drawer_idx >= 0:
            self.drawer_mode_combo.setCurrentIndex(drawer_idx)

        pin_idx = self.drawer_pin_combo.findData(
            int(self._config.get("cash_drawer_pin", 2))
        )
        if pin_idx >= 0:
            self.drawer_pin_combo.setCurrentIndex(pin_idx)

        trig_idx = self.drawer_trigger_combo.findData(
            self._config.get("cash_drawer_trigger", "cash_only")
        )
        if trig_idx >= 0:
            self.drawer_trigger_combo.setCurrentIndex(trig_idx)

        self.qris_sound_cb.setChecked(bool(self._config.get("qris_sound_enabled", True)))

        theme_idx = self.theme_combo.findData(self._config.get("theme", "clean_retail"))
        if theme_idx >= 0:
            self.theme_combo.setCurrentIndex(theme_idx)
        self.touch_mode_cb.setChecked(bool(self._config.get("touch_mode", False)))
        self.logo_path_input.setText(str(self._config.get("receipt_logo_path") or ""))
        bon_idx = self.bon_copies_combo.findData(int(self._config.get("bon_print_copies", 1)))
        if bon_idx >= 0:
            self.bon_copies_combo.setCurrentIndex(bon_idx)
        self.poin_enabled_cb.setChecked(bool(self._config.get("poin_enabled", True)))
        self.poin_rp_spin.setValue(float(self._config.get("poin_rupiah_per_poin", 10000.0)))
        self.poin_val_spin.setValue(float(self._config.get("poin_nilai_per_poin", 100.0)))
        self.auto_backup_cb.setChecked(bool(self._config.get("auto_backup_enabled", True)))
        self.backup_dir_input.setText(str(self._config.get("auto_backup_dir") or ""))
        self.backup_keep_spin.setValue(int(self._config.get("auto_backup_keep", 14)))

        self._on_mode_changed()
        self._on_drawer_mode_changed()
        self._load_users_table()

    def _on_mode_changed(self) -> None:
        mode = self.mode_combo.currentData()
        is_windows = mode == "windows"
        is_usb = mode == "usb"
        self.win_printer_combo.setEnabled(is_windows)
        self.detect_printer_btn.setEnabled(is_windows)
        self.vid_input.setEnabled(is_usb)
        self.pid_input.setEnabled(is_usb)

    def _on_drawer_mode_changed(self) -> None:
        drawer_enabled = self.drawer_mode_combo.currentData() in (
            "print_and_drawer",
            "drawer_only",
        )
        self.drawer_pin_combo.setEnabled(drawer_enabled)
        self.drawer_trigger_combo.setEnabled(drawer_enabled)

    def _handle_pick_logo(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Pilih Logo Struk Toko",
            "",
            "Gambar (*.png *.bmp *.jpg *.jpeg)",
        )
        if path:
            self.logo_path_input.setText(path)

    def _handle_pick_backup_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self,
            "Pilih Folder Tujuan Auto-Backup",
            self.backup_dir_input.text().strip(),
        )
        if folder:
            self.backup_dir_input.setText(folder)

    def _handle_run_auto_backup_now(self) -> None:
        try:
            cfg = self._collect_config()
            res = backup_service.run_auto_backup(cfg, force=True)
        except Exception as exc:
            QMessageBox.critical(self, "Auto-Backup Gagal", str(exc))
            return
        QMessageBox.information(
            self,
            "Auto-Backup Berhasil",
            f"File backup tersimpan:\n{res['file_path']}\n"
            f"Ukuran: {res['size_kb']} KB • Total tersimpan: {res['kept_count']} file.",
        )

    def _collect_config(self) -> dict:
        store_name = self.store_name_input.text().strip()
        if not store_name:
            raise ValueError("Nama Toko wajib diisi.")

        mode = str(self.mode_combo.currentData())
        win_printer = self.win_printer_combo.currentText().strip()
        paper_width = int(self.paper_combo.currentData())
        vid = config_service.parse_usb_id(self.vid_input.text().strip())
        pid = config_service.parse_usb_id(self.pid_input.text().strip())
        drawer_mode = str(self.drawer_mode_combo.currentData())
        drawer_pin = int(self.drawer_pin_combo.currentData())
        drawer_trigger = str(self.drawer_trigger_combo.currentData())

        if mode == "windows" and not win_printer:
            raise ValueError(
                "Untuk mode Printer Windows, pilih atau ketik Nama Printer Windows terlebih dahulu."
            )
        if mode == "usb" and (vid is None or pid is None):
            raise ValueError(
                "Untuk mode Printer USB, isi USB Vendor ID dan Product ID terlebih dahulu."
            )

        return {
            "mode": mode,
            "windows_printer_name": win_printer,
            "paper_width": paper_width,
            "usb_vendor_id": vid,
            "usb_product_id": pid,
            "drawer_mode": drawer_mode,
            "cash_drawer_pin": drawer_pin,
            "cash_drawer_trigger": drawer_trigger,
            "qris_sound_enabled": self.qris_sound_cb.isChecked(),
            "theme": str(self.theme_combo.currentData() or "clean_retail"),
            "touch_mode": self.touch_mode_cb.isChecked(),
            "receipt_logo_path": self.logo_path_input.text().strip(),
            "bon_print_copies": int(self.bon_copies_combo.currentData() or 1),
            "poin_enabled": self.poin_enabled_cb.isChecked(),
            "poin_rupiah_per_poin": float(self.poin_rp_spin.value()),
            "poin_nilai_per_poin": float(self.poin_val_spin.value()),
            "auto_backup_enabled": self.auto_backup_cb.isChecked(),
            "auto_backup_dir": self.backup_dir_input.text().strip(),
            "auto_backup_keep": int(self.backup_keep_spin.value()),
            "store_info": {
                "nama": store_name,
                "alamat": self.store_address_input.text().strip(),
                "telepon": self.store_phone_input.text().strip(),
                "footer": self.store_footer_input.toPlainText().strip()
                or "Terima kasih atas kunjungan Anda!",
            },
        }

    def _handle_save_config(self) -> None:
        try:
            new_cfg = self._collect_config()
            config_service.save_config(new_cfg)
            loaded = config_service.load_config()
            audit_repo.log_action(
                aksi="UBAH_PENGATURAN",
                entitas="config",
                detail=(
                    f"Tema={loaded.get('theme')}, Mode={loaded.get('mode')}, "
                    f"AutoBackup={loaded.get('auto_backup_enabled')}"
                ),
                user=self.current_user,
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Validasi Pengaturan", str(exc))
            return
        except Exception as exc:
            QMessageBox.critical(self, "Gagal Menyimpan", str(exc))
            return

        self._config = loaded
        self.config_updated.emit(loaded)
        QMessageBox.information(
            self,
            "Pengaturan Tersimpan",
            "Pengaturan toko, tema tampilan, printer, poin member, dan auto-backup berhasil disimpan & langsung aktif.",
        )

    def _handle_test_print(self) -> None:
        try:
            cfg = self._collect_config()
        except ValueError as exc:
            QMessageBox.warning(self, "Validasi Printer", str(exc))
            return

        sample_trx = {
            "nomor_struk": "TEST-PRINT-0001",
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "kasir_nama": self.current_user.get("nama") or self.current_user.get("username", ""),
            "subtotal": 15000.0,
            "diskon": 0.0,
            "total_harga": 15000.0,
            "bayar": 20000.0,
            "kembalian": 5000.0,
            "sisa_utang": 0.0,
            "metode_bayar": "tunai",
        }
        sample_items = [
            {
                "nama": "Contoh Produk Tes Struk",
                "qty": 2,
                "satuan": "pcs",
                "harga_jual_saat_itu": 7500.0,
                "subtotal": 15000.0,
                "is_grosir": False,
            }
        ]

        open_drawer = cfg["drawer_mode"] in ("print_and_drawer", "drawer_only")
        res = printer_service.print_receipt(
            transaction_data=sample_trx,
            items=sample_items,
            store_info=cfg["store_info"],
            mode=cfg["mode"],
            paper_width=cfg["paper_width"],
            usb_vendor_id=cfg["usb_vendor_id"],
            usb_product_id=cfg["usb_product_id"],
            windows_printer_name=cfg["windows_printer_name"] or None,
            open_drawer=open_drawer,
            cash_drawer_pin=cfg["cash_drawer_pin"],
        )
        if res["success"]:
            QMessageBox.information(self, "Tes Printer & Laci Berhasil", res["message"])
        else:
            QMessageBox.warning(self, "Tes Printer & Laci Gagal", res["message"])

    def _handle_test_drawer(self) -> None:
        try:
            cfg = self._collect_config()
        except ValueError as exc:
            QMessageBox.warning(self, "Validasi Laci Kasir", str(exc))
            return

        res = printer_service.open_cash_drawer(
            mode=cfg["mode"],
            cash_drawer_pin=cfg["cash_drawer_pin"],
            windows_printer_name=cfg["windows_printer_name"] or None,
            usb_vendor_id=cfg["usb_vendor_id"],
            usb_product_id=cfg["usb_product_id"],
        )
        if res["success"]:
            QMessageBox.information(self, "Tes Buka Laci Berhasil", res["message"])
        else:
            QMessageBox.warning(self, "Tes Buka Laci Gagal", res["message"])

    def _load_users_table(self) -> None:
        users = user_repo.list_users()
        self._users_rows = users
        self.users_table.setRowCount(len(users))
        for idx, u in enumerate(users):
            role_txt = "ADMIN / PEMILIK" if u["role"] == "admin" else "KASIR"
            values = [
                u["nama"],
                u["username"],
                role_txt,
                str(u.get("created_at") or "-"),
            ]
            for col_idx, text in enumerate(values):
                item = QTableWidgetItem(text)
                if col_idx == 2:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.users_table.setItem(idx, col_idx, item)
            self.users_table.setRowHeight(idx, 32)

    def _selected_user(self) -> Optional[dict]:
        row = self.users_table.currentRow()
        if 0 <= row < len(self._users_rows):
            return self._users_rows[row]
        return None

    def _handle_add_user(self) -> None:
        dialog = AddUserDialog(parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._load_users_table()

    def _handle_change_password(self) -> None:
        target = self._selected_user()
        if target is None:
            QMessageBox.information(
                self, "Pilih Akun", "Pilih akun pada tabel terlebih dahulu."
            )
            return

        new_pwd, ok = QInputDialog.getText(
            self,
            f"Ganti Password — {target['username']}",
            f"Masukkan password baru untuk '{target['nama']}' (min. 4 karakter):",
            QLineEdit.EchoMode.Password,
        )
        if not ok:
            return
        try:
            user_repo.update_user_password(int(target["id"]), new_pwd)
        except ValueError as exc:
            QMessageBox.warning(self, "Validasi", str(exc))
            return

        QMessageBox.information(
            self,
            "Password Diperbarui",
            f"Password untuk akun '{target['username']}' berhasil diperbarui.",
        )

    def _handle_delete_user(self) -> None:
        target = self._selected_user()
        if target is None:
            QMessageBox.information(
                self, "Pilih Akun", "Pilih akun pada tabel terlebih dahulu."
            )
            return

        reply = QMessageBox.question(
            self,
            "Hapus Akun?",
            f"Hapus akun '{target['nama']}' ({target['username']})?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        try:
            user_repo.delete_user(
                int(target["id"]),
                current_user_id=int(self.current_user["id"]),
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Tidak Dapat Menghapus", str(exc))
            return

        self._load_users_table()
        QMessageBox.information(self, "Akun Dihapus", "Akun berhasil dihapus.")
