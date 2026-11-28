"""Generate 6 invoices in layouts the rules were NOT written for.

Run from the project root:
    python scripts/make_unseen.py

Creates samples/unseen/*.pdf + labels.csv. Each invoice tests one or more
real-world patterns that dev/test never contained. All names are fictional.
"""
import csv
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "samples" / "unseen"
W, H = A4
FOOT = "Synthetic invoice generated for DocFlow testing. Not a real document."


def items_table(c, y, rows):
    c.setFont("Helvetica-Bold", 10)
    c.drawString(40, y, "Item")
    c.drawRightString(W - 40, y, "Amount")
    c.setFont("Helvetica", 10)
    for name, amt in rows:
        y -= 16
        c.drawString(40, y, name)
        c.drawRightString(W - 40, y, amt)
    return y - 24


def u1_table_header(path):
    """Labels in a header row, values on the row below (no 'Label: value')."""
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(40, H - 60, "Saidapet Paper Mills")
    c.setFont("Helvetica", 9)
    c.drawString(40, H - 75, "Industrial Estate, Chennai | GSTIN 33PQRSX9876K1Z2")
    c.setFont("Helvetica-Bold", 10)
    for x, t in ((40, "Invoice Number"), (220, "Invoice Date"), (400, "Due Date")):
        c.drawString(x, H - 120, t)
    c.setFont("Helvetica", 10)
    for x, t in ((40, "SPM/2026/0412"), (220, "03/11/2026"), (400, "03/12/2026")):
        c.drawString(x, H - 136, t)
    y = items_table(c, H - 180, [("Kraft paper rolls", "18,000.00"), ("Transport", "1,200.00")])
    for label, val in (("Taxable Value", "19,200.00"), ("GST @ 12%", "2,304.00"), ("Invoice Total", "21,504.00")):
        c.drawRightString(450, y, label); c.drawRightString(W - 40, y, val); y -= 16
    c.setFont("Helvetica-Oblique", 8); c.drawString(40, 60, FOOT)
    c.save()
    return dict(invoice_no="SPM/2026/0412", date="2026-11-03", total="21504.00",
                supplier="Saidapet Paper Mills", tax="2304.00",
                pattern="labels above values; 'Invoice Total'; due date present")


def u2_words_date(path):
    """Ordinal date, 'Invoice #:' label, 'Net Amount' total, Rs. x/- style."""
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setFont("Helvetica-Bold", 18)
    c.drawCentredString(W / 2, H - 55, "TAX INVOICE")
    c.setFont("Helvetica", 10)
    c.drawString(40, H - 90, "Sold By: Ennore Marine Supplies")
    c.drawString(40, H - 105, "Invoice #: EMS-77120")
    c.drawString(40, H - 120, "Date of Issue: 25th November 2026")
    y = items_table(c, H - 160, [("Rope 50m", "4,500.00"), ("Life jackets x10", "9,000.00")])
    for label, val in (("Sub Total", "13,500.00"), ("GST @ 18%", "2,430.00"), ("Net Amount", "Rs. 15,930/-")):
        c.drawRightString(450, y, label); c.drawRightString(W - 40, y, val); y -= 16
    c.drawString(40, y - 10, "Amount in words: Fifteen Thousand Nine Hundred Thirty Rupees Only")
    c.setFont("Helvetica-Oblique", 8); c.drawString(40, 60, FOOT)
    c.save()
    return dict(invoice_no="EMS-77120", date="2026-11-25", total="15930.00",
                supplier="Ennore Marine Supplies", tax="2430.00",
                pattern="'Sold By:'; ordinal word date; 'Net Amount'; 'Rs. x/-' with no paise")


def u3_igst_footer_supplier(path):
    """Interstate IGST; supplier only in 'For <name>' signature block."""
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setFont("Helvetica-Bold", 20)
    c.drawString(40, H - 60, "INVOICE")
    c.setFont("Helvetica", 10)
    c.drawString(40, H - 90, "Bill No: BLR-4471")
    c.drawString(40, H - 105, "Date: 2026-10-14")
    c.drawString(40, H - 120, "Customer: DocFlow Demo Buyer Pvt Ltd, Chennai")
    y = items_table(c, H - 160, [("Server rack rental", "22,000.00"), ("Setup fee", "3,000.00")])
    for label, val in (("Subtotal", "25,000.00"), ("IGST @ 18%", "4,500.00"), ("Total Amount", "INR 29,500.00")):
        c.drawRightString(450, y, label); c.drawRightString(W - 40, y, val); y -= 16
    c.drawRightString(W - 40, 140, "For Hosur Data Systems")
    c.drawRightString(W - 40, 110, "Authorised Signatory")
    c.setFont("Helvetica-Oblique", 8); c.drawString(40, 60, FOOT)
    c.save()
    return dict(invoice_no="BLR-4471", date="2026-10-14", total="29500.00",
                supplier="Hosur Data Systems", tax="4500.00",
                pattern="IGST; supplier only in 'For <name>' signature; 'INR' prefix")


def u4_two_pages(path):
    """Two pages: header on page 1, totals on page 2 with 'Balance Due'."""
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(40, H - 60, "Kilpauk Lab Instruments")
    c.setFont("Helvetica", 9)
    c.drawString(40, H - 75, "Poonamallee High Road, Chennai | GSTIN 33LABIN4455M1Z9")
    c.setFont("Helvetica", 10)
    c.drawRightString(W - 40, H - 100, "Invoice No: KLI-2026-118")
    c.drawRightString(W - 40, H - 115, "Invoice Date: 18-Sep-2026")
    rows = [(f"Glass beaker set {i}", "1,500.00") for i in range(1, 21)]
    items_table(c, H - 150, rows)
    c.setFont("Helvetica-Oblique", 8); c.drawString(40, 60, FOOT + " Page 1 of 2")
    c.showPage()
    c.setFont("Helvetica", 10)
    y = H - 80
    for label, val in (("Subtotal", "30,000.00"), ("CGST @ 6%", "1,800.00"), ("SGST @ 6%", "1,800.00"),
                       ("Total", "33,600.00"), ("Advance Paid", "10,000.00"), ("Balance Due", "23,600.00")):
        c.drawRightString(450, y, label); c.drawRightString(W - 40, y, val); y -= 16
    c.setFont("Helvetica-Oblique", 8); c.drawString(40, 60, FOOT + " Page 2 of 2")
    c.save()
    return dict(invoice_no="KLI-2026-118", date="2026-09-18", total="33600.00",
                supplier="Kilpauk Lab Instruments", tax="3600.00",
                pattern="2 pages; totals on page 2; 'Total' vs 'Balance Due' after advance")


def u5_us_date(path):
    """Month-first written date, slash-style invoice number, 'Invoice Total'."""
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(40, H - 60, "Alwarpet Design Studio")
    c.setFont("Helvetica", 9)
    c.drawString(40, H - 75, "TTK Road, Chennai | GSTIN 33DESGN1122Q1Z4")
    c.setFont("Helvetica", 10)
    c.drawRightString(W - 40, H - 100, "Invoice No: 2026/INV/0457")
    c.drawRightString(W - 40, H - 115, "Date: Nov 2, 2026")
    y = items_table(c, H - 150, [("Logo design", "15,000.00"), ("Brand guide", "10,000.00")])
    for label, val in (("Subtotal", "25,000.00"), ("GST @ 18%", "4,500.00"), ("Invoice Total", "29,500.00")):
        c.drawRightString(450, y, label); c.drawRightString(W - 40, y, val); y -= 16
    c.setFont("Helvetica-Oblique", 8); c.drawString(40, 60, FOOT)
    c.save()
    return dict(invoice_no="2026/INV/0457", date="2026-11-02", total="29500.00",
                supplier="Alwarpet Design Studio", tax="4500.00",
                pattern="'Nov 2, 2026' date; slash invoice no; 'Invoice Total'")


def u6_ambiguous_dates(path):
    """Order date and invoice date both present; ambiguous 05/06 day/month."""
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(40, H - 60, "Pallavaram Leather Goods")
    c.setFont("Helvetica", 9)
    c.drawString(40, H - 75, "GST Road, Chennai | GSTIN 33LEATH7788R1Z1")
    c.setFont("Helvetica", 10)
    c.drawRightString(W - 40, H - 100, "Invoice No: PLG-3390")
    c.drawRightString(W - 40, H - 115, "PO Date: 28/05/2026")
    c.drawRightString(W - 40, H - 130, "Invoice Date: 05/06/2026")
    y = items_table(c, H - 165, [("Leather bags x20", "24,000.00")])
    for label, val in (("Subtotal", "24,000.00"), ("GST @ 12%", "2,880.00"), ("Grand Total", "Rs. 26,880.00")):
        c.drawRightString(450, y, label); c.drawRightString(W - 40, y, val); y -= 16
    c.setFont("Helvetica-Oblique", 8); c.drawString(40, 60, FOOT)
    c.save()
    return dict(invoice_no="PLG-3390", date="2026-06-05", total="26880.00",
                supplier="Pallavaram Leather Goods", tax="2880.00",
                pattern="PO date before invoice date; both labelled with 'Date'")


BUILDERS = [u1_table_header, u2_words_date, u3_igst_footer_supplier, u4_two_pages, u5_us_date, u6_ambiguous_dates]

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for i, build in enumerate(BUILDERS, start=1):
        fname = f"unseen_{i:02d}.pdf"
        label = build(OUT / fname)
        rows.append({"file": fname, "invoice_no": label["invoice_no"], "date": label["date"],
                     "total": label["total"], "supplier": label["supplier"], "tax": label["tax"],
                     "kind": "normal", "template": f"u{i}", "pattern": label["pattern"]})
    with open(OUT / "labels.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"unseen: {len(rows)} PDFs + labels.csv")
