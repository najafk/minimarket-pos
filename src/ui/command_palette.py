"""Pencarian Global Cepat (Ctrl+K Command Palette) untuk lompat ke menu, produk, atau pelanggan (v1.6.0)."""

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from src.models import customer_repo, product_repo
from src.ui.styles import format_rupiah


class CommandPaletteDialog(QDialog):
    """Pencarian Global (Ctrl+K) untuk navigasi menu, aksi cepat, cari barang, & pelanggan."""

    def __init__(self, is_admin: bool = True, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.is_admin = is_admin
        self.selected_action: Optional[dict] = None
        self.setWindowTitle("Pencarian Global Cepat (Ctrl+K)")
        self.setMinimumSize(560, 420)
        self._build_ui()
        self._update_results("")

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(8)

        hint = QLabel("Ketik nama menu, aksi cepat (tema / label / promo / layar pembeli), produk, atau pelanggan:")
        hint.setObjectName("MutedLabel")
        layout.addWidget(hint)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Cari menu, barang, pelanggan, atau perintah... (Enter untuk buka)")
        self.search_input.setMinimumHeight(36)
        self.search_input.textChanged.connect(self._update_results)
        self.search_input.returnPressed.connect(self._confirm)
        layout.addWidget(self.search_input)

        self.list_widget = QListWidget()
        self.list_widget.itemActivated.connect(lambda _item: self._confirm())
        layout.addWidget(self.list_widget, 1)

        self.search_input.setFocus()

    def _static_commands(self) -> list[dict]:
        cmds = [
            {"label": "Menu: Beranda & Grafik Dashboard", "type": "page", "target": "home"},
            {"label": "Menu: Kasir (POS) — Transaksi Cepat", "type": "page", "target": "pos"},
            {"label": "Menu: Shift Kasir — Buka / Tutup Laci", "type": "page", "target": "shift"},
            {"label": "Menu: Master Barang & Multi-Satuan", "type": "page", "target": "products"},
            {"label": "Menu: Piutang / Bon & Poin Member", "type": "page", "target": "debt"},
            {"label": "Aksi: Cetak Label Harga Rak & Barcode", "type": "action", "target": "open_labels"},
            {"label": "Aksi: Buka / Tutup Layar Pembeli (Dual Monitor)", "type": "action", "target": "toggle_customer_display"},
            {"label": "Aksi: Ganti Tema → Clean Retail (Terang Modern)", "type": "theme", "target": "clean_retail"},
            {"label": "Aksi: Ganti Tema → Dark POS (Mode Gelap)", "type": "theme", "target": "dark_pos"},
            {"label": "Aksi: Ganti Tema → Classic Retail Pro", "type": "theme", "target": "classic_pro"},
            {"label": "Aksi: Aktifkan / Matikan Mode Layar Sentuh POS", "type": "action", "target": "toggle_touch"},
        ]
        if self.is_admin:
            cmds.extend(
                [
                    {"label": "Menu: Pembelian (Kulakan) & Master Supplier", "type": "page", "target": "purchase"},
                    {"label": "Menu: Stok, Expired Date, & Opname Cepat", "type": "page", "target": "stock"},
                    {"label": "Menu: Laporan, Ekspor Excel/PDF, & Audit Log", "type": "page", "target": "reports"},
                    {"label": "Menu: Pengaturan Toko, Tema, Printer & Auto-Backup", "type": "page", "target": "settings"},
                    {"label": "Aksi: Kelola Promo & Diskon Periode", "type": "action", "target": "open_promos"},
                ]
            )
        return cmds

    def _update_results(self, keyword: str) -> None:
        kw = keyword.strip().lower()
        self.list_widget.clear()

        for cmd in self._static_commands():
            if not kw or kw in cmd["label"].lower():
                item = QListWidgetItem(cmd["label"])
                item.setData(Qt.ItemDataRole.UserRole, cmd)
                self.list_widget.addItem(item)

        if len(kw) >= 2:
            for prod in product_repo.search_products(keyword.strip(), active_only=True, limit=12):
                lbl = (
                    f"Produk: {prod['nama']} [{prod.get('barcode') or '-'}] — "
                    f"{format_rupiah(prod['harga_jual'])} (Stok: {prod['stok']:g} {prod['satuan']})"
                )
                item = QListWidgetItem(lbl)
                item.setData(
                    Qt.ItemDataRole.UserRole,
                    {"type": "add_to_pos", "target": prod},
                )
                self.list_widget.addItem(item)

            for cust in customer_repo.list_customers()[:50]:
                if kw in str(cust["nama"]).lower() or kw in str(cust.get("no_hp") or "").lower():
                    lbl = (
                        f"Pelanggan: {cust['nama']} — Utang: {format_rupiah(cust['total_utang'])} "
                        f"| Poin: {int(cust.get('poin', 0))}"
                    )
                    item = QListWidgetItem(lbl)
                    item.setData(
                        Qt.ItemDataRole.UserRole,
                        {"type": "page", "target": "debt"},
                    )
                    self.list_widget.addItem(item)

        if self.list_widget.count() > 0:
            self.list_widget.setCurrentRow(0)

    def _confirm(self) -> None:
        cur = self.list_widget.currentItem()
        if cur is None:
            return
        self.selected_action = cur.data(Qt.ItemDataRole.UserRole)
        self.accept()
