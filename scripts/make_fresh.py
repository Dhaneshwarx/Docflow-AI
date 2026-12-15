"""Generate 8 invoices in layouts the rules were never tuned on (the "fresh" set).

Run from the project root:
    python scripts/make_fresh.py

Creates samples/fresh/*.pdf + labels.csv. Rule: score this set once and record the
result; do not change the rules while looking at these files (that would make the
score meaningless, as happened with samples/unseen). All names are fictional.
"""
import csv
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "samples" / "fresh"
W, H = A4
FOOT = "Synthetic invoice generated for DocFlow testing. Not a real document."
BUYER = "DocFlow Demo Buyer Pvt Ltd, Chennai 600001"


def money(x):
    return f"{x:,.2f}"


def items(c, y, rows, x_amount=W - 40):
    c.setFont("Helvetica-Bold", 10)
    c.drawString(40, y, "Description")
    c.drawRightString(x_amount, y, "Amount")
    c.line(40, y - 4, W - 40, y - 4)
    c.setFont("Helvetica", 10)
    for name, amt in rows:
        y -= 16
        c.drawString(40, y, name)
        c.drawRightString(x_amount, y, money(amt))
    return y - 26


def totals(c, y, rows, x_label=450):
    c.setFont("Helvetica", 10)
    for label, value in rows:
        c.drawRightString(x_label, y, label)
        c.drawRightString(W - 40, y, value)
        y -= 16
    return y


def footer(c):
    c.setFont("Helvetica-Oblique", 8)
    c.drawString(40, 50, FOOT)


def f1_retail_gst(path):
    """Uppercase seller name, 'Invoice No. :' with slashes, dd-mm-yyyy date, 'Total Invoice Value'."""
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(40, H - 55, "SRI BALAJI AGENCIES")
    c.setFont("Helvetica", 9)
    c.drawString(40, H - 70, "12, Anna Salai, Chennai 600002")
    c.drawString(40, H - 82, "GSTIN: 33AABCS1234Q1Z9")
    c.setFont("Helvetica-Bold", 14)
    c.drawRightString(W - 40, H - 55, "TAX INVOICE")
    c.setFont("Helvetica", 10)
    c.drawRightString(W - 40, H - 75, "Invoice No. : SBA/245/26-27")
    c.drawRightString(W - 40, H - 90, "Invoice Date : 12-11-2026")
    c.drawString(40, H - 115, "Buyer: " + BUYER)
    y = items(c, H - 150, [("Steel almirah", 32000), ("Office tables (4)", 18000)])
    totals(c, y, [("Taxable Value", money(50000)), ("CGST 9%", money(4500)), ("SGST 9%", money(4500)),
                  ("Total Invoice Value", money(59000))])
    c.drawString(40, 120, "Amount in words: Rupees Fifty Nine Thousand Only")
    footer(c)
    c.save()
    return dict(invoice_no="SBA/245/26-27", date="2026-11-12", total="59000.00", supplier="SRI BALAJI AGENCIES",
                tax="9000.00", pattern="uppercase seller; 'Invoice No. :'; dd-mm-yyyy; 'CGST 9%' without @; 'Total Invoice Value'")


def f2_service(path):
    """'Bill From:', 'Invoice #:', full month name, IGST with colon, 'Amount Due'."""
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setFont("Helvetica-Bold", 20)
    c.drawString(40, H - 60, "Invoice")
    c.setFont("Helvetica", 10)
    c.drawString(40, H - 90, "Bill From: Lotus Digital Studio")
    c.drawString(40, H - 105, "Bill To: " + BUYER)
    c.drawString(360, H - 90, "Invoice #: 2026-0091")
    c.drawString(360, H - 105, "Date: November 3, 2026")
    y = items(c, H - 145, [("UI design sprint", 30000), ("Usability testing", 12000)])
    totals(c, y, [("Subtotal", money(42000)), ("IGST @ 18%:", money(7560)), ("Amount Due:", "INR " + money(49560))])
    footer(c)
    c.save()
    return dict(invoice_no="2026-0091", date="2026-11-03", total="49560.00", supplier="Lotus Digital Studio",
                tax="7560.00", pattern="'Bill From:'; 'Invoice #:' digits only; 'November 3, 2026'; 'Amount Due:'")


def f3_header_table(path):
    """Labels in a header row with values below; 'Net Payable'; seller only in the signature block."""
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setFont("Helvetica-Bold", 18)
    c.drawCentredString(W / 2, H - 55, "INVOICE")
    c.setFont("Helvetica-Bold", 10)
    for x, t in ((40, "Bill No"), (200, "Bill Date"), (360, "Due Date")):
        c.drawString(x, H - 100, t)
    c.setFont("Helvetica", 10)
    for x, t in ((40, "VT-7781"), (200, "02/10/2026"), (360, "01/11/2026")):
        c.drawString(x, H - 116, t)
    c.drawString(40, H - 145, "Customer: " + BUYER)
    y = items(c, H - 180, [("LED panel lights (20)", 12400), ("Wiring and fitting", 6000)])
    totals(c, y, [("Sub Total", money(18400)), ("GST @ 5%", money(920)), ("Net Payable", "Rs. " + money(19320))])
    c.drawRightString(W - 40, 150, "For Velachery Traders")
    c.drawRightString(W - 40, 120, "Authorised Signatory")
    footer(c)
    c.save()
    return dict(invoice_no="VT-7781", date="2026-10-02", total="19320.00", supplier="Velachery Traders",
                tax="920.00", pattern="header row with values below; due date present; 'Net Payable'; seller in signature only")


def f4_shop_bill(path):
    """Small shop bill: 'No.' and 'Dt.' labels, no GSTIN line, uppercase 'TOTAL', 'GST 18%' without @."""
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setFont("Helvetica-Bold", 16)
    c.drawCentredString(W / 2, H - 55, "Ganga Stores")
    c.setFont("Helvetica", 9)
    c.drawCentredString(W / 2, H - 70, "Ph: 044-2491 2233")
    c.setFont("Helvetica-Bold", 12)
    c.drawCentredString(W / 2, H - 95, "BILL")
    c.setFont("Helvetica", 10)
    c.drawString(40, H - 120, "No. 1043")
    c.drawRightString(W - 40, H - 120, "Dt. 07/11/2026")
    y = items(c, H - 155, [("Printer paper (5 reams)", 1400), ("Stapler and pins", 600)])
    totals(c, y, [("GST 18%", money(360)), ("TOTAL", "Rs. " + money(2360))])
    footer(c)
    c.save()
    return dict(invoice_no="1043", date="2026-11-07", total="2360.00", supplier="Ganga Stores",
                tax="360.00", pattern="'No.' and 'Dt.' labels; no GSTIN; uppercase 'TOTAL'; 'GST 18%' without @")


def f5_two_pages(path):
    """Two pages with the header repeated; totals on page 2."""
    rows = [(f"Switch board module type {i}", 450 + 25 * i) for i in range(1, 23)]
    subtotal = sum(a for _, a in rows)
    cgst = round(subtotal * 0.09, 2)
    total = round(subtotal + 2 * cgst, 2)
    c = canvas.Canvas(str(path), pagesize=A4)
    for page in (1, 2):
        c.setFont("Helvetica-Bold", 15)
        c.drawString(40, H - 55, "Kumaran Electricals")
        c.setFont("Helvetica", 9)
        c.drawString(40, H - 70, "Ambattur Industrial Estate, Chennai | GSTIN 33KUMAR5566E1Z3")
        c.setFont("Helvetica", 10)
        c.drawRightString(W - 40, H - 95, "Invoice No: KE-2026-311")
        c.drawRightString(W - 40, H - 110, "Invoice Date: 21-Oct-2026")
        if page == 1:
            items(c, H - 145, rows)
            c.setFont("Helvetica-Oblique", 9)
            c.drawString(40, 80, "Continued on page 2")
        else:
            totals(c, H - 150, [("Subtotal", money(subtotal)), ("CGST @ 9%", money(cgst)), ("SGST @ 9%", money(cgst)),
                                ("Grand Total", "Rs. " + money(total))])
        footer(c)
        c.showPage()
    c.save()
    return dict(invoice_no="KE-2026-311", date="2026-10-21", total=f"{total:.2f}", supplier="Kumaran Electricals",
                tax=f"{2 * cgst:.2f}", pattern="2 pages, header repeated on page 2; totals on page 2")


def f6_vat_import(path):
    """Import invoice: 'Seller:', written date, VAT instead of GST, 'Total due:'."""
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setFont("Helvetica-Bold", 18)
    c.drawString(40, H - 60, "COMMERCIAL INVOICE")
    c.setFont("Helvetica", 10)
    c.drawString(40, H - 90, "Seller: Horizon Imports LLP")
    c.drawString(40, H - 105, "Consignee: " + BUYER)
    c.drawString(360, H - 90, "Invoice Number: HI-0425")
    c.drawString(360, H - 105, "Invoice Date: 30 Nov 2026")
    y = items(c, H - 145, [("Espresso machine parts", 14000), ("Freight", 6000)])
    totals(c, y, [("Subtotal", money(20000)), ("VAT 5%", money(1000)), ("Total due:", money(21000))])
    footer(c)
    c.save()
    return dict(invoice_no="HI-0425", date="2026-11-30", total="21000.00", supplier="Horizon Imports LLP",
                tax="1000.00", pattern="'Seller:'; '30 Nov 2026'; VAT instead of GST; 'Total due:'")


def f7_po_only(path):
    """No invoice number at all, only a PO number (which must NOT be taken as the invoice number)."""
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(40, H - 55, "Nilgiri Tea Traders")
    c.setFont("Helvetica", 9)
    c.drawString(40, H - 70, "Coonoor Road, Ooty | GSTIN 33NILGI4455T1Z0")
    c.setFont("Helvetica-Bold", 14)
    c.drawRightString(W - 40, H - 55, "TAX INVOICE")
    c.setFont("Helvetica", 10)
    c.drawRightString(W - 40, H - 90, "PO No: 4500012345")
    c.drawRightString(W - 40, H - 105, "Invoice Date: 15/09/2026")
    y = items(c, H - 140, [("Green tea (50 kg)", 7500)])
    totals(c, y, [("Subtotal", money(7500)), ("GST @ 5%", money(375)), ("Total Amount", money(7875))])
    footer(c)
    c.save()
    return dict(invoice_no="", date="2026-09-15", total="7875.00", supplier="Nilgiri Tea Traders",
                tax="375.00", pattern="no invoice number, only a PO number (must stay missing)")


def f8_ref_no(path):
    """Invoice number labelled 'Ref No.'; split GST at 2.5%."""
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(40, H - 55, "Kanchi Textiles")
    c.setFont("Helvetica", 9)
    c.drawString(40, H - 70, "Gandhi Road, Kanchipuram | GSTIN 33KANCH7788X1Z6")
    c.setFont("Helvetica", 10)
    c.drawRightString(W - 40, H - 90, "Ref No.: KT-2207")
    c.drawRightString(W - 40, H - 105, "Date: 04/12/2026")
    y = items(c, H - 140, [("Silk sarees (10)", 30000)])
    totals(c, y, [("Subtotal", money(30000)), ("CGST @ 2.5%", money(750)), ("SGST @ 2.5%", money(750)),
                  ("Grand Total", money(31500))])
    footer(c)
    c.save()
    return dict(invoice_no="KT-2207", date="2026-12-04", total="31500.00", supplier="Kanchi Textiles",
                tax="1500.00", pattern="invoice number labelled 'Ref No.'; CGST/SGST at 2.5%")


BUILDERS = [f1_retail_gst, f2_service, f3_header_table, f4_shop_bill, f5_two_pages, f6_vat_import,
            f7_po_only, f8_ref_no]

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for i, build in enumerate(BUILDERS, start=1):
        fname = f"fresh_{i:02d}.pdf"
        label = build(OUT / fname)
        rows.append({"file": fname, "invoice_no": label["invoice_no"], "date": label["date"], "total": label["total"],
                     "supplier": label["supplier"], "tax": label["tax"], "kind": "normal", "template": f"f{i}",
                     "pattern": label["pattern"]})
    with open(OUT / "labels.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"fresh: {len(rows)} PDFs + labels.csv")
