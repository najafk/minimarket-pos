"""Script pengujian CLI Fase 2 untuk Pricing Service & Repository Layer.

Menggunakan database terpisah ``data/test_phase2.db`` agar ``data/supermarket.db``
utama tetap bersih. Hanya memakai Python standard library + sqlite3.
"""

from contextlib import closing
from datetime import date, datetime
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src import database
from src.models import customer_repo, product_repo, report_repo, transaction_repo
from src.services.pricing_service import calculate_item_price


def assert_raises_value_error(fn, label: str) -> None:
    try:
        fn()
    except ValueError:
        return
    raise AssertionError(f"Seharusnya melempar ValueError untuk kasus: {label}")


def main() -> None:
    test_db_path = ROOT_DIR / "data" / "test_phase2.db"
    if test_db_path.exists():
        test_db_path.unlink()

    # Arahkan seluruh repository ke database pengujian terpisah
    database.DB_PATH = test_db_path
    database.init_db()
    database.seed_data()

    today = date.today().isoformat()
    today_compact = datetime.now().strftime("%Y%m%d")

    with closing(database.get_connection()) as conn:
        admin_id = int(
            conn.execute("SELECT id FROM users WHERE username = 'admin';").fetchone()["id"]
        )
        kasir_id = int(
            conn.execute("SELECT id FROM users WHERE username = 'kasir1';").fetchone()["id"]
        )

    print("=== 1. Uji Master Produk & Harga Grosir Bertingkat ===")
    categories = product_repo.list_categories()
    cat_makanan = next(c["id"] for c in categories if c["nama_kategori"] == "Makanan & Minuman")

    indomie = product_repo.create_product(
        nama="Indomie Goreng",
        barcode="TEST-INDOMIE",
        category_id=cat_makanan,
        satuan="pcs",
        is_curah=0,
        harga_beli=2300.0,
        harga_jual=3000.0,
        stok=100.0,
        stok_minimum=15.0,
    )
    indomie_id = indomie["id"]
    tiers = product_repo.set_product_tiers(indomie_id, [(10, 2700), (40, 2500)])
    assert len(tiers) == 2
    assert product_repo.get_by_barcode("TEST-INDOMIE")["id"] == indomie_id
    assert any(p["id"] == indomie_id for p in product_repo.search_products("Indomie"))
    assert any(p["id"] == indomie_id for p in product_repo.list_products(category_id=cat_makanan))
    assert [t["min_qty"] for t in product_repo.get_product_tiers(indomie_id)] == [10.0, 40.0]

    with closing(database.get_connection()) as conn:
        p1 = calculate_item_price(conn, indomie_id, 1)
        assert p1["harga_satuan"] == 3000.0 and p1["is_grosir"] is False
        assert p1["tier_min_qty"] is None and p1["subtotal"] == 3000.0

        p10 = calculate_item_price(conn, indomie_id, 10)
        assert p10["harga_satuan"] == 2700.0 and p10["is_grosir"] is True
        assert p10["tier_min_qty"] == 10.0 and p10["subtotal"] == 27000.0

        p40 = calculate_item_price(conn, indomie_id, 40)
        assert p40["harga_satuan"] == 2500.0 and p40["is_grosir"] is True
        assert p40["tier_min_qty"] == 40.0 and p40["subtotal"] == 100000.0
    print("OK - Harga normal & grosir bertingkat (qty 1, 10, 40) sesuai.")

    print("=== 2. Uji Barang Curah Desimal & Validasi Qty ===")
    beras = product_repo.get_by_barcode("CURAH-BERAS01")
    assert beras is not None and beras["is_curah"] == 1
    beras_id = beras["id"]

    with closing(database.get_connection()) as conn:
        p_beras = calculate_item_price(conn, beras_id, 1.5)
        assert p_beras["harga_satuan"] == 15000.0 and p_beras["is_grosir"] is False
        assert p_beras["tier_min_qty"] is None and p_beras["subtotal"] == 22500.0

        assert_raises_value_error(
            lambda: calculate_item_price(conn, indomie_id, 1.5),
            "qty desimal untuk produk non-curah",
        )
        assert_raises_value_error(
            lambda: calculate_item_price(conn, indomie_id, 0),
            "qty nol",
        )
        assert_raises_value_error(
            lambda: calculate_item_price(conn, beras_id, -2),
            "qty negatif",
        )
    print("OK - Barang curah desimal diterima; qty desimal non-curah, 0, dan negatif ditolak.")

    print("=== 3. Uji Transaksi Tunai Lengkap ===")
    trx_tunai = transaction_repo.create_transaction(
        user_id=kasir_id,
        items=[
            {"product_id": indomie_id, "qty": 10},
            {"product_id": beras_id, "qty": 1.5},
        ],
        metode_bayar="tunai",
        bayar=50000.0,
        diskon=500.0,
    )
    assert trx_tunai["nomor_struk"] == f"TRX-{today_compact}-0001"
    assert trx_tunai["subtotal"] == 49500.0
    assert trx_tunai["total_harga"] == 49000.0
    assert trx_tunai["kembalian"] == 1000.0
    assert trx_tunai["sisa_utang"] == 0.0
    assert trx_tunai["status_bayar"] == "lunas"
    assert len(trx_tunai["items"]) == 2

    assert product_repo.get_product(indomie_id)["stok"] == 90.0
    assert product_repo.get_product(beras_id)["stok"] == 49.0

    with closing(database.get_connection()) as conn:
        movements = conn.execute(
            """
            SELECT product_id, tipe, qty, keterangan
            FROM stock_movements
            WHERE tipe = 'keluar' AND keterangan LIKE ?
            ORDER BY id ASC;
            """,
            (f"%{trx_tunai['nomor_struk']}%",),
        ).fetchall()
    assert len(movements) == 2
    assert {(m["product_id"], m["qty"]) for m in movements} == {
        (indomie_id, 10.0),
        (beras_id, 1.5),
    }
    print(f"OK - Transaksi tunai {trx_tunai['nomor_struk']} berhasil, stok & mutasi tercatat.")

    print("=== 4. Uji Transaksi Bon, Limit Utang, Rollback Atomik & Pelunasan ===")
    pelanggan = customer_repo.create_customer(
        nama="Pelanggan Uji Bon",
        no_hp="081200001111",
        alamat="Jl. Uji No. 1",
        limit_utang=80000.0,
    )
    pelanggan_id = pelanggan["id"]
    pelanggan = customer_repo.update_customer(pelanggan_id, limit_utang=100000.0)
    assert customer_repo.get_customer(pelanggan_id)["limit_utang"] == 100000.0
    assert any(c["id"] == pelanggan_id for c in customer_repo.list_customers("Uji Bon"))

    # Bon valid: total 100.000, DP 20.000 -> sisa_utang 80.000 <= limit 100.000
    trx_bon = transaction_repo.create_transaction(
        user_id=kasir_id,
        items=[{"product_id": indomie_id, "qty": 40}],
        metode_bayar="bon",
        bayar=20000.0,
        customer_id=pelanggan_id,
    )
    assert trx_bon["nomor_struk"] == f"TRX-{today_compact}-0002"
    assert trx_bon["total_harga"] == 100000.0
    assert trx_bon["sisa_utang"] == 80000.0
    assert trx_bon["status_bayar"] == "sebagian"
    assert customer_repo.get_customer(pelanggan_id)["total_utang"] == 80000.0
    assert product_repo.get_product(indomie_id)["stok"] == 50.0
    assert len(customer_repo.get_unpaid_transactions(pelanggan_id)) == 1

    # Bon melebihi limit: 80.000 + 27.000 = 107.000 > 100.000 -> harus gagal & rollback
    assert_raises_value_error(
        lambda: transaction_repo.create_transaction(
            user_id=kasir_id,
            items=[{"product_id": indomie_id, "qty": 10}],
            metode_bayar="bon",
            bayar=0.0,
            customer_id=pelanggan_id,
        ),
        "bon melebihi limit_utang",
    )
    # Pastikan tidak ada perubahan parsial (atomik rollback)
    assert product_repo.get_product(indomie_id)["stok"] == 50.0
    assert customer_repo.get_customer(pelanggan_id)["total_utang"] == 80000.0
    with closing(database.get_connection()) as conn:
        trx_count = conn.execute("SELECT COUNT(*) FROM transactions;").fetchone()[0]
    assert trx_count == 2

    # Bon tanpa customer_id harus ditolak
    assert_raises_value_error(
        lambda: transaction_repo.create_transaction(
            user_id=kasir_id,
            items=[{"product_id": indomie_id, "qty": 1}],
            metode_bayar="bon",
            bayar=0.0,
            customer_id=None,
        ),
        "bon tanpa customer_id",
    )

    # Cicilan 1: 30.000
    cicilan1 = customer_repo.record_debt_payment(
        customer_id=pelanggan_id,
        transaction_id=trx_bon["id"],
        jumlah_bayar=30000.0,
        user_id=admin_id,
        catatan="Cicilan pertama",
    )
    assert cicilan1["sisa_utang_nota"] == 50000.0
    assert cicilan1["status_bayar_nota"] == "sebagian"
    assert cicilan1["total_utang_pelanggan"] == 50000.0

    # Pelunasan: 50.000
    pelunasan = customer_repo.record_debt_payment(
        customer_id=pelanggan_id,
        transaction_id=trx_bon["id"],
        jumlah_bayar=50000.0,
        user_id=admin_id,
        catatan="Pelunasan bon",
    )
    assert pelunasan["sisa_utang_nota"] == 0.0
    assert pelunasan["status_bayar_nota"] == "lunas"
    assert pelunasan["total_utang_pelanggan"] == 0.0
    assert customer_repo.get_unpaid_transactions(pelanggan_id) == []
    assert len(customer_repo.get_debt_payments(pelanggan_id)) == 2
    print("OK - Transaksi bon, penolakan limit utang (rollback utuh), cicilan, dan pelunasan sesuai.")

    print("=== 5. Uji Adjust Stock, Low Stock & Integritas Snapshot HPP ===")
    res_masuk = product_repo.adjust_stock(
        product_id=indomie_id,
        tipe="masuk",
        qty=20,
        keterangan="Restok supplier",
        user_id=admin_id,
        new_harga_beli=2600.0,
    )
    assert res_masuk["stok_sesudah"] == 70.0
    assert res_masuk["harga_beli"] == 2600.0
    assert product_repo.get_product(indomie_id)["harga_beli"] == 2600.0

    res_rusak = product_repo.adjust_stock(
        product_id=indomie_id,
        tipe="rusak",
        qty=5,
        keterangan="Kemasan sobek",
        user_id=admin_id,
    )
    assert res_rusak["stok_sesudah"] == 65.0

    res_opname = product_repo.adjust_stock(
        product_id=indomie_id,
        tipe="opname",
        qty=64,
        keterangan="Selisih hitung fisik",
        user_id=admin_id,
    )
    assert res_opname["stok_sesudah"] == 64.0
    assert res_opname["movement_qty"] == -1.0

    low_stock_names = [p["nama"] for p in product_repo.get_low_stock_products()]
    assert "Sabun Mandi Batang 80g" in low_stock_names
    print("OK - Adjust stock (masuk/rusak/opname), update HPP, dan alert stok menipis sesuai.")

    print("=== 6. Uji Laporan Penjualan & Produk Terlaris ===")
    summary = report_repo.get_sales_summary(today, today)
    assert summary["total_transaksi"] == 2
    assert summary["total_omzet"] == 149000.0
    assert summary["total_diskon"] == 500.0
    # Laba kotor memakai snapshot HPP lama (2300.0), bukan HPP restok baru (2600.0):
    # (2700-2300)*10 + (15000-13000)*1.5 + (2500-2300)*40 - 500 = 4000 + 3000 + 8000 - 500 = 14500
    assert summary["estimasi_laba_kotor"] == 14500.0
    assert summary["kas_masuk_penjualan"] == 69000.0
    assert summary["kas_masuk_piutang"] == 80000.0
    assert summary["kas_masuk"] == 149000.0
    assert summary["piutang_baru"] == 80000.0
    assert summary["sisa_piutang_periode"] == 0.0

    top_products = report_repo.get_top_products(today, today, limit=5)
    assert len(top_products) == 2
    assert top_products[0]["nama"] == "Indomie Goreng"
    assert top_products[0]["total_qty"] == 50.0
    assert top_products[0]["total_omzet"] == 127000.0
    assert top_products[1]["nama"] == "Beras Premium Curah"
    assert top_products[1]["total_qty"] == 1.5
    assert top_products[1]["total_omzet"] == 22500.0

    print("Ringkasan Laporan:", summary)
    print("Produk Terlaris:", top_products)
    print("\nSEMUA PENGUJIAN FASE 2 LULUS TANPA ERROR.")


if __name__ == "__main__":
    main()
