"""Layanan import data produk dari Excel (.xlsx) & CSV (.csv) serta generator template Excel.

Dirancang agar mudah membaca ekspor daftar barang dari berbagai aplikasi kasir lain
(SID Retail PRO, iPOS 5, Kasir Pintar, atau tabel Excel manual) melalui pemetaan
alias nama kolom otomatis.
"""

from contextlib import closing
import csv
from datetime import datetime
import gc
from pathlib import Path
import re
from typing import Any, Callable, Optional, Union

from src import database

DbPath = Optional[Union[str, Path]]
ProgressCallback = Callable[[int, int, str], None]
CancelCheck = Callable[[], bool]


class ImportCancelledError(Exception):
    """Dilempar bila pengguna membatalkan proses pembacaan atau import file besar."""

# Alias nama kolom fleksibel (semua dinormalisasi ke lowercase tanpa simbol berlebih)
_COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "barcode": (
        "barcode",
        "kode",
        "kode barang",
        "kode brg",
        "kd barang",
        "kd brg",
        "kode item",
        "kode produk",
        "no barcode",
        "id barang",
        "sku",
        "plu",
        "kode barcode",
    ),
    "nama": (
        "nama",
        "nama barang",
        "nama brg",
        "nm barang",
        "nm brg",
        "nama produk",
        "nama item",
        "barang",
        "produk",
        "item",
        "uraian",
        "deskripsi",
    ),
    "kategori": (
        "kategori",
        "category",
        "jenis",
        "departemen",
        "grup",
        "group",
        "golongan",
    ),
    "satuan": (
        "satuan",
        "sat",
        "unit",
        "uom",
        "satuan jual",
    ),
    "is_curah": (
        "is curah",
        "curah",
        "timbangan",
        "desimal",
        "barang curah",
        "tipe",
    ),
    "harga_beli": (
        "harga beli",
        "hrg beli",
        "h beli",
        "hpp",
        "harga pokok",
        "modal",
        "beli",
        "cost",
        "harga modal",
        "hrg modal",
    ),
    "harga_jual": (
        "harga jual",
        "hrg jual",
        "h jual",
        "harga",
        "jual",
        "harga eceran",
        "hrg eceran",
        "harga ecer",
        "eceran",
        "harga retail",
        "harga normal",
        "price",
        "harga satuan",
    ),
    "stok": (
        "stok",
        "stock",
        "qty",
        "qty stok",
        "jumlah",
        "jml",
        "jml stok",
        "saldo",
        "sisa",
        "sisa stok",
        "stok akhir",
        "stok awal",
    ),
    "stok_minimum": (
        "stok minimum",
        "stok min",
        "min stok",
        "minimum",
        "batas minimum",
        "min stock",
    ),
    "grosir": (
        "grosir",
        "harga grosir",
        "tiers",
        "tier grosir",
    ),
}

_SUMMARY_ROW_LABELS = frozenset(
    {"total", "grand total", "subtotal", "jumlah total", "total keseluruhan"}
)


def _now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _normalize_header(raw: Any) -> str:
    text = str(raw or "").strip().lower()
    text = re.sub(r"[_\-/\.]+", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text


def _clean_pdf_cell(raw: Any) -> str:
    if raw is None:
        return ""
    text = str(raw).replace("\r", " ").replace("\n", " ").replace("\t", " ")
    return re.sub(r"\s+", " ", text).strip()


def _parse_number(
    raw: Any,
    default: float = 0.0,
    is_currency: bool = False,
) -> float:
    """Mengubah nilai angka Excel/CSV/PDF (termasuk 'Rp 15.000', '12,5', '0.250') menjadi float."""
    if raw is None:
        return default
    if isinstance(raw, bool):
        raise ValueError(f"Nilai angka tidak valid: {raw!r}")
    if isinstance(raw, (int, float)):
        return float(raw)

    text = str(raw).strip()
    if not text or text == "-":
        return default

    # Hapus prefiks mata uang dan spasi
    cleaned = re.sub(r"(?i)rp\.?", "", text).replace(" ", "")

    # Deteksi pemisah ribuan Indonesia (mis. "15.000" atau "1.250.000") vs desimal ("0.250" / "1,5")
    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        parts = cleaned.split(",")
        if (
            is_currency
            and len(parts) == 2
            and len(parts[1]) == 3
            and parts[0].lstrip("-").isdigit()
            and parts[0].lstrip("-") != "0"
        ):
            cleaned = "".join(parts)
        else:
            cleaned = cleaned.replace(",", ".")
    elif "." in cleaned:
        parts = cleaned.split(".")
        if len(parts) > 2:
            # Contoh: "1.250.000"
            cleaned = "".join(parts)
        elif (
            is_currency
            and len(parts) == 2
            and len(parts[1]) == 3
            and parts[0].lstrip("-").isdigit()
            and parts[0].lstrip("-") != "0"
        ):
            # Contoh harga: "15.000" atau "2.500" (bukan "0.250" atau qty curah "1.500")
            cleaned = "".join(parts)

    try:
        return float(cleaned)
    except ValueError as exc:
        raise ValueError(f"Format angka tidak valid: {raw!r}") from exc


def _parse_is_curah(raw: Any) -> int:
    if raw is None:
        return 0
    if isinstance(raw, bool):
        return 1 if raw else 0
    if isinstance(raw, (int, float)):
        return 1 if int(raw) == 1 else 0

    text = str(raw).strip().lower()
    if text in ("1", "ya", "yes", "true", "curah", "timbangan", "desimal", "y"):
        return 1
    return 0


def _parse_grosir_string(raw: Any) -> list[tuple[float, float]]:
    """Mem-parsing format ringkas grosir seperti '10:2700; 24:2500' atau '10=2700|24=2500'."""
    if raw is None:
        return []
    text = str(raw).strip()
    if not text or text == "-":
        return []

    tiers: list[tuple[float, float]] = []
    for chunk in re.split(r"[;|,\n]+", text):
        part = chunk.strip()
        if not part:
            continue
        match = re.split(r"[:=]", part, maxsplit=1)
        if len(match) != 2:
            raise ValueError(f"Format kolom grosir tidak valid: '{part}' (gunakan contoh '10:2700;24:2500').")
        min_qty = _parse_number(match[0].replace(">=", "").replace("≥", ""), is_currency=False)
        harga = _parse_number(match[1], is_currency=True)
        if min_qty <= 0 or harga < 0:
            raise ValueError(f"Nilai tier grosir tidak valid: '{part}'.")
        tiers.append((min_qty, harga))
    return tiers


def _map_headers(raw_headers: list[Any]) -> tuple[dict[str, int], list[tuple[int, int]]]:
    """Memetakan indeks header Excel/CSV/PDF ke field produk & pasangan kolom grosir."""
    normalized = [_normalize_header(h) for h in raw_headers]
    col_map: dict[str, int] = {}

    for canonical, aliases in _COLUMN_ALIASES.items():
        for idx, hdr in enumerate(normalized):
            if hdr in aliases and canonical not in col_map:
                col_map[canonical] = idx
                break

    # Deteksi pasangan kolom opsional: grosir_min_1 / grosir_harga_1, dst.
    tier_pairs: list[tuple[int, int]] = []
    for slot in ("1", "2", "3", ""):
        suffix = f" {slot}" if slot else ""
        min_aliases = {f"grosir min{suffix}", f"min grosir{suffix}", f"min qty{suffix}"}
        price_aliases = {f"grosir harga{suffix}", f"harga grosir{suffix}"}
        min_idx = next((i for i, h in enumerate(normalized) if h in min_aliases), None)
        price_idx = next((i for i, h in enumerate(normalized) if h in price_aliases), None)
        if min_idx is not None and price_idx is not None:
            tier_pairs.append((min_idx, price_idx))

    return col_map, tier_pairs


def _find_header_row(raw_rows: list[list[Any]], scan_limit: int = 25) -> Optional[tuple[int, dict[str, int], list[tuple[int, int]]]]:
    """Mencari baris header pertama yang memiliki kolom nama produk yang dikenali."""
    non_empty_seen = 0
    for idx, candidate in enumerate(raw_rows):
        if not any(str(c or "").strip() for c in candidate):
            continue
        non_empty_seen += 1
        c_map, t_pairs = _map_headers(candidate)
        if "nama" in c_map:
            return idx, c_map, t_pairs
        if non_empty_seen >= scan_limit:
            break
    return None


def _extract_page_by_strategy(page: Any, strategy: str) -> list[list[str]]:
    """Mengekstrak baris dari 1 halaman PDF menggunakan strategi tunggal yang sudah terpilih."""
    rows: list[list[str]] = []
    if strategy == "bordered":
        for table in page.extract_tables() or []:
            for row in table:
                if not row:
                    continue
                cleaned = [_clean_pdf_cell(c) for c in row]
                if any(cleaned):
                    rows.append(cleaned)
    elif strategy == "text_table":
        for table in (
            page.extract_tables(
                table_settings={
                    "vertical_strategy": "text",
                    "horizontal_strategy": "text",
                }
            )
            or []
        ):
            for row in table:
                if not row:
                    continue
                cleaned = [_clean_pdf_cell(c) for c in row]
                if any(cleaned):
                    rows.append(cleaned)
    else:  # spaced_text
        layout_text = page.extract_text(layout=True) or ""
        for line in layout_text.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            cols = [c.strip() for c in re.split(r"\s{2,}", stripped) if c.strip()]
            if len(cols) >= 2:
                rows.append(cols)
    return rows


def _extract_pdf_rows(
    file_path: Path,
    progress_callback: Optional[ProgressCallback] = None,
    cancel_check: Optional[CancelCheck] = None,
) -> list[list[Any]]:
    """Mengekstrak tabel barang dari file PDF secara hemat RAM (probe 3 halaman -> stream 1 strategi)."""
    try:
        import pdfplumber  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ImportError(
            "Library 'pdfplumber' belum terpasang. Jalankan 'pip install pdfplumber'."
        ) from exc

    bordered_probe: list[list[str]] = []
    spaced_probe: list[list[str]] = []
    text_probe: list[list[str]] = []
    any_text_found = False

    with pdfplumber.open(str(file_path)) as pdf:
        total_pages = len(pdf.pages)
        if total_pages == 0:
            raise ValueError("File PDF tidak memiliki halaman.")

        probe_limit = min(3, total_pages)
        for idx in range(probe_limit):
            if cancel_check is not None and cancel_check():
                raise ImportCancelledError("Pembacaan file PDF dibatalkan.")
            page = pdf.pages[idx]
            try:
                raw_text = (page.extract_text() or "").strip()
                if raw_text:
                    any_text_found = True

                bordered_probe.extend(_extract_page_by_strategy(page, "bordered"))
                spaced_probe.extend(_extract_page_by_strategy(page, "spaced_text"))
                # Strategi text_table paling berat CPU; hanya jalankan saat probe jika bordered belum lengkap
                if not bordered_probe or _find_header_row(bordered_probe, scan_limit=30) is None:
                    text_probe.extend(_extract_page_by_strategy(page, "text_table"))
            finally:
                if hasattr(page, "flush_cache"):
                    page.flush_cache()

            if progress_callback is not None:
                progress_callback(
                    idx + 1,
                    total_pages,
                    f"Mendeteksi format tabel PDF (halaman {idx + 1}/{total_pages})...",
                )

        if not any_text_found and not bordered_probe:
            raise ValueError(
                "File PDF ini tidak mengandung teks (kemungkinan berupa foto atau hasil scan kertas). "
                "Gunakan PDF hasil ekspor langsung dari aplikasi kasir sebelumnya, atau konversi ke Excel (.xlsx) terlebih dahulu."
            )

        # Pilih 1 strategi pemenang dari hasil probe agar halaman berikutnya 3-4x lebih cepat & hemat RAM
        candidates: list[tuple[str, list[list[str]]]] = [
            ("bordered", bordered_probe),
            ("spaced_text", spaced_probe),
            ("text_table", text_probe),
        ]
        chosen_strategy = "bordered"
        chosen_rows: list[list[str]] = []
        best_score = (-1, -1)

        for strat_name, cand_rows in candidates:
            if not cand_rows:
                continue
            found = _find_header_row(cand_rows, scan_limit=30)
            if found is None:
                continue
            hdr_idx, c_map, _ = found
            data_count = max(0, len(cand_rows) - hdr_idx - 1)
            score = (len(c_map), data_count)
            if score > best_score:
                best_score = score
                chosen_strategy = strat_name
                chosen_rows = cand_rows

        if not chosen_rows:
            for strat_name, cand_rows in candidates:
                if cand_rows:
                    chosen_strategy = strat_name
                    chosen_rows = cand_rows
                    break

        # Bebaskan memori kandidat probe yang tidak terpilih
        bordered_probe = []
        spaced_probe = []
        text_probe = []

        # Stream sisa halaman menggunakan strategi pemenang + flush_cache setiap halaman
        for idx in range(probe_limit, total_pages):
            if cancel_check is not None and cancel_check():
                raise ImportCancelledError("Pembacaan file PDF dibatalkan.")
            page = pdf.pages[idx]
            try:
                chosen_rows.extend(_extract_page_by_strategy(page, chosen_strategy))
            finally:
                if hasattr(page, "flush_cache"):
                    page.flush_cache()

            if (idx + 1) % 25 == 0:
                gc.collect()

            if progress_callback is not None:
                progress_callback(
                    idx + 1,
                    total_pages,
                    f"Membaca PDF halaman {idx + 1}/{total_pages} ({len(chosen_rows)} baris)...",
                )

    return chosen_rows


def _read_text_with_fallback(file_path: Path) -> str:
    """Membaca file CSV dengan UTF-8 lalu fallback ke cp1252/latin-1 (ekspor Excel Windows)."""
    raw_bytes = file_path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw_bytes.decode("latin-1", errors="replace")


def _read_raw_rows(
    file_path: Path,
    progress_callback: Optional[ProgressCallback] = None,
    cancel_check: Optional[CancelCheck] = None,
) -> list[list[Any]]:
    suffix = file_path.suffix.lower()
    if suffix == ".xlsx":
        try:
            import openpyxl  # type: ignore[import-not-found]
        except ImportError as exc:
            raise ImportError(
                "Library 'openpyxl' belum terpasang. Jalankan 'pip install openpyxl'."
            ) from exc

        wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
        try:
            sheet = wb.active
            total_est = int(getattr(sheet, "max_row", 0) or 0)
            raw_rows: list[list[Any]] = []
            for idx, row in enumerate(sheet.iter_rows(values_only=True), start=1):
                if cancel_check is not None and idx % 500 == 0 and cancel_check():
                    raise ImportCancelledError("Pembacaan file Excel dibatalkan.")
                raw_rows.append(list(row))
                if progress_callback is not None and idx % 500 == 0:
                    progress_callback(
                        idx,
                        max(total_est, idx),
                        f"Membaca Excel baris ke-{idx:,}...",
                    )
            return raw_rows
        finally:
            wb.close()

    if suffix in (".csv", ".txt"):
        if progress_callback is not None:
            progress_callback(0, 0, "Membaca file CSV...")
        content = _read_text_with_fallback(file_path)
        lines = content.splitlines()
        sample_lines = [ln for ln in lines[:20] if ln.strip()]
        delimiter = ","
        best_score = 0
        for candidate in (";", ",", "\t"):
            counts = [ln.count(candidate) for ln in sample_lines if ln.count(candidate) > 0]
            if not counts:
                continue
            # Skor berdasarkan jumlah baris berkolom dan konsistensi jumlah delimiter
            score = len(counts) * max(counts)
            if score > best_score:
                best_score = score
                delimiter = candidate
        reader = csv.reader(lines, delimiter=delimiter)
        return [list(row) for row in reader]

    if suffix == ".pdf":
        return _extract_pdf_rows(
            file_path,
            progress_callback=progress_callback,
            cancel_check=cancel_check,
        )

    raise ValueError(
        f"Format file '{suffix}' belum didukung. Gunakan file Excel (.xlsx), CSV (.csv), atau PDF (.pdf)."
    )


def parse_excel_or_csv(
    file_path: Union[str, Path],
    progress_callback: Optional[ProgressCallback] = None,
    cancel_check: Optional[CancelCheck] = None,
) -> dict:
    """Membaca & memvalidasi baris produk dari file ``.xlsx``, ``.csv``, atau ``.pdf``.

    Returns:
        Dict berisi ``rows`` (daftar produk tervalidasi siap simpan),
        ``errors`` (daftar dict ``row`` & ``message``), serta ``detected_columns``.
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"File import tidak ditemukan: {path}")

    raw_rows = _read_raw_rows(
        path,
        progress_callback=progress_callback,
        cancel_check=cancel_check,
    )
    if not raw_rows:
        raise ValueError("File kosong atau tidak berisi data tabel.")

    found = _find_header_row(raw_rows, scan_limit=30)
    if found is None:
        if not any(any(str(c or "").strip() for c in r) for r in raw_rows):
            raise ValueError("Header kolom tidak ditemukan di dalam file.")
        raise ValueError(
            "Kolom nama produk tidak ditemukan. Pastikan ada header seperti "
            "'nama', 'nama_barang', atau 'nama_produk'."
        )

    header_row_idx, col_map, tier_pairs = found

    parsed_rows: list[dict] = []
    errors: list[dict] = []

    def _cell(row: list[Any], field: str) -> Any:
        idx = col_map.get(field)
        if idx is None or idx >= len(row):
            return None
        return row[idx]

    nama_header_aliases = set(_COLUMN_ALIASES["nama"])
    data_slice = raw_rows[header_row_idx + 1 :]
    total_data = len(data_slice)

    for rel_idx, row in enumerate(data_slice):
        offset = header_row_idx + 2 + rel_idx
        if cancel_check is not None and rel_idx % 500 == 0 and cancel_check():
            raise ImportCancelledError("Validasi data dibatalkan.")
        if progress_callback is not None and rel_idx % 500 == 0 and total_data > 0:
            progress_callback(
                rel_idx + 1,
                total_data,
                f"Memvalidasi baris {rel_idx + 1:,}/{total_data:,}...",
            )

        if not any(str(c or "").strip() for c in row):
            continue

        raw_nama_check = _normalize_header(_cell(row, "nama"))
        # Lewati header tabel berulang di halaman 2, 3, dst. pada file PDF multi-halaman
        if raw_nama_check in nama_header_aliases:
            row_map, _ = _map_headers(row)
            if len(row_map) >= 2:
                continue
        # Lewati baris ringkasan/footer laporan (mis. "Total", "Halaman 1 dari 3")
        if raw_nama_check in _SUMMARY_ROW_LABELS or raw_nama_check.startswith(("halaman ", "page ")):
            continue

        try:
            raw_nama = _cell(row, "nama")
            nama = str(raw_nama or "").strip()
            if not nama:
                raise ValueError("Nama barang kosong.")

            raw_barcode = _cell(row, "barcode")
            barcode: Optional[str]
            if raw_barcode is None or str(raw_barcode).strip() == "":
                barcode = None
            elif isinstance(raw_barcode, float) and raw_barcode.is_integer():
                barcode = str(int(raw_barcode))
            else:
                barcode = str(raw_barcode).strip()

            kategori = str(_cell(row, "kategori") or "").strip() or None
            satuan = str(_cell(row, "satuan") or "pcs").strip() or "pcs"
            is_curah = _parse_is_curah(_cell(row, "is_curah"))

            harga_beli = _parse_number(_cell(row, "harga_beli"), default=0.0, is_currency=True)
            harga_jual = _parse_number(_cell(row, "harga_jual"), default=0.0, is_currency=True)
            stok = _parse_number(_cell(row, "stok"), default=0.0, is_currency=False)
            stok_minimum = _parse_number(_cell(row, "stok_minimum"), default=5.0, is_currency=False)

            if harga_beli < 0 or harga_jual < 0 or stok < 0 or stok_minimum < 0:
                raise ValueError("Harga dan stok tidak boleh bernilai negatif.")
            if is_curah == 0 and not float(stok).is_integer():
                raise ValueError(
                    f"Stok desimal ({stok}) tidak valid untuk barang non-curah '{nama}'. "
                    "Isi kolom is_curah=1 jika barang timbangan/curah."
                )

            tiers: list[tuple[float, float]] = []
            if "grosir" in col_map:
                tiers.extend(_parse_grosir_string(_cell(row, "grosir")))
            for min_idx, price_idx in tier_pairs:
                m_val = row[min_idx] if min_idx < len(row) else None
                p_val = row[price_idx] if price_idx < len(row) else None
                if str(m_val or "").strip() and str(p_val or "").strip():
                    mq = _parse_number(m_val, is_currency=False)
                    hp = _parse_number(p_val, is_currency=True)
                    if mq <= 0 or hp < 0:
                        raise ValueError("Nilai kolom grosir_min / grosir_harga tidak valid.")
                    tiers.append((mq, hp))

            # Deduplikasi tier berdasarkan min_qty
            unique_tiers: dict[float, float] = {}
            for mq, hp in tiers:
                unique_tiers[mq] = hp

            parsed_rows.append(
                {
                    "row_number": offset,
                    "barcode": barcode,
                    "nama": nama,
                    "kategori": kategori,
                    "satuan": satuan,
                    "is_curah": is_curah,
                    "harga_beli": round(harga_beli, 2),
                    "harga_jual": round(harga_jual, 2),
                    "stok": round(stok, 4),
                    "stok_minimum": round(stok_minimum, 4),
                    "tiers": sorted(unique_tiers.items()),
                }
            )
        except ValueError as exc:
            errors.append({"row": offset, "message": str(exc)})

    return {
        "rows": parsed_rows,
        "errors": errors,
        "detected_columns": sorted(col_map.keys()),
    }


def import_parsed_rows(
    parsed: dict,
    user_id: int,
    on_duplicate: str = "update",
    source_name: str = "import",
    db_path: DbPath = None,
    progress_callback: Optional[ProgressCallback] = None,
    cancel_check: Optional[CancelCheck] = None,
) -> dict:
    """Menyimpan hasil ``parse_excel_or_csv()`` ke SQLite secara atomik & cepat O(N).

    Menggunakan peta cache in-memory untuk kategori, barcode, dan nama produk sehingga
    import 10.000+ barang selesai dalam hitungan detik tanpa query scan berulang.
    """
    if on_duplicate not in ("update", "skip"):
        raise ValueError("on_duplicate harus 'update' atau 'skip'.")

    rows = parsed["rows"]
    errors = list(parsed["errors"])
    total_to_write = len(rows)

    inserted = 0
    updated = 0
    skipped = 0
    now_str = _now_str()

    with closing(database.get_connection(db_path)) as conn:
        with conn:
            category_rows = conn.execute("SELECT id, nama_kategori FROM categories;").fetchall()
            category_map: dict[str, int] = {
                str(r["nama_kategori"]).strip().lower(): int(r["id"]) for r in category_rows
            }

            # Muat indeks produk eksisting sekali saja (hilangkan N+1 & full table scan LOWER(nama))
            existing_rows = conn.execute(
                "SELECT id, barcode, nama, stok FROM products;"
            ).fetchall()
            barcode_map: dict[str, tuple[int, float]] = {}
            name_map: dict[str, tuple[int, float]] = {}
            for er in existing_rows:
                pid_val = int(er["id"])
                stok_val = float(er["stok"])
                bc = er["barcode"]
                if bc is not None and str(bc).strip():
                    barcode_map[str(bc).strip()] = (pid_val, stok_val)
                nm = str(er["nama"] or "").strip().lower()
                if nm and nm not in name_map:
                    name_map[nm] = (pid_val, stok_val)

            for idx, item in enumerate(rows, start=1):
                if cancel_check is not None and idx % 200 == 0 and cancel_check():
                    raise ImportCancelledError("Proses simpan ke database dibatalkan.")
                if progress_callback is not None and (idx == 1 or idx % 200 == 0 or idx == total_to_write):
                    progress_callback(
                        idx,
                        total_to_write,
                        f"Menyimpan barang ke database ({idx:,}/{total_to_write:,})...",
                    )

                category_id: Optional[int] = None
                if item["kategori"]:
                    cat_key = item["kategori"].strip().lower()
                    if cat_key not in category_map:
                        cursor = conn.execute(
                            "INSERT OR IGNORE INTO categories (nama_kategori) VALUES (?);",
                            (item["kategori"].strip(),),
                        )
                        if cursor.lastrowid:
                            category_map[cat_key] = int(cursor.lastrowid)
                        else:
                            cat_row = conn.execute(
                                "SELECT id FROM categories WHERE LOWER(nama_kategori) = ?;",
                                (cat_key,),
                            ).fetchone()
                            if cat_row is not None:
                                category_map[cat_key] = int(cat_row["id"])
                    category_id = category_map.get(cat_key)

                # Cari produk eksisting dari cache O(1) (barcode prioritas, lalu nama)
                bc_key = item["barcode"]
                nm_key = item["nama"].strip().lower()
                existing_info: Optional[tuple[int, float]] = None
                if bc_key is not None:
                    existing_info = barcode_map.get(bc_key)
                else:
                    existing_info = name_map.get(nm_key)

                if existing_info is not None:
                    if on_duplicate == "skip":
                        skipped += 1
                        continue

                    pid, old_stok = existing_info
                    new_stok = float(item["stok"])

                    conn.execute(
                        """
                        UPDATE products
                        SET nama = ?, category_id = COALESCE(?, category_id),
                            satuan = ?, is_curah = ?, harga_beli = ?, harga_jual = ?,
                            stok = ?, stok_minimum = ?, is_active = 1, updated_at = ?
                        WHERE id = ?;
                        """,
                        (
                            item["nama"],
                            category_id,
                            item["satuan"],
                            item["is_curah"],
                            item["harga_beli"],
                            item["harga_jual"],
                            new_stok,
                            item["stok_minimum"],
                            now_str,
                            pid,
                        ),
                    )
                    if item["tiers"]:
                        conn.execute("DELETE FROM product_tiers WHERE product_id = ?;", (pid,))
                        conn.executemany(
                            """
                            INSERT INTO product_tiers (product_id, min_qty, harga_satuan)
                            VALUES (?, ?, ?);
                            """,
                            [(pid, mq, hp) for mq, hp in item["tiers"]],
                        )

                    diff_stok = round(new_stok - old_stok, 4)
                    if diff_stok != 0:
                        conn.execute(
                            """
                            INSERT INTO stock_movements (product_id, tipe, qty, keterangan, user_id, created_at)
                            VALUES (?, 'opname', ?, ?, ?, ?);
                            """,
                            (pid, diff_stok, f"Import update ({source_name})", user_id, now_str),
                        )

                    if bc_key is not None:
                        barcode_map[bc_key] = (pid, new_stok)
                    name_map[nm_key] = (pid, new_stok)
                    updated += 1
                else:
                    cursor = conn.execute(
                        """
                        INSERT INTO products (
                            barcode, nama, category_id, satuan, is_curah,
                            harga_beli, harga_jual, stok, stok_minimum, is_active, updated_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?);
                        """,
                        (
                            bc_key,
                            item["nama"],
                            category_id,
                            item["satuan"],
                            item["is_curah"],
                            item["harga_beli"],
                            item["harga_jual"],
                            item["stok"],
                            item["stok_minimum"],
                            now_str,
                        ),
                    )
                    pid = int(cursor.lastrowid)
                    if item["tiers"]:
                        conn.executemany(
                            """
                            INSERT OR IGNORE INTO product_tiers (product_id, min_qty, harga_satuan)
                            VALUES (?, ?, ?);
                            """,
                            [(pid, mq, hp) for mq, hp in item["tiers"]],
                        )
                    if item["stok"] > 0:
                        conn.execute(
                            """
                            INSERT INTO stock_movements (product_id, tipe, qty, keterangan, user_id, created_at)
                            VALUES (?, 'masuk', ?, ?, ?, ?);
                            """,
                            (pid, item["stok"], f"Import baru ({source_name})", user_id, now_str),
                        )

                    if bc_key is not None:
                        barcode_map[bc_key] = (pid, float(item["stok"]))
                    if nm_key:
                        name_map[nm_key] = (pid, float(item["stok"]))
                    inserted += 1

    return {
        "total_rows": len(rows) + len(errors),
        "inserted": inserted,
        "updated": updated,
        "skipped": skipped,
        "errors": errors,
        "detected_columns": parsed["detected_columns"],
    }


def import_products_from_file(
    file_path: Union[str, Path],
    user_id: int,
    on_duplicate: str = "update",
    db_path: DbPath = None,
    progress_callback: Optional[ProgressCallback] = None,
    cancel_check: Optional[CancelCheck] = None,
) -> dict:
    """Mengimpor data produk dari Excel/CSV/PDF ke database SQLite secara atomik.

    Args:
        file_path: Path file ``.xlsx``, ``.csv``, atau ``.pdf``.
        user_id: ID operator yang melakukan import (untuk log ``stock_movements``).
        on_duplicate: ``'update'`` (perbarui barang yang sudah ada) atau ``'skip'`` (lewati).
        db_path: Opsional path database target.
    """
    if on_duplicate not in ("update", "skip"):
        raise ValueError("on_duplicate harus 'update' atau 'skip'.")

    parsed = parse_excel_or_csv(
        file_path,
        progress_callback=progress_callback,
        cancel_check=cancel_check,
    )
    return import_parsed_rows(
        parsed=parsed,
        user_id=user_id,
        on_duplicate=on_duplicate,
        source_name=Path(file_path).name,
        db_path=db_path,
        progress_callback=progress_callback,
        cancel_check=cancel_check,
    )



def create_import_template(output_path: Union[str, Path]) -> Path:
    """Membuat file template Excel (.xlsx) siap isi untuk import produk toko lain."""
    try:
        import openpyxl  # type: ignore[import-not-found]
        from openpyxl.styles import Alignment, Font, PatternFill  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ImportError(
            "Library 'openpyxl' belum terpasang. Jalankan 'pip install openpyxl'."
        ) from exc

    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Data_Produk"

    headers = [
        "barcode",
        "nama_barang",
        "kategori",
        "satuan",
        "is_curah",
        "harga_beli",
        "harga_jual",
        "stok",
        "stok_minimum",
        "grosir",
    ]
    ws.append(headers)

    header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")

    samples = [
        ["8991002101122", "Kopi Kapal Api 65g", "Makanan & Minuman", "pcs", 0, 5200, 6500, 48, 10, "10:6000;24:5700"],
        ["8991002102233", "Teh Celup Box 25s", "Makanan & Minuman", "box", 0, 6000, 7500, 30, 5, "12:7000"],
        ["CURAH-TELUR01", "Telur Ayam Negeri Curah", "Sembako & Curah", "kg", 1, 25000, 28500, 18.5, 5, "5:27500"],
    ]
    for row in samples:
        ws.append(row)

    widths = [18, 28, 22, 10, 10, 14, 14, 10, 14, 22]
    for idx, width in enumerate(widths, start=1):
        col_letter = openpyxl.utils.get_column_letter(idx)
        ws.column_dimensions[col_letter].width = width

    guide = wb.create_sheet("Petunjuk")
    guide_rows = [
        ["PETUNJUK IMPORT DATA BARANG DARI EXCEL / APLIKASI LAIN"],
        ["1. Kolom wajib minimal adalah 'nama_barang' (atau 'nama' / 'nama_produk')."],
        ["2. Nama kolom dari aplikasi lain (mis. 'kode_barang', 'hpp', 'harga', 'qty') otomatis dikenali."],
        ["3. Isi 'is_curah' dengan 1 (atau 'Ya') untuk barang timbangan/desimal (kg/liter), 0 untuk barang satuan."],
        ["4. Kolom 'grosir' bersifat opsional, format: 'min_qty:harga;min_qty2:harga2' (contoh: 10:6000;24:5700)."],
        ["5. Jika barcode sudah terdaftar, pilih mode 'Perbarui' untuk update harga/stok atau 'Lewati' saat import."],
    ]
    for grow in guide_rows:
        guide.append(grow)
    guide.column_dimensions["A"].width = 90

    wb.save(dest)
    return dest


def export_parsed_rows_to_excel(
    parsed_rows: list[dict],
    output_path: Union[str, Path],
) -> Path:
    """Menyimpan hasil pembacaan tabel (mis. dari file PDF) ke file Excel (.xlsx) agar mudah diedit."""
    try:
        import openpyxl  # type: ignore[import-not-found]
        from openpyxl.styles import Alignment, Font, PatternFill  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ImportError(
            "Library 'openpyxl' belum terpasang. Jalankan 'pip install openpyxl'."
        ) from exc

    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Hasil_Baca_Data"

    headers = [
        "barcode",
        "nama_barang",
        "kategori",
        "satuan",
        "is_curah",
        "harga_beli",
        "harga_jual",
        "stok",
        "stok_minimum",
        "grosir",
    ]
    ws.append(headers)

    header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")

    for item in parsed_rows:
        tiers_str = ";".join(f"{mq:g}:{hp:g}" for mq, hp in (item.get("tiers") or []))
        ws.append(
            [
                item.get("barcode") or "",
                item.get("nama") or "",
                item.get("kategori") or "",
                item.get("satuan") or "pcs",
                int(item.get("is_curah", 0)),
                float(item.get("harga_beli", 0.0)),
                float(item.get("harga_jual", 0.0)),
                float(item.get("stok", 0.0)),
                float(item.get("stok_minimum", 5.0)),
                tiers_str,
            ]
        )

    widths = [18, 30, 20, 10, 10, 14, 14, 10, 14, 22]
    for idx, width in enumerate(widths, start=1):
        col_letter = openpyxl.utils.get_column_letter(idx)
        ws.column_dimensions[col_letter].width = width

    wb.save(dest)
    return dest

