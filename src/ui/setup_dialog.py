"""Dialog Pengaturan Awal (First-Run Setup) untuk instalasi baru yang 100% kosong."""

import sqlite3
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.models import user_repo
from src.services import config_service


class SetupWizardDialog(QDialog):
    """Form registrasi toko & akun Admin pertama saat database masih kosong."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.created_user: Optional[dict] = None
        self.saved_config: Optional[dict] = None

        self.setWindowTitle("Pengaturan Awal — Kasir Minimarket")
        self.setMinimumSize(500, 480)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(12)

        title = QLabel("Selamat Datang di Kasir Minimarket")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            "Aplikasi baru terpasang dalam keadaan bersih & kosong (belum ada barang, "
            "pelanggan, maupun transaksi). Lengkapi identitas toko dan buat akun Admin "
            "pertama Anda untuk mulai menggunakan aplikasi."
        )
        subtitle.setObjectName("MutedLabel")
        subtitle.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(subtitle)

        self.error_label = QLabel("")
        self.error_label.setObjectName("ErrorLabel")
        self.error_label.setWordWrap(True)
        self.error_label.setVisible(False)
        layout.addWidget(self.error_label)

        # === Profil Toko ===
        store_group = QGroupBox("1. Profil Toko (Tampil di Header && Struk)")
        store_form = QFormLayout(store_group)
        store_form.setSpacing(8)

        self.store_name_input = QLineEdit()
        self.store_name_input.setPlaceholderText("Contoh: Minimarket Berkah / Toko Makmur")

        self.store_address_input = QLineEdit()
        self.store_address_input.setPlaceholderText("Alamat toko (opsional)")

        self.store_phone_input = QLineEdit()
        self.store_phone_input.setPlaceholderText("No. HP / Telepon toko (opsional)")

        store_form.addRow("Nama Toko *:", self.store_name_input)
        store_form.addRow("Alamat:", self.store_address_input)
        store_form.addRow("No. Telepon:", self.store_phone_input)
        layout.addWidget(store_group)

        # === Akun Admin Pertama ===
        admin_group = QGroupBox("2. Buat Akun Pemilik / Admin Pertama")
        admin_form = QFormLayout(admin_group)
        admin_form.setSpacing(8)

        self.admin_name_input = QLineEdit()
        self.admin_name_input.setPlaceholderText("Contoh: Pemilik Toko / Budi")

        self.username_input = QLineEdit("admin")
        self.username_input.setPlaceholderText("Username login tanpa spasi (mis. admin)")

        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("Minimal 4 karakter")
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)

        self.confirm_password_input = QLineEdit()
        self.confirm_password_input.setPlaceholderText("Ketik ulang password")
        self.confirm_password_input.setEchoMode(QLineEdit.EchoMode.Password)

        self.show_password_cb = QCheckBox("Tampilkan password")
        self.show_password_cb.toggled.connect(self._toggle_password_visibility)

        admin_form.addRow("Nama Lengkap *:", self.admin_name_input)
        admin_form.addRow("Username *:", self.username_input)
        admin_form.addRow("Password *:", self.password_input)
        admin_form.addRow("Ulangi Password *:", self.confirm_password_input)
        admin_form.addRow("", self.show_password_cb)
        layout.addWidget(admin_group)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.cancel_btn = QPushButton("Keluar")
        self.cancel_btn.setAutoDefault(False)
        self.cancel_btn.clicked.connect(self.reject)

        self.submit_btn = QPushButton("Simpan && Mulai Aplikasi")
        self.submit_btn.setObjectName("PrimaryButton")
        self.submit_btn.setMinimumHeight(38)
        self.submit_btn.setMinimumWidth(190)
        self.submit_btn.setDefault(True)
        self.submit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.submit_btn.clicked.connect(self._handle_submit)

        btn_row.addWidget(self.cancel_btn)
        btn_row.addWidget(self.submit_btn)
        layout.addLayout(btn_row)

        self.store_name_input.setFocus()

    def _toggle_password_visibility(self, checked: bool) -> None:
        mode = QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
        self.password_input.setEchoMode(mode)
        self.confirm_password_input.setEchoMode(mode)

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.setVisible(True)

    def _handle_submit(self) -> None:
        store_name = self.store_name_input.text().strip()
        admin_name = self.admin_name_input.text().strip()
        username = self.username_input.text().strip()
        password = self.password_input.text()
        confirm = self.confirm_password_input.text()

        if not store_name:
            self._show_error("Nama Toko wajib diisi.")
            self.store_name_input.setFocus()
            return
        if not admin_name:
            self._show_error("Nama Lengkap Admin wajib diisi.")
            self.admin_name_input.setFocus()
            return
        if not username or " " in username:
            self._show_error("Username wajib diisi dan tidak boleh mengandung spasi.")
            self.username_input.setFocus()
            return
        if len(password) < 4:
            self._show_error("Password minimal 4 karakter.")
            self.password_input.setFocus()
            return
        if password != confirm:
            self._show_error("Konfirmasi password tidak cocok.")
            self.confirm_password_input.setFocus()
            return

        try:
            created_user = user_repo.create_user(
                nama=admin_name,
                username=username,
                plain_password=password,
                role="admin",
            )
            cfg = config_service.load_config()
            cfg["store_info"]["nama"] = store_name
            cfg["store_info"]["alamat"] = self.store_address_input.text().strip()
            cfg["store_info"]["telepon"] = self.store_phone_input.text().strip()
            config_service.save_config(cfg)
            saved_cfg = config_service.load_config()
        except sqlite3.IntegrityError:
            self._show_error("Username tersebut sudah terdaftar.")
            return
        except Exception as exc:
            self._show_error(f"Gagal menyimpan pengaturan awal: {exc}")
            return

        self.created_user = created_user
        self.saved_config = saved_cfg
        self.accept()
