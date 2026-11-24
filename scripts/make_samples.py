"""Generate synthetic invoice PDFs + labels.csv for DocFlow M0.

Run from the project root:
    .\\.venv\\Scripts\\python.exe scripts\\make_samples.py

Creates samples/dev (12 invoices) and samples/test (8 invoices).
Re-running overwrites them with the same content (fixed random seed).
All suppliers and buyers are fictional.
"""
import csv
import io
import random
from datetime import date, timedelta
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent.parent
W, H = A4

SUPPLIERS = [
    "Kaveri Office Supplies Pvt Ltd", "Marina Tech Services", "Adyar Print House",
    "Velachery Electricals", "Nilgiri Packaging Co", "Coromandel Logistics LLP",
    "Tambaram Hardware Mart", "Guindy Software Solutions", "Mylapore Stationers",
    "Anna Nagar Catering", "Porur Auto Parts", "Besant Cleaning Services",
    "Egmore Furniture Works", "Kodambakkam Studios", "Perambur Steel Traders",
    "Sholinganallur IT Rentals", "Chromepet Textiles", "Royapettah Medical Supplies",
    "Vadapalani Event Rentals", "Thiruvanmiyur Water Co",
]
BUYER = "DocFlow Demo Buyer Pvt Ltd, Chennai 600001"
ITEMS = [
    ("A4 paper ream", 280), ("Printer toner", 3450), ("Laptop rental (month)", 4200),
    ("Network cable 10m", 390), ("Office chair", 6800), ("Cleaning service (day)", 1500),
    ("Packing boxes (pack of 20)", 950), ("Delivery charge", 600), ("LED tube light", 320),
    ("Whiteboard markers (box)", 240), ("Software support (hour)", 1200), ("Lunch buffet (per head)", 450),
]
INV_LABELS = ["Invoice No:", "Inv #", "Bill No.", "Invoice Number:"]
DATE_LABELS = ["Date:", "Invoice Date:", "Dated", "Bill Date:"]


def fmt_date(d, style):
    if style == 0:
        return d.strftime("%d/%m/%Y")
    if style == 1:
        return d.strftime("%d-%b-%Y")
    return d.strftime("%Y-%m-%d")


def inr(x, indian=True):
    """Format amount. indian=True gives 1,23,456.00 grouping."""
    s = f"{x:.2f}"
    whole, frac = s.split(".")
    if not indian or len(whole) <= 3:
        return f"{int(whole):,}.{frac}"
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return ",".join(groups + [tail]) + "." + frac


def make_invoice(rng, idx, set_name, kind):
    supplier = SUPPLIERS[(idx * 7 + (0 if set_name == "dev" else 3)) % len(SUPPLIERS)]
    inv_no = f"{rng.choice(['INV', 'SI', 'BL'])}-{2026}-{rng.randint(100, 9999):04d}"
    d = date(2026, 1, 1) + timedelta(days=rng.randint(0, 320))
    lines = []
    for name, rate in rng.sample(ITEMS, rng.randint(2, 5)):
        qty = rng.randint(1, 12)
        lines.append((name, qty, rate, qty * rate))
    subtotal = sum(l[3] for l in lines)
    gst_rate = rng.choice([5, 12, 18])
    tax = round(subtotal * gst_rate / 100, 2)
    total = round(subtotal + tax, 2)
    return {
        "kind": kind, "template": idx % 4, "supplier": supplier, "inv_no": inv_no,
        "date": d, "date_style": rng.randint(0, 2), "lines": lines, "subtotal": subtotal,
        "gst_rate": gst_rate, "tax": tax, "total": total,
        "inv_label": rng.choice(INV_LABELS), "date_label": rng.choice(DATE_LABELS),
        "indian": rng.random() < 0.6,
    }


def draw(c, inv):
    t, ind = inv["template"], inv["indian"]
    ds = fmt_date(inv["date"], inv["date_style"])
    show_no = inv["kind"] != "missing_invoice_no"

    # Header
    if t in (0, 2):
        c.setFont("Helvetica-Bold", 16)
        c.drawString(40, H - 60, inv["supplier"])
        c.setFont("Helvetica", 9)
        c.drawString(40, H - 75, "No. 12, Main Road, Chennai 6000xx  |  GSTIN 33ABCDE1234F1Z5")
        c.setFont("Helvetica-Bold", 20)
        c.drawRightString(W - 40, H - 60, "TAX INVOICE" if t == 0 else "INVOICE")
        y = H - 110
        c.setFont("Helvetica", 10)
        if show_no:
            c.drawRightString(W - 40, y, f"{inv['inv_label']} {inv['inv_no']}")
        c.drawRightString(W - 40, y - 15, f"{inv['date_label']} {ds}")
        c.drawString(40, y, "Bill To:")
        c.drawString(40, y - 15, BUYER)
    else:
        c.setFont("Helvetica-Bold", 22)
        c.drawCentredString(W / 2, H - 55, "INVOICE" if t == 1 else "BILL")
        c.setFont("Helvetica", 10)
        c.drawString(40, H - 90, f"From: {inv['supplier']}")
        c.drawString(40, H - 105, f"To: {BUYER}")
        if show_no:
            c.drawString(360, H - 90, f"{inv['inv_label']} {inv['inv_no']}")
        c.drawString(360, H - 105, f"{inv['date_label']} {ds}")
        y = H - 110

    # Line items
    y -= 50
    c.setFont("Helvetica-Bold", 10)
    c.drawString(40, y, "Description")
    c.drawRightString(360, y, "Qty")
    c.drawRightString(450, y, "Rate")
    c.drawRightString(W - 40, y, "Amount")
    c.line(40, y - 4, W - 40, y - 4)
    c.setFont("Helvetica", 10)
    for name, qty, rate, amt in inv["lines"]:
        y -= 18
        c.drawString(40, y, name)
        c.drawRightString(360, y, str(qty))
        c.drawRightString(450, y, inr(rate, ind))
        c.drawRightString(W - 40, y, inr(amt, ind))
    c.line(40, y - 6, W - 40, y - 6)

    # Totals block
    y -= 25
    def row(label, value, bold=False):
        nonlocal y
        c.setFont("Helvetica-Bold" if bold else "Helvetica", 10)
        c.drawRightString(450, y, label)
        c.drawRightString(W - 40, y, value)
        y -= 16

    sub_label = "Total" if inv["kind"] == "two_totals" else "Subtotal"
    row(sub_label, inr(inv["subtotal"], ind))
    if t == 1:  # split GST into CGST + SGST
        half = round(inv["tax"] / 2, 2)
        row(f"CGST @ {inv['gst_rate'] / 2:g}%", inr(half, ind))
        row(f"SGST @ {inv['gst_rate'] / 2:g}%", inr(round(inv["tax"] - half, 2), ind))
    else:
        row(f"GST @ {inv['gst_rate']}%", inr(inv["tax"], ind))
    final_label = {0: "Total Amount", 1: "Grand Total", 2: "Amount Payable", 3: "Total (INR)"}[t]
    if inv["kind"] == "two_totals":
        final_label = "Grand Total"
    row(final_label, "Rs. " + inr(inv["total"], ind), bold=True)

    c.setFont("Helvetica-Oblique", 8)
    c.drawString(40, 60, "Synthetic invoice generated for DocFlow testing. Not a real document.")


def to_scanned(pdf_bytes, out_path, rng):
    """Render page to an image and wrap it in a PDF with no text layer."""
    page = pdfium.PdfDocument(pdf_bytes)[0]
    img = page.render(scale=150 / 72).to_pil().convert("L")
    img = img.rotate(rng.uniform(-1.2, 1.2), expand=False, fillcolor=255)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    c = canvas.Canvas(str(out_path), pagesize=A4)
    c.drawImage(ImageReader(buf), 0, 0, width=W, height=H)
    c.save()


def build_set(set_name, kinds, seed):
    rng = random.Random(seed)
    out = ROOT / "samples" / set_name
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.pdf"):
        old.unlink()
    rows = []
    for i, kind in enumerate(kinds, start=1):
        inv = make_invoice(rng, i, set_name, kind)
        fname = f"{set_name}_{i:02d}.pdf"
        buf = io.BytesIO()
        c = canvas.Canvas(buf, pagesize=A4)
        draw(c, inv)
        c.save()
        if kind == "scanned":
            to_scanned(buf.getvalue(), out / fname, rng)
        else:
            (out / fname).write_bytes(buf.getvalue())
        rows.append({
            "file": fname,
            "invoice_no": "" if kind == "missing_invoice_no" else inv["inv_no"],
            "date": inv["date"].isoformat(),
            "total": f"{inv['total']:.2f}",
            "supplier": inv["supplier"],
            "tax": f"{inv['tax']:.2f}",
            "kind": kind,
            "template": inv["template"],
        })
    with open(out / "labels.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return rows


EDGE = ["missing_invoice_no", "two_totals", "scanned"]

if __name__ == "__main__":
    dev = build_set("dev", ["normal"] * 9 + EDGE, seed=101)
    test = build_set("test", ["normal"] * 5 + EDGE, seed=202)
    for name, rows in (("dev", dev), ("test", test)):
        kinds = {}
        for r in rows:
            kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
        print(f"{name}: {len(rows)} PDFs + labels.csv  {kinds}")