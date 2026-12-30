"""Layanan generator barcode internal (EAN-13) & encoder garis vektor (EAN-13 & Code128-B)."""

from contextlib import closing
from pathlib import Path
import random
from typing import Optional, Sequence, Union

from src import database

DbPath = Optional[Union[str, Path]]

# === Tabel Standar GS1 EAN-13 (masing-masing 7 modul) ===
_EAN13_L_CODES = (
    "0001101",  # 0
    "0011001",  # 1
    "0010011",  # 2
    "0111101",  # 3
    "0100011",  # 4
    "0110001",  # 5
    "0101111",  # 6
    "0111011",  # 7
    "0110111",  # 8
    "0001011",  # 9
)

_EAN13_G_CODES = (
    "0100111",  # 0
    "0110011",  # 1
    "0011011",  # 2
    "0100001",  # 3
    "0011101",  # 4
    "0111001",  # 5
    "0000101",  # 6
    "0010001",  # 7
    "0001001",  # 8
    "0010111",  # 9
)

_EAN13_R_CODES = (
    "1110010",  # 0
    "1100110",  # 1
    "1101100",  # 2
    "1000010",  # 3
    "1011100",  # 4
    "1001110",  # 5
    "1010000",  # 6
    "1000100",  # 7
    "1001000",  # 8
    "1110100",  # 9
)

_EAN13_PARITY = (
    "LLLLLL",  # 0
    "LLGLGG",  # 1
    "LLGGLG",  # 2
    "LLGGGL",  # 3
    "LGLLGG",  # 4
    "LGGLLG",  # 5
    "LGGGLL",  # 6
    "LGLGLG",  # 7
    "LGLGGL",  # 8
    "LGGLGL",  # 9
)

# === Tabel Standar ISO/IEC 15417 Code 128 (simbol 0..105 = 11 modul, simbol 106 STOP = 13 modul) ===
_CODE128_PATTERNS = (
    "11011001100",  # 0   ' '
    "11001101100",  # 1   '!'
    "11001100110",  # 2   '"'
    "10010011000",  # 3   '#'
    "10010001100",  # 4   '$'
    "10001001100",  # 5   '%'
    "10011001000",  # 6   '&'
    "10011000100",  # 7   "'"
    "10001100100",  # 8   '('
    "11001001000",  # 9   ')'
    "11001000100",  # 10  '*'
    "11000100100",  # 11  '+'
    "10110011100",  # 12  ','
    "10011011100",  # 13  '-'
    "10011001110",  # 14  '.'
    "10111001100",  # 15  '/'
    "10011101100",  # 16  '0'
    "10011100110",  # 17  '1'
    "11001110010",  # 18  '2'
    "11001011100",  # 19  '3'
    "11001001110",  # 20  '4'
    "11011100100",  # 21  '5'
    "11001110100",  # 22  '6'
    "11101101110",  # 23  '7'
    "11101001100",  # 24  '8'
    "11100101100",  # 25  '9'
    "11100100110",  # 26  ':'
    "11101100100",  # 27  ';'
    "11100110100",  # 28  '<'
    "11100110010",  # 29  '='
    "11011011000",  # 30  '>'
    "11011000110",  # 31  '?'
    "11000110110",  # 32  '@'
    "10100011000",  # 33  'A'
    "10001011000",  # 34  'B'
    "10001000110",  # 35  'C'
    "10110001000",  # 36  'D'
    "10001101000",  # 37  'E'
    "10001100010",  # 38  'F'
    "11010001000",  # 39  'G'
    "11000101000",  # 40  'H'
    "11000100010",  # 41  'I'
    "10110111000",  # 42  'J'
    "10110001110",  # 43  'K'
    "10001101110",  # 44  'L'
    "10111011000",  # 45  'M'
    "10111000110",  # 46  'N'
    "10001110110",  # 47  'O'
    "11101110110",  # 48  'P'
    "11010001110",  # 49  'Q'
    "11000101110",  # 50  'R'
    "11011101000",  # 51  'S'
    "11011100010",  # 52  'T'
    "11011101110",  # 53  'U'
    "11101011000",  # 54  'V'
    "11101000110",  # 55  'W'
    "11100010110",  # 56  'X'
    "11101101000",  # 57  'Y'
    "11101100010",  # 58  'Z'
    "11100011010",  # 59  '['
    "11101111010",  # 60  '\\'
    "11001000010",  # 61  ']'
    "11110001010",  # 62  '^'
    "10100110000",  # 63  '_'
    "10100001100",  # 64  '`'
    "10010110000",  # 65  'a'
    "10010000110",  # 66  'b'
    "10000101100",  # 67  'c'
    "10000100110",  # 68  'd'
    "10110010000",  # 69  'e'
    "10110000100",  # 70  'f'
    "10011010000",  # 71  'g'
    "10011000010",  # 72  'h'
    "10000110100",  # 73  'i'
    "10000110010",  # 74  'j'
    "11000010010",  # 75  'k'
    "11001010000",  # 76  'l'
    "11110111010",  # 77  'm'
    "11000010100",  # 78  'n'
    "10001111010",  # 79  'o'
    "10100111100",  # 80  'p'
    "10010111100",  # 81  'q'
    "10010011110",  # 82  'r'
    "10111100100",  # 83  's'
    "10011110100",  # 84  't'
    "10011110010",  # 85  'u'
    "11110100100",  # 86  'v'
    "11110010100",  # 87  'w'
    "11110010010",  # 88  'x'
    "11011011110",  # 89  'y'
    "11011110110",  # 90  'z'
    "11110110110",  # 91  '{'
    "10101111000",  # 92  '|'
    "10100011110",  # 93  '}'
    "10001011110",  # 94  '~'
    "10111101000",  # 95  DEL
    "10111100010",  # 96  FNC3
    "11110101000",  # 97  FNC2
    "11110100010",  # 98  SHIFT
    "10111011110",  # 99  CODE C
    "10111101110",  # 100 FNC4
    "11101011110",  # 101 CODE A
    "11110101110",  # 102 FNC1
    "11010000100",  # 103 START A
    "11010010000",  # 104 START B
    "11010011100",  # 105 START C
    "1100011101011",  # 106 STOP (13 modul)
)

_CODE128_START_B = 104
_CODE128_STOP = 106


def compute_ean13_check_digit(first12: str) -> str:
    """Menghitung digit cek (digit ke-13) standar GS1 EAN-13 dari 12 digit pertama."""
    if not isinstance(first12, str) or len(first12) != 12 or not first12.isdigit():
        raise ValueError("Input EAN-13 harus berupa tepat 12 digit angka.")
    total = 0
    for idx, ch in enumerate(first12):
        digit = int(ch)
        total += digit if idx % 2 == 0 else digit * 3
    check = (10 - (total % 10)) % 10
    return str(check)


def is_valid_ean13(code: str) -> bool:
    """Memeriksa apakah teks adalah barcode EAN-13 13-digit dengan digit cek valid."""
    if not isinstance(code, str) or len(code) != 13 or not code.isdigit():
        return False
    return code[12] == compute_ean13_check_digit(code[:12])


def encode_ean13_bars(code: str) -> str:
    """Mengubah 13-digit EAN-13 valid menjadi pola bit 95 modul ('1'=garis, '0'=spasi)."""
    if not is_valid_ean13(code):
        raise ValueError(f"Kode '{code}' bukan EAN-13 yang valid.")
    first_digit = int(code[0])
    parity_pattern = _EAN13_PARITY[first_digit]

    parts = ["101"]  # Start guard
    for i in range(6):
        digit = int(code[1 + i])
        if parity_pattern[i] == "L":
            parts.append(_EAN13_L_CODES[digit])
        else:
            parts.append(_EAN13_G_CODES[digit])
    parts.append("01010")  # Center guard
    for i in range(6):
        digit = int(code[7 + i])
        parts.append(_EAN13_R_CODES[digit])
    parts.append("101")  # End guard
    return "".join(parts)


def encode_code128b_bars(text: str) -> str:
    """Mengubah teks alfanumerik ASCII menjadi pola bit Code 128-B siap scan."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Teks barcode tidak boleh kosong.")
    cleaned = text.strip()

    codes: list[int] = []
    for ch in cleaned:
        ordinal = ord(ch)
        if 32 <= ordinal <= 126:
            codes.append(ordinal - 32)
        else:
            # Ganti karakter non-ASCII dengan tanda hubung agar tetap terbaca scanner
            codes.append(ord("-") - 32)

    checksum = _CODE128_START_B
    for pos, val in enumerate(codes, start=1):
        checksum += pos * val
    checksum %= 103

    parts = [_CODE128_PATTERNS[_CODE128_START_B]]
    for val in codes:
        parts.append(_CODE128_PATTERNS[val])
    parts.append(_CODE128_PATTERNS[checksum])
    parts.append(_CODE128_PATTERNS[_CODE128_STOP])
    return "".join(parts)


def encode_barcode_bars(code: str) -> tuple[str, str]:
    """Otomatis memilih EAN-13 (jika 13 digit valid) atau Code128-B untuk teks bebas."""
    if not isinstance(code, str) or not code.strip():
        raise ValueError("Kode barcode tidak boleh kosong.")
    cleaned = code.strip()
    if is_valid_ean13(cleaned):
        return "EAN13", encode_ean13_bars(cleaned)
    return "CODE128", encode_code128b_bars(cleaned)


def _fetch_all_existing_barcodes(conn) -> set[str]:
    existing: set[str] = set()
    for row in conn.execute(
        "SELECT barcode FROM products WHERE barcode IS NOT NULL AND TRIM(barcode) != '';"
    ).fetchall():
        existing.add(str(row["barcode"]).strip())
    for row in conn.execute(
        "SELECT barcode FROM product_units WHERE barcode IS NOT NULL AND TRIM(barcode) != '';"
    ).fetchall():
        existing.add(str(row["barcode"]).strip())
    return existing


def _build_next_ean13(prefix: str, existing: set[str]) -> str:
    body_len = 12 - len(prefix)
    max_seq = (10**body_len) - 1

    # Cari nomor urut tertinggi yang sudah memakai prefix ini agar rapi (200000000001X, dst.)
    highest = 0
    for code in existing:
        if len(code) == 13 and code.isdigit() and code.startswith(prefix):
            try:
                num = int(code[len(prefix) : 12])
                if num > highest:
                    highest = num
            except ValueError:
                pass

    candidate_num = highest + 1
    for _ in range(5000):
        if candidate_num > max_seq:
            candidate_num = random.randint(1, max_seq)
        first12 = f"{prefix}{candidate_num:0{body_len}d}"
        full_code = first12 + compute_ean13_check_digit(first12)
        if full_code not in existing:
            return full_code
        candidate_num += 1

    raise RuntimeError("Gagal menghasilkan barcode EAN-13 unik setelah 5.000 percobaan.")


def generate_unique_ean13(
    prefix: str = "200",
    existing_codes: Optional[set[str]] = None,
    db_path: DbPath = None,
) -> str:
    """Menghasilkan barcode internal EAN-13 (prefiks GS1 in-store 200) yang unik di seluruh DB."""
    clean_prefix = prefix.strip()
    if not clean_prefix.isdigit() or not (2 <= len(clean_prefix) <= 6):
        raise ValueError("Prefix barcode EAN-13 harus berupa 2–6 digit angka (mis. '200').")

    with closing(database.get_connection(db_path)) as conn:
        existing = _fetch_all_existing_barcodes(conn)
    if existing_codes:
        existing.update(str(c).strip() for c in existing_codes if c)

    return _build_next_ean13(clean_prefix, existing)


def generate_missing_barcodes(
    product_ids: Optional[Sequence[int]] = None,
    prefix: str = "200",
    db_path: DbPath = None,
) -> dict:
    """Mengisi barcode EAN-13 unik secara otomatis untuk produk aktif yang belum memiliki barcode."""
    clean_prefix = prefix.strip()
    if not clean_prefix.isdigit() or not (2 <= len(clean_prefix) <= 6):
        raise ValueError("Prefix barcode EAN-13 harus berupa 2–6 digit angka.")

    updated_products: list[dict] = []
    with closing(database.get_connection(db_path)) as conn:
        with conn:
            existing = _fetch_all_existing_barcodes(conn)
            if product_ids is not None:
                ids = sorted({int(pid) for pid in product_ids})
                if not ids:
                    return {"updated_count": 0, "updated_products": []}
                placeholders = ",".join("?" for _ in ids)
                rows = conn.execute(
                    f"""
                    SELECT id, nama FROM products
                    WHERE id IN ({placeholders})
                      AND (barcode IS NULL OR TRIM(barcode) = '')
                    ORDER BY id ASC;
                    """,
                    ids,
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT id, nama FROM products
                    WHERE is_active = 1 AND (barcode IS NULL OR TRIM(barcode) = '')
                    ORDER BY id ASC;
                    """
                ).fetchall()

            for row in rows:
                pid = int(row["id"])
                new_code = _build_next_ean13(clean_prefix, existing)
                existing.add(new_code)
                conn.execute(
                    "UPDATE products SET barcode = ?, updated_at = datetime('now', 'localtime') WHERE id = ?;",
                    (new_code, pid),
                )
                updated_products.append(
                    {"id": pid, "nama": str(row["nama"]), "barcode": new_code}
                )

    return {
        "updated_count": len(updated_products),
        "updated_products": updated_products,
    }


def parse_scale_barcode(code: str) -> Optional[dict]:
    """Mengurai stiker barcode timbangan digital 13-digit (prefiks 21–29 berat gram, prefiks 20 harga).

    Format standar minimarket/supermarket (13 digit):
      - Digit 0..1  : Prefiks timbangan ('21'..'29' = berat dalam gram, '20' = harga total Rp)
      - Digit 2..6  : Kode PLU barang (5 digit, mis. '00123' atau cocok dengan barcode produk)
      - Digit 7..11 : Nilai 5 digit (gram -> /1000 = kg, atau nominal harga Rp)
      - Digit 12    : Digit cek EAN-13
    Catatan: Prefiks '200' milik generator internal EAN-13 kita tidak dianggap timbangan jika
    barcode tepat ditemukan di tabel products/product_units (POS selalu cek exact match lebih dulu).
    """
    if not isinstance(code, str):
        return None
    cleaned = code.strip()
    if len(cleaned) != 13 or not cleaned.isdigit():
        return None
    prefix2 = cleaned[:2]
    if prefix2 not in ("20", "21", "22", "23", "24", "25", "26", "27", "28", "29"):
        return None
    if not is_valid_ean13(cleaned):
        return None

    plu_raw = cleaned[2:7]
    plu_trimmed = plu_raw.lstrip("0") or "0"
    val_raw = int(cleaned[7:12])
    if val_raw <= 0:
        return None

    if prefix2 == "20":
        return {
            "mode": "price",
            "prefix": prefix2,
            "plu": plu_raw,
            "plu_short": plu_trimmed,
            "price_rp": float(val_raw),
            "weight_kg": None,
        }
    return {
        "mode": "weight",
        "prefix": prefix2,
        "plu": plu_raw,
        "plu_short": plu_trimmed,
        "weight_kg": round(val_raw / 1000.0, 3),
        "price_rp": None,
    }
