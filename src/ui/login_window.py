"""Jendela Login aplikasi Kasir & Inventaris Minimarket (PySide6)."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.models import user_repo
from src.ui.styles import get_asset_path


class LoginWindow(QWidget):
    """Halaman autentikasi username & password dengan verifikasi PBKDF2."""

    login_successful = Signal(dict)

    def __init__(
        self,
        store_name: str = "MINIMARKET POS",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._store_name = store_name.strip() or "MINIMARKET POS"
        self.setWindowTitle(f"Login - {self._store_name}")
        self.setMinimumSize(460, 500)
        self._build_ui()

    def set_store_name(self, store_name: str) -> None:
        cleaned = store_name.strip() or "MINIMARKET POS"
        self._store_name = cleaned
        self.setWindowTitle(f"Login - {cleaned}")
        self.title_label.setText(cleaned.upper())

    def _build_ui(self) -> None:
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(32, 24, 32, 24)
        outer_layout.addStretch(1)

        card_row = QHBoxLayout()
        card_row.addStretch(1)

        card = QFrame()
        card.setObjectName("LoginCard")
        card.setFixedWidth(390)

        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(28, 24, 28, 24)
        card_layout.setSpacing(10)

        logo_path = get_asset_path("app_logo.png")
        if logo_path.exists():
            logo_label = QLabel()
            logo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            logo_label.setStyleSheet("background: transparent;")
            pix = QPixmap(str(logo_path)).scaled(
                104,
                104,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            logo_label.setPixmap(pix)
            card_layout.addWidget(logo_label)

        self.title_label = QLabel(self._store_name.upper())
        self.title_label.setObjectName("PageTitle")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title_label.setWordWrap(True)

        subtitle_label = QLabel("KasirKita — Sistem Kasir & Inventaris Desktop (Offline)")
        subtitle_label.setObjectName("MutedLabel")
        subtitle_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.error_label = QLabel("")
        self.error_label.setObjectName("ErrorLabel")
        self.error_label.setWordWrap(True)
        self.error_label.setVisible(False)

        username_label = QLabel("Username")
        username_label.setStyleSheet("font-weight: 600;")
        self.username_input = QLineEdit()
        self.username_input.setPlaceholderText("Masukkan username akun Anda")
        self.username_input.returnPressed.connect(self._focus_password)

        password_label = QLabel("Password")
        password_label.setStyleSheet("font-weight: 600;")
        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("Masukkan password")
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_input.returnPressed.connect(self._handle_login)

        self.show_password_checkbox = QCheckBox("Tampilkan password")
        self.show_password_checkbox.toggled.connect(self._toggle_password_visibility)

        self.login_button = QPushButton("Masuk ke Aplikasi")
        self.login_button.setObjectName("PrimaryButton")
        self.login_button.setMinimumHeight(40)
        self.login_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.login_button.clicked.connect(self._handle_login)

        hint_label = QLabel("Mode 100% Offline • SQLite Lokal")
        hint_label.setObjectName("MutedLabel")
        hint_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        card_layout.addWidget(self.title_label)
        card_layout.addWidget(subtitle_label)
        card_layout.addSpacing(4)
        card_layout.addWidget(self.error_label)
        card_layout.addWidget(username_label)
        card_layout.addWidget(self.username_input)
        card_layout.addWidget(password_label)
        card_layout.addWidget(self.password_input)
        card_layout.addWidget(self.show_password_checkbox)
        card_layout.addSpacing(6)
        card_layout.addWidget(self.login_button)
        card_layout.addSpacing(4)
        card_layout.addWidget(hint_label)

        card_row.addWidget(card)
        card_row.addStretch(1)

        outer_layout.addLayout(card_row)
        outer_layout.addStretch(1)

        self.username_input.setFocus()

    def _focus_password(self) -> None:
        self.password_input.setFocus()
        self.password_input.selectAll()

    def _toggle_password_visibility(self, checked: bool) -> None:
        mode = QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
        self.password_input.setEchoMode(mode)

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.setVisible(True)

    def _handle_login(self) -> None:
        username = self.username_input.text().strip()
        password = self.password_input.text()

        if not username or not password:
            self._show_error("Username dan password wajib diisi.")
            if not username:
                self.username_input.setFocus()
            else:
                self.password_input.setFocus()
            return

        try:
            user = user_repo.authenticate_user(username, password)
        except Exception as exc:  # pragma: no cover - proteksi UI desktop
            self._show_error(f"Gagal mengakses database: {exc}")
            return

        if user is None:
            self._show_error("Username atau password salah. Silakan coba lagi.")
            self.password_input.clear()
            self.password_input.setFocus()
            return

        self.error_label.setVisible(False)
        self.password_input.clear()
        self.login_successful.emit(user)

    def reset_form(self) -> None:
        """Mengosongkan form login (dipanggil saat logout)."""
        self.username_input.clear()
        self.password_input.clear()
        self.show_password_checkbox.setChecked(False)
        self.error_label.setVisible(False)
        self.username_input.setFocus()
