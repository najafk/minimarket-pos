"""Widget kustom PySide6 untuk kenyamanan input angka kasir di Windows (locale ID/EN)."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QDoubleSpinBox, QWidget


class FlexDoubleSpinBox(QDoubleSpinBox):
    """QDoubleSpinBox yang menerima tombol '.' maupun ',' sebagai pemisah desimal.

    Pada Windows berbahasa Indonesia (locale id_ID), QDoubleSpinBox bawaan sering
    menolak karakter titik '.' saat mengetik berat curah (mis. 0.5 kg). Widget ini
    menyamakan '.' dan ',' ke pemisah desimal lokal secara otomatis.
    """

    enter_pressed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.interpretText()
            self.enter_pressed.emit()
            event.accept()
            return

        if self.decimals() > 0 and event.text() in (".", ","):
            dec = self.locale().decimalPoint()
            if event.text() != dec:
                remapped = QKeyEvent(
                    event.type(),
                    Qt.Key.Key_Period if dec == "." else Qt.Key.Key_Comma,
                    event.modifiers(),
                    dec,
                    event.isAutoRepeat(),
                    event.count(),
                )
                super().keyPressEvent(remapped)
                return

        super().keyPressEvent(event)
