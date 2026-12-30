"""Layanan Ekspor Laporan Penjualan, Laba Kotor, Produk Terlaris, & Piutang ke Excel (.xlsx) & PDF (v1.5.7)."""

from datetime import datetime
from html import escape
from pathlib import Path
from typing import Optional, Union

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from src.models import customer_repo, report_repo, transaction_repo
from src.ui.styles import format_rupiah

DbPath = Optional[Union[str, Path]]


def export_sales_report_excel(
    start_date: str,
    end_date: str,
    output_path: Union[str, Path],
    store_name: str = "MINIMARKET",
    db_path: DbPath = None,
) -> dict:
    """Mengekspor laporan lengkap (Ringkasan, Produk Terlaris, Nota, & Piutang) ke file .xlsx rapi."""
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    summary = report_repo.get_sales_summary(start_date, end_date, db_path=db_path)
    top_products = report_repo.get_top_products(start_date, end_date, limit=100, db_path=db_path)
    trx_rows = report_repo.list_transactions(
        start_date=start_date,
        end_date=end_date,
        limit=1000,
        db_path=db_path,
    )
    customers = customer_repo.list_customers(db_path=db_path)

    wb = Workbook()
    header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")
    title_font = Font(bold=True, size=14, color="0F172A")
    bold_font = Font(bold=True)

    # === Sheet 1: Ringkasan ===
    ws1 = wb.active
    ws1.title = "Ringkasan"
    ws1["A1"] = f"LAPORAN PENJUALAN & LABA KOTOR — {store_name.upper()}"
    ws1["A1"].font = title_font
    ws1["A2"] = f"Periode: {start_date} s/d {end_date}  |  Dicetak: {datetime.now().strftime('%Y-%m-%d %H:%M')}"

    rows_summary = [
        ("Metrik", "Nilai"),
        ("Total Transaksi Aktif", int(summary["total_transaksi"])),
        ("Transaksi Dibatalkan (Void)", int(summary.get("total_void", 0))),
        ("Total Omzet Bersih", float(summary["total_omzet"])),
        ("Total Retur Penjualan", float(summary.get("total_retur", 0.0))),
        ("Total Diskon", float(summary["total_diskon"])),
        ("Total HPP (Modal)", float(summary["total_hpp"])),
        ("Estimasi Laba Kotor", float(summary["estimasi_laba_kotor"])),
        ("Kas Masuk Penjualan", float(summary["kas_masuk_penjualan"])),
        ("Kas Masuk Pelunasan Bon", float(summary["kas_masuk_piutang"])),
        ("Total Kas Masuk", float(summary["kas_masuk"])),
        ("Piutang Baru Periode Ini", float(summary["piutang_baru"])),
    ]
    for r_idx, (k, v) in enumerate(rows_summary, start=4):
        ws1.cell(row=r_idx, column=1, value=k)
        c2 = ws1.cell(row=r_idx, column=2, value=v)
        if r_idx == 4:
            ws1.cell(row=r_idx, column=1).fill = header_fill
            ws1.cell(row=r_idx, column=1).font = header_font
            c2.fill = header_fill
            c2.font = header_font
        elif isinstance(v, float):
            c2.number_format = "#,##0"
            if k in ("Total Omzet Bersih", "Estimasi Laba Kotor", "Total Kas Masuk"):
                ws1.cell(row=r_idx, column=1).font = bold_font
                c2.font = bold_font
    ws1.column_dimensions["A"].width = 32
    ws1.column_dimensions["B"].width = 22

    # === Sheet 2: Produk Terlaris ===
    ws2 = wb.create_sheet("Produk Terlaris")
    headers2 = ["No", "Barcode", "Nama Produk", "Satuan", "Qty Terjual", "Total Omzet", "Estimasi Laba"]
    ws2.append(headers2)
    for col in range(1, len(headers2) + 1):
        cell = ws2.cell(row=1, column=col)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")
    for idx, prod in enumerate(top_products, start=1):
        ws2.append(
            [
                idx,
                prod.get("barcode") or "-",
                prod["nama"],
                prod["satuan"],
                float(prod["total_qty"]),
                float(prod["total_omzet"]),
                float(prod["estimasi_laba_kotor"]),
            ]
        )
        ws2.cell(row=idx + 1, column=6).number_format = "#,##0"
        ws2.cell(row=idx + 1, column=7).number_format = "#,##0"
    for col_letter, width in (("A", 6), ("B", 16), ("C", 34), ("D", 10), ("E", 13), ("F", 16), ("G", 16)):
        ws2.column_dimensions[col_letter].width = width

    # === Sheet 3: Riwayat Transaksi ===
    ws3 = wb.create_sheet("Riwayat Nota")
    headers3 = ["No. Struk", "Waktu", "Kasir", "Pelanggan", "Metode", "Status", "Total", "Bayar", "Sisa Utang"]
    ws3.append(headers3)
    for col in range(1, len(headers3) + 1):
        cell = ws3.cell(row=1, column=col)
        cell.fill = header_fill
        cell.font = header_font
    for r_i, trx in enumerate(trx_rows, start=2):
        status = "VOID" if int(trx.get("is_void", 0)) == 1 else str(trx["status_bayar"]).upper()
        ws3.append(
            [
                trx["nomor_struk"],
                trx["created_at"],
                trx.get("kasir_nama") or "-",
                trx.get("customer_nama") or "Umum",
                str(trx["metode_bayar"]).upper(),
                status,
                float(trx["total_harga"]),
                float(trx["bayar"]),
                float(trx["sisa_utang"]),
            ]
        )
        for mc in (7, 8, 9):
            ws3.cell(row=r_i, column=mc).number_format = "#,##0"
    for col_letter, width in (("A", 20), ("B", 20), ("C", 16), ("D", 18), ("E", 10), ("F", 11), ("G", 15), ("H", 15), ("I", 15)):
        ws3.column_dimensions[col_letter].width = width

    # === Sheet 4: Rekap Piutang & Poin Member ===
    ws4 = wb.create_sheet("Piutang & Member")
    headers4 = ["Nama Pelanggan", "No. HP", "Limit Utang", "Total Utang Aktif", "Poin Member"]
    ws4.append(headers4)
    for col in range(1, len(headers4) + 1):
        cell = ws4.cell(row=1, column=col)
        cell.fill = header_fill
        cell.font = header_font
    for r_i, c in enumerate(customers, start=2):
        ws4.append(
            [
                c["nama"],
                c.get("no_hp") or "-",
                float(c["limit_utang"]),
                float(c["total_utang"]),
                int(c.get("poin", 0)),
            ]
        )
        ws4.cell(row=r_i, column=3).number_format = "#,##0"
        ws4.cell(row=r_i, column=4).number_format = "#,##0"
    for col_letter, width in (("A", 26), ("B", 16), ("C", 16), ("D", 18), ("E", 14)):
        ws4.column_dimensions[col_letter].width = width

    wb.save(str(target))
    return {
        "file_path": str(target),
        "total_transactions": len(trx_rows),
        "total_products": len(top_products),
    }


def export_sales_report_pdf(
    start_date: str,
    end_date: str,
    output_path: Union[str, Path],
    store_name: str = "MINIMARKET",
    db_path: DbPath = None,
) -> dict:
    """Mengekspor laporan ringkasan penjualan & produk terlaris ke PDF A4 300 DPI siap cetak/kirim."""
    from PySide6.QtCore import QMarginsF
    from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter, QTextDocument

    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    summary = report_repo.get_sales_summary(start_date, end_date, db_path=db_path)
    top_products = report_repo.get_top_products(start_date, end_date, limit=30, db_path=db_path)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

    top_rows_html = []
    for i, p in enumerate(top_products, start=1):
        top_rows_html.append(
            f"<tr>"
            f"<td align='center'>{i}</td>"
            f"<td>{escape(str(p.get('barcode') or '-'))}</td>"
            f"<td>{escape(str(p['nama']))}</td>"
            f"<td align='right'>{float(p['total_qty']):g} {escape(str(p['satuan']))}</td>"
            f"<td align='right'>{escape(format_rupiah(p['total_omzet']))}</td>"
            f"<td align='right'>{escape(format_rupiah(p['estimasi_laba_kotor']))}</td>"
            f"</tr>"
        )
    if not top_rows_html:
        top_rows_html.append(
            "<tr><td colspan='6' align='center'>Belum ada transaksi pada periode ini.</td></tr>"
        )

    html = f"""
    <html>
    <head>
      <style>
        body {{ font-family: Arial, sans-serif; color: #0F172A; font-size: 9pt; }}
        h1 {{ color: #1E3A8A; font-size: 14pt; margin: 0 0 2px 0; }}
        .meta {{ color: #475569; font-size: 8.5pt; margin-bottom: 12px; }}
        table {{ width: 100%; border-collapse: collapse; margin-top: 8px; margin-bottom: 14px; }}
        th {{ background-color: #1E3A8A; color: #FFFFFF; padding: 5px; font-size: 8.5pt; text-align: left; }}
        td {{ border: 1px solid #CBD5E1; padding: 4px 6px; font-size: 8.5pt; }}
        .kpi-table td {{ background-color: #F8FAFC; }}
        .bold {{ font-weight: bold; }}
        .green {{ color: #15803D; font-weight: bold; }}
        .blue {{ color: #1D4ED8; font-weight: bold; }}
      </style>
    </head>
    <body>
      <h1>LAPORAN PENJUALAN &amp; LABA KOTOR — {escape(store_name.upper())}</h1>
      <div class="meta">Periode: <b>{escape(start_date)}</b> s/d <b>{escape(end_date)}</b> &nbsp;|&nbsp; Dicetak: {escape(now_str)}</div>

      <table class="kpi-table">
        <tr>
          <td width="25%">Total Transaksi Aktif<br/><span class="bold">{int(summary['total_transaksi']):,} nota</span></td>
          <td width="25%">Total Omzet Bersih<br/><span class="blue">{escape(format_rupiah(summary['total_omzet']))}</span></td>
          <td width="25%">Estimasi Laba Kotor<br/><span class="green">{escape(format_rupiah(summary['estimasi_laba_kotor']))}</span></td>
          <td width="25%">Total Kas Masuk<br/><span class="bold">{escape(format_rupiah(summary['kas_masuk']))}</span></td>
        </tr>
        <tr>
          <td>Total Diskon: <b>{escape(format_rupiah(summary['total_diskon']))}</b></td>
          <td>Total Retur: <b>{escape(format_rupiah(summary.get('total_retur', 0.0)))}</b></td>
          <td>Void Nota: <b>{int(summary.get('total_void', 0))} nota</b></td>
          <td>Piutang Baru: <b>{escape(format_rupiah(summary['piutang_baru']))}</b></td>
        </tr>
      </table>

      <h3>Produk Terlaris (Top 30)</h3>
      <table>
        <thead>
          <tr>
            <th width="6%">No</th>
            <th width="16%">Barcode</th>
            <th width="34%">Nama Produk</th>
            <th width="14%">Qty</th>
            <th width="15%">Omzet</th>
            <th width="15%">Est. Laba</th>
          </tr>
        </thead>
        <tbody>
          {''.join(top_rows_html)}
        </tbody>
      </table>
    </body>
    </html>
    """

    writer = QPdfWriter(str(target))
    writer.setResolution(300)
    writer.setPageLayout(
        QPageLayout(
            QPageSize(QPageSize.PageSizeId.A4),
            QPageLayout.Orientation.Portrait,
            QMarginsF(12.0, 12.0, 12.0, 12.0),
            QPageLayout.Unit.Millimeter,
        )
    )
    doc = QTextDocument()
    doc.setHtml(html)
    doc.print_(writer)

    return {
        "file_path": str(target),
        "total_transactions": int(summary["total_transaksi"]),
        "total_omzet": float(summary["total_omzet"]),
    }
