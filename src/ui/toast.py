"""Toast Notification non-blocking di pojok layar untuk UX kasir cepat (v1.6.0)."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QLabel, QWidget


class ToastNotification(QLabel):
    """Notifikasi ringan non-blocking yang otomatis menghilang tanpa mengganggu antrean kasir."""

    _PALETTE = {
        "success": ("#15803D", "#FFFFFF", "#22C55E"),
        "info": ("#1D4ED8", "#FFFFFF", "#60A5FA"),
        "warning": ("#B45309", "#FFFFFF", "#F59E0B"),
        "error": ("#B91C1C", "#FFFFFF", "#F87171"),
    }

    def __init__(self, text: str, kind: str = "success", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        bg, fg, border = self._PALETTE.get(kind, self._PALETTE["info"])
        self.setStyleSheet(
            f"QLabel {{ background-color: {bg}; color: {fg}; border: 1px solid {border}; "
            "border-radius: 8px; padding: 10px 16px; font-size: 13px; font-weight: 700; }"
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setWordWrap(True)
        self.setMaximumWidth(420)
        self.adjustSize()

    @classmethod
    def show_message(
        cls,
        parent: QWidget,
        text: str,
        kind: str = "success",
        duration_ms: int = 2400,
    ) -> "ToastNotification":
        toast = cls(text=text, kind=kind, parent=parent)
        margin = 18
        x = max(margin, parent.width() - toast.width() - margin)
        y = max(margin, parent.height() - toast.height() - 36)
        toast.move(x, y)
        toast.show()
        toast.raise_()
        QTimer.singleShot(duration_ms, toast.deleteLater)
        return toast
