"""Dialog Cetak Label Harga Rak & Barcode (Preview Vektor Langsung, PDF A4/Roll, & Cetak Printer)."""

from datetime import datetime
from pathlib import Path
from typing import Optional, Sequence

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtPrintSupport import QPrintDialog, QPrinter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from src import database
from src.models import product_repo
from src.services import barcode_service, config_service, label_render_service
from src.ui.pos_dialogs import SearchProductDialog
from src.ui.styles import format_qty, format_rupiah


class LabelPrintDialog(QDialog):
    """Pusat Cetak Label Harga Rak & Barcode dengan pratinjau langsung, PDF A4/Roll, & cetak printer."""

    COL_BARCODE = 0
    COL_NAMA = 1
    COL_SATUAN = 2
    COL_HARGA = 3
    COL_COPIES = 4
    COL_AKSI = 5

    def __init__(
        self,
        initial_products: Optional[Sequence[dict]] = None,
        is_admin: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.is_admin = is_admin
        self.barcodes_generated = False
        self._queue: list[dict] = []

        cfg = config_service.load_config()
        self._store_name = str((cfg.get("store_info") or {}).get("nama") or "MINIMARKET")

        self.setWindowTitle("Cetak Label Harga Rak & Barcode (Price Tag)")
        self.setMinimumSize(940, 580)
        self.resize(1040, 640)

        self._build_ui()
        if initial_products:
            for prod in initial_products:
                self.add_product_to_queue(prod, copies=1, refresh=False)
            self._render_queue_table()
        self._update_preview()

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(12)

        # === PANEL KIRI: Antrean Barang yang Akan Dicetak ===
        left_col = QVBoxLayout()
        left_col.setSpacing(8)

        title = QLabel("Antrean Cetak Label Harga & Barcode")
        title.setObjectName("SectionTitle")
        left_col.addWidget(title)

        action_bar = QHBoxLayout()
        action_bar.setSpacing(6)

        self.add_product_btn = QPushButton("+ Tambah Barang...")
        self.add_product_btn.setObjectName("PrimaryButton")
        self.add_product_btn.clicked.connect(self._handle_add_product)

        self.category_combo = QComboBox()
        self.category_combo.setMinimumWidth(145)
        self.category_combo.addItem("Pilih Kategori...", None)
        for cat in product_repo.list_categories():
            self.category_combo.addItem(cat["nama_kategori"], int(cat["id"]))

        self.add_cat_btn = QPushButton("+ Isi Kategori")
        self.add_cat_btn.clicked.connect(self._handle_add_category)

        self.gen_missing_btn = QPushButton("Auto-Isi Barcode Kosong")
        self.gen_missing_btn.setObjectName("WarningButton")
        self.gen_missing_btn.setVisible(self.is_admin)
        self.gen_missing_btn.setToolTip(
            "Buat barcode EAN-13 internal otomatis untuk barang di antrean (atau seluruh produk) yang belum punya barcode."
        )
        self.gen_missing_btn.clicked.connect(self._handle_generate_missing_barcodes)

        self.clear_btn = QPushButton("Kosongkan")
        self.clear_btn.setObjectName("DangerButton")
        self.clear_btn.clicked.connect(self._handle_clear_queue)

        action_bar.addWidget(self.add_product_btn)
        action_bar.addWidget(self.category_combo)
        action_bar.addWidget(self.add_cat_btn)
        if self.is_admin:
            action_bar.addWidget(self.gen_missing_btn)
        action_bar.addStretch(1)
        action_bar.addWidget(self.clear_btn)
        left_col.addLayout(action_bar)

        self.queue_table = QTableWidget(0, 6)
        self.queue_table.setHorizontalHeaderLabels(
            ["Barcode", "Nama Produk", "Satuan Cetak", "Harga", "Jml", "Aksi"]
        )
        self.queue_table.setAlternatingRowColors(True)
        self.queue_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.queue_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.queue_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.queue_table.verticalHeader().setVisible(False)
        self.queue_table.verticalHeader().setDefaultSectionSize(34)
        self.queue_table.horizontalHeader().setSectionResizeMode(
            self.COL_NAMA, QHeaderView.ResizeMode.Stretch
        )
        for col, w in (
            (self.COL_BARCODE, 125),
            (self.COL_SATUAN, 125),
            (self.COL_HARGA, 96),
            (self.COL_COPIES, 68),
            (self.COL_AKSI, 62),
        ):
            self.queue_table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.Interactive
            )
            self.queue_table.setColumnWidth(col, w)
        self.queue_table.currentCellChanged.connect(lambda *_args: self._update_preview())
        left_col.addWidget(self.queue_table, 1)

        # Bar ringkasan antrean + set massal jumlah salinan
        foot_left = QHBoxLayout()
        self.queue_summary_label = QLabel("Belum ada barang di antrean cetak.")
        self.queue_summary_label.setObjectName("MutedLabel")

        self.bulk_copies_spin = QSpinBox()
        self.bulk_copies_spin.setRange(1, 200)
        self.bulk_copies_spin.setValue(1)
        self.bulk_copies_spin.setFixedWidth(64)
        self.apply_bulk_btn = QPushButton("Set Semua Jml")
        self.apply_bulk_btn.clicked.connect(self._handle_apply_bulk_copies)

        foot_left.addWidget(self.queue_summary_label, 1)
        foot_left.addWidget(QLabel("Salinan:"))
        foot_left.addWidget(self.bulk_copies_spin)
        foot_left.addWidget(self.apply_bulk_btn)
        left_col.addLayout(foot_left)

        root.addLayout(left_col, 3)

        # === PANEL KANAN: Pengaturan Kertas, Pratinjau Vektor, & Tombol Cetak ===
        right_widget = QWidget()
        right_widget.setFixedWidth(380)
        right_col = QVBoxLayout(right_widget)
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(10)

        # 1. Pengaturan Format & Opsi
        opt_group = QGroupBox("Pengaturan Kertas && Tampilan Label")
        opt_layout = QVBoxLayout(opt_group)
        opt_layout.setSpacing(8)

        preset_form = QFormLayout()
        preset_form.setSpacing(6)
        self.preset_combo = QComboBox()
        for key, info in label_render_service.LABEL_PRESETS.items():
            self.preset_combo.addItem(info["name"], key)
        self.preset_combo.currentIndexChanged.connect(self._update_preview)
        preset_form.addRow("Format:", self.preset_combo)
        opt_layout.addLayout(preset_form)

        self.cb_show_barcode = QCheckBox("Tampilkan Barcode (EAN-13 / Code128)")
        self.cb_show_barcode.setChecked(True)
        self.cb_show_grosir = QCheckBox("Tampilkan Harga Grosir (jika ada)")
        self.cb_show_grosir.setChecked(True)
        self.cb_show_store = QCheckBox(f"Tampilkan Nama Toko ({self._store_name})")
        self.cb_show_store.setChecked(True)
        self.cb_show_date = QCheckBox("Tampilkan Tanggal Cetak")
        self.cb_show_date.setChecked(True)
        self.cb_show_cut = QCheckBox("Tampilkan Garis Potong (Cut-lines)")
        self.cb_show_cut.setChecked(True)
        self.cb_bw_mode = QCheckBox("Mode Hemat Tinta (Hitam-Putih)")
        self.cb_bw_mode.setChecked(False)

        for cb in (
            self.cb_show_barcode,
            self.cb_show_grosir,
            self.cb_show_store,
            self.cb_show_date,
            self.cb_show_cut,
            self.cb_bw_mode,
        ):
            cb.toggled.connect(self._update_preview)
            opt_layout.addWidget(cb)

        right_col.addWidget(opt_group)

        # 2. Pratinjau Label (Live WYSIWYG)
        preview_group = QGroupBox("Pratinjau Label (Skala Asli)")
        preview_vbox = QVBoxLayout(preview_group)
        preview_vbox.setContentsMargins(10, 10, 10, 10)
        preview_vbox.setSpacing(6)

        self.preview_frame = QFrame()
        self.preview_frame.setStyleSheet(
            "QFrame { background-color: #E2E8F0; border: 1px solid #94A3B8; border-radius: 4px; }"
        )
        pf_layout = QVBoxLayout(self.preview_frame)
        pf_layout.setContentsMargins(10, 10, 10, 10)
        pf_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.preview_img_label = QLabel("Pilih barang untuk melihat pratinjau")
        self.preview_img_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_img_label.setStyleSheet("border: none; background: transparent;")
        pf_layout.addWidget(self.preview_img_label)

        preview_vbox.addWidget(self.preview_frame, 1)

        self.preview_meta_label = QLabel("")
        self.preview_meta_label.setObjectName("MutedLabel")
        self.preview_meta_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_meta_label.setWordWrap(True)
        preview_vbox.addWidget(self.preview_meta_label)

        right_col.addWidget(preview_group, 1)

        # 3. Tombol Ekspor PDF & Cetak Langsung
        self.export_pdf_btn = QPushButton("Simpan PDF Siap Cetak (300 DPI)...")
        self.export_pdf_btn.setObjectName("PrimaryButton")
        self.export_pdf_btn.setMinimumHeight(38)
        self.export_pdf_btn.clicked.connect(self._handle_export_pdf)

        self.direct_print_btn = QPushButton("Cetak Langsung ke Printer...")
        self.direct_print_btn.setObjectName("SuccessButton")
        self.direct_print_btn.setMinimumHeight(36)
        self.direct_print_btn.clicked.connect(self._handle_direct_print)

        close_btn = QPushButton("Tutup")
        close_btn.clicked.connect(self.accept)

        right_col.addWidget(self.export_pdf_btn)
        right_col.addWidget(self.direct_print_btn)
        right_col.addWidget(close_btn)

        root.addWidget(right_widget)

    def _current_options(self) -> dict:
        return {
            "store_name": self._store_name,
            "show_store_name": self.cb_show_store.isChecked(),
            "show_barcode": self.cb_show_barcode.isChecked(),
            "show_grosir": self.cb_show_grosir.isChecked(),
            "show_date": self.cb_show_date.isChecked(),
            "show_cut_lines": self.cb_show_cut.isChecked(),
            "bw_mode": self.cb_bw_mode.isChecked(),
        }

    def _current_preset_key(self) -> str:
        return str(self.preset_combo.currentData() or "a4_3x8")

    def add_product_to_queue(
        self,
        product: dict,
        copies: int = 1,
        unit_id: Optional[int] = None,
        refresh: bool = True,
    ) -> None:
        pid = int(product["id"])
        fresh = product_repo.get_product(pid)
        if fresh is None:
            return

        tiers = product_repo.get_product_tiers(pid)
        units = product_repo.get_product_units(pid)

        # Cek jika sudah ada kombinasi (pid, unit_id) di antrean -> tambah salinan
        for item in self._queue:
            if int(item["product_id"]) == pid and item.get("unit_id") == unit_id:
                item["copies"] = min(500, int(item["copies"]) + max(1, int(copies)))
                if refresh:
                    self._render_queue_table()
                    self._update_preview()
                return

        selected_unit = None
        if unit_id is not None:
            for u in units:
                if int(u["id"]) == int(unit_id):
                    selected_unit = u
                    break

        entry = self._build_queue_entry(fresh, tiers, units, selected_unit, copies)
        self._queue.append(entry)
        if refresh:
            self._render_queue_table(select_row=len(self._queue) - 1)
            self._update_preview()

    @staticmethod
    def _build_queue_entry(
        prod: dict,
        tiers: list[dict],
        units: list[dict],
        selected_unit: Optional[dict],
        copies: int = 1,
    ) -> dict:
        if selected_unit is not None:
            bc = str(selected_unit.get("barcode") or prod.get("barcode") or "").strip()
            satuan = str(selected_unit["nama_satuan"])
            harga = float(selected_unit["harga_jual"])
            conv = float(selected_unit["konversi"])
            uid: Optional[int] = int(selected_unit["id"])
            grosir_text = ""
        else:
            bc = str(prod.get("barcode") or "").strip()
            satuan = str(prod["satuan"])
            harga = float(prod["harga_jual"])
            conv = 1.0
            uid = None
            grosir_text = label_render_service.build_grosir_text(
                tiers, int(prod["is_curah"])
            )

        return {
            "product_id": int(prod["id"]),
            "unit_id": uid,
            "barcode": bc,
            "nama": str(prod["nama"]),
            "satuan": satuan,
            "unit_conversion": conv,
            "is_curah": int(prod["is_curah"]),
            "harga_jual": harga,
            "grosir_text": grosir_text,
            "copies": max(1, min(500, int(copies))),
            "_product": prod,
            "_tiers": tiers,
            "_units": units,
        }

    def _render_queue_table(self, select_row: Optional[int] = None) -> None:
        self.queue_table.setUpdatesEnabled(False)
        try:
            self.queue_table.setRowCount(len(self._queue))
            for row_idx, item in enumerate(self._queue):
                bc_disp = item["barcode"] or "(Kosong)"
                bc_cell = QTableWidgetItem(bc_disp)
                nama_cell = QTableWidgetItem(item["nama"])
                harga_cell = QTableWidgetItem(format_rupiah(item["harga_jual"]))
                harga_cell.setTextAlignment(
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                )
                self.queue_table.setItem(row_idx, self.COL_BARCODE, bc_cell)
                self.queue_table.setItem(row_idx, self.COL_NAMA, nama_cell)
                self.queue_table.setItem(row_idx, self.COL_HARGA, harga_cell)

                # Satuan Cetak (dropdown jika produk punya multi-satuan)
                units = item.get("_units") or []
                prod = item["_product"]
                if units:
                    unit_combo = QComboBox()
                    unit_combo.addItem(f"{prod['satuan']} (dasar)", None)
                    sel_idx = 0
                    for u in units:
                        conv_s = format_qty(u["konversi"], prod["is_curah"])
                        unit_combo.addItem(f"{u['nama_satuan']} (×{conv_s})", int(u["id"]))
                        if item.get("unit_id") == int(u["id"]):
                            sel_idx = unit_combo.count() - 1
                    unit_combo.setCurrentIndex(sel_idx)
                    unit_combo.currentIndexChanged.connect(
                        lambda _i, r=row_idx, cb=unit_combo: self._on_row_unit_changed(
                            r, cb.currentData()
                        )
                    )
                    self.queue_table.setCellWidget(row_idx, self.COL_SATUAN, unit_combo)
                else:
                    sat_cell = QTableWidgetItem(item["satuan"])
                    sat_cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    self.queue_table.setItem(row_idx, self.COL_SATUAN, sat_cell)

                # Jumlah Salinan
                copy_spin = QSpinBox()
                copy_spin.setRange(1, 500)
                copy_spin.setValue(int(item["copies"]))
                copy_spin.valueChanged.connect(
                    lambda val, r=row_idx: self._on_row_copies_changed(r, val)
                )
                self.queue_table.setCellWidget(row_idx, self.COL_COPIES, copy_spin)

                # Tombol Hapus
                del_btn = QPushButton("Hapus")
                del_btn.setObjectName("DangerButton")
                del_btn.clicked.connect(
                    lambda _c=False, r=row_idx: self._remove_queue_row(r)
                )
                self.queue_table.setCellWidget(row_idx, self.COL_AKSI, del_btn)
        finally:
            self.queue_table.setUpdatesEnabled(True)

        if select_row is not None and 0 <= select_row < len(self._queue):
            self.queue_table.selectRow(select_row)
        elif self._queue and self.queue_table.currentRow() < 0:
            self.queue_table.selectRow(0)

        self._update_summary()

    def _on_row_unit_changed(self, row_idx: int, new_unit_id: Optional[int]) -> None:
        if not (0 <= row_idx < len(self._queue)):
            return
        old = self._queue[row_idx]
        selected_unit = None
        if new_unit_id is not None:
            for u in old.get("_units") or []:
                if int(u["id"]) == int(new_unit_id):
                    selected_unit = u
                    break
        self._queue[row_idx] = self._build_queue_entry(
            old["_product"],
            old["_tiers"],
            old["_units"],
            selected_unit,
            copies=int(old["copies"]),
        )
        self._render_queue_table(select_row=row_idx)
        self._update_preview()

    def _on_row_copies_changed(self, row_idx: int, value: int) -> None:
        if 0 <= row_idx < len(self._queue):
            self._queue[row_idx]["copies"] = int(value)
            self._update_summary()

    def _remove_queue_row(self, row_idx: int) -> None:
        if 0 <= row_idx < len(self._queue):
            self._queue.pop(row_idx)
            next_sel = min(row_idx, len(self._queue) - 1) if self._queue else None
            self._render_queue_table(select_row=next_sel)
            self._update_preview()

    def _update_summary(self) -> None:
        total_items = len(self._queue)
        total_labels = sum(int(it["copies"]) for it in self._queue)
        preset = label_render_service.get_preset(self._current_preset_key())
        per_page = int(preset["cols"]) * int(preset["rows"])
        pages = (total_labels + per_page - 1) // per_page if total_labels > 0 else 0
        no_bc = sum(1 for it in self._queue if not it["barcode"])

        if total_items == 0:
            self.queue_summary_label.setText("Antrean kosong — klik '+ Tambah Barang...' untuk memilih produk.")
        else:
            extra = f"  •  ({no_bc} tanpa barcode)" if no_bc > 0 else ""
            self.queue_summary_label.setText(
                f"{total_items} barang  •  Total {total_labels} label ({pages} halaman){extra}"
            )

        has_rows = total_items > 0
        self.export_pdf_btn.setEnabled(has_rows)
        self.direct_print_btn.setEnabled(has_rows)

    def _update_preview(self) -> None:
        self._update_summary()
        preset_key = self._current_preset_key()
        preset = label_render_service.get_preset(preset_key)
        opts = self._current_options()

        row = self.queue_table.currentRow()
        if 0 <= row < len(self._queue):
            sample = self._queue[row]
        elif self._queue:
            sample = self._queue[0]
        else:
            sample = {
                "nama": "Contoh Produk Minimarket",
                "barcode": "2000000000017",
                "satuan": "pcs",
                "unit_conversion": 1.0,
                "is_curah": 0,
                "harga_jual": 3500.0,
                "grosir_text": "Grosir ≥10: Rp 3.200",
            }

        pixmap = label_render_service.render_label_preview_pixmap(
            sample,
            preset_key=preset_key,
            options=opts,
            target_width_px=320,
        )
        self.preview_img_label.setPixmap(pixmap)

        bc_info = ""
        if sample.get("barcode"):
            try:
                fmt, _bits = barcode_service.encode_barcode_bars(str(sample["barcode"]))
                bc_info = f"Format Barcode: {fmt}"
            except ValueError:
                bc_info = "Tanpa Barcode"
        else:
            bc_info = "Tanpa Barcode (klik Auto-Isi Barcode Kosong)"

        self.preview_meta_label.setText(
            f"{preset['name']}\n{bc_info}"
        )

    def _handle_add_product(self) -> None:
        dialog = SearchProductDialog(
            initial_keyword="",
            parent=self,
            allow_out_of_stock=True,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.selected_product is not None:
            self.add_product_to_queue(dialog.selected_product, copies=self.bulk_copies_spin.value())

    def _handle_add_category(self) -> None:
        cat_id = self.category_combo.currentData()
        if cat_id is None:
            QMessageBox.information(
                self,
                "Pilih Kategori",
                "Pilih kategori barang di dropdown sebelah kiri terlebih dahulu.",
            )
            return
        products = product_repo.list_products(category_id=int(cat_id), active_only=True, limit=200)
        if not products:
            QMessageBox.information(
                self,
                "Kategori Kosong",
                "Tidak ada produk aktif pada kategori tersebut.",
            )
            return
        for prod in products:
            self.add_product_to_queue(
                prod,
                copies=self.bulk_copies_spin.value(),
                refresh=False,
            )
        self._render_queue_table(select_row=0)
        self._update_preview()

    def _handle_apply_bulk_copies(self) -> None:
        val = int(self.bulk_copies_spin.value())
        for item in self._queue:
            item["copies"] = val
        self._render_queue_table(select_row=max(0, self.queue_table.currentRow()))
        self._update_preview()

    def _handle_clear_queue(self) -> None:
        self._queue.clear()
        self._render_queue_table()
        self._update_preview()

    def _handle_generate_missing_barcodes(self) -> None:
        if not self.is_admin:
            return
        queue_missing_ids = [
            int(it["product_id"]) for it in self._queue if not it["barcode"]
        ]
        if queue_missing_ids:
            target_ids: Optional[list[int]] = queue_missing_ids
            prompt = (
                f"Generate barcode internal EAN-13 otomatis untuk {len(queue_missing_ids)} "
                "produk tanpa barcode di antrean ini?"
            )
        else:
            target_ids = None
            prompt = (
                "Generate barcode internal EAN-13 otomatis untuk SEMUA produk aktif di database "
                "yang belum memiliki barcode?"
            )

        reply = QMessageBox.question(
            self,
            "Auto-Generate Barcode EAN-13",
            prompt,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        res = barcode_service.generate_missing_barcodes(product_ids=target_ids)
        updated_count = int(res["updated_count"])
        if updated_count == 0:
            QMessageBox.information(
                self,
                "Semua Sudah Memiliki Barcode",
                "Tidak ada produk aktif dengan barcode kosong.",
            )
            return

        self.barcodes_generated = True
        updated_map = {int(u["id"]): str(u["barcode"]) for u in res["updated_products"]}
        for item in self._queue:
            pid = int(item["product_id"])
            if pid in updated_map:
                item["_product"]["barcode"] = updated_map[pid]
                if item.get("unit_id") is None:
                    item["barcode"] = updated_map[pid]
        self._render_queue_table(select_row=max(0, self.queue_table.currentRow()))
        self._update_preview()

        QMessageBox.information(
            self,
            "Barcode EAN-13 Berhasil Dibuat",
            f"{updated_count} produk berhasil diberi barcode EAN-13 unik dan tersimpan ke database.",
        )

    def _handle_export_pdf(self) -> None:
        if not self._queue:
            return
        expanded = label_render_service.expand_label_queue(self._queue)
        default_dir = database.get_default_db_path().parent / "labels"
        default_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M")
        preset_key = self._current_preset_key()
        default_file = default_dir / f"label_harga_{preset_key}_{stamp}.pdf"

        target_path, _ = QFileDialog.getSaveFileName(
            self,
            "Simpan PDF Label Harga & Barcode",
            str(default_file),
            "PDF Files (*.pdf)",
        )
        if not target_path:
            return
        if not target_path.lower().endswith(".pdf"):
            target_path += ".pdf"

        try:
            res = label_render_service.export_labels_to_pdf(
                expanded_items=expanded,
                output_path=target_path,
                preset_key=preset_key,
                options=self._current_options(),
            )
        except Exception as exc:  # pragma: no cover
            QMessageBox.critical(self, "Gagal Menyimpan PDF", str(exc))
            return

        reply = QMessageBox.question(
            self,
            "PDF Label Berhasil Disimpan",
            (
                f"Berhasil membuat PDF siap cetak!\n\n"
                f"File: {res['file_path']}\n"
                f"Total Label: {res['total_labels']} label ({res['total_pages']} halaman)\n\n"
                "Buka file PDF sekarang?"
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if reply == QMessageBox.StandardButton.Yes:
            QDesktopServices.openUrl(QUrl.fromLocalFile(res["file_path"]))

    def _handle_direct_print(self) -> None:
        if not self._queue:
            return
        expanded = label_render_service.expand_label_queue(self._queue)
        preset_key = self._current_preset_key()

        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        label_render_service.configure_page_layout(printer, preset_key)

        print_dialog = QPrintDialog(printer, self)
        print_dialog.setWindowTitle("Cetak Label Harga & Barcode")
        if print_dialog.exec() != QDialog.DialogCode.Accepted:
            return

        try:
            total_pages = label_render_service.render_labels_to_device(
                printer,
                expanded_items=expanded,
                preset_key=preset_key,
                options=self._current_options(),
            )
        except Exception as exc:  # pragma: no cover
            QMessageBox.critical(self, "Gagal Mencetak Label", str(exc))
            return

        QMessageBox.information(
            self,
            "Label Dikirim ke Printer",
            f"Berhasil mengirim {len(expanded)} label ({total_pages} halaman) ke printer.",
        )
