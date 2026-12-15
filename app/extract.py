"""Rule-based extraction of invoice fields from PDF text.

Each field comes back with:
    value        the cleaned value (ISO date, amount with 2 decimals) or None
    page         page number where it was found
    source_line  the exact line of PDF text it came from (the evidence);
                 for tax split into CGST + SGST, both lines joined with " | "
    status       "found" | "ambiguous" | "missing"

Scanned (image-only) PDFs are not guessed: every field is "missing" and
the document is flagged "scanned".

Usage (from the project root):
    python -m app.extract samples/dev/dev_01.pdf
"""
import re
import sys
from dataclasses import asdict, dataclass
from datetime import datetime
from decimal import Decimal

from app.pdf_text import classify, read_pages

FIELDS = ("invoice_no", "date", "total", "supplier", "tax")


@dataclass
class FieldResult:
    value: str | None = None
    page: int | None = None
    source_line: str | None = None
    status: str = "missing"


# ---------- invoice number ----------
# "Invoice No:", "Invoice Number:", "Invoice #:", "Inv #", "Bill No."
# "Bill To:" must NOT match, so the label needs "No" / "Number" / "#".
INV_NO_RE = re.compile(
    r"\b(?:Invoice\s*(?:No\.?|Number|#)|Inv\s*#|Bill\s*No\.?)\s*[:#]?\s*([A-Z0-9][A-Z0-9/\-]{2,})?",
    re.IGNORECASE,
)

# ---------- date ----------
DATE_LABEL_RE = re.compile(
    r"\b(?:Invoice\s*Date|Bill\s*Date|Date\s*of\s*Issue|Dated|Date)\s*:?\s*(.*)", re.IGNORECASE
)
# A date label preceded by one of these words is a different date (order, due, ...).
OTHER_DATE_RE = re.compile(r"\b(?:PO|Order|Due|Delivery|Shipping|Supply|Payment)\s*$", re.IGNORECASE)
MONTHS = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*"
DATE_FORMATS = [
    (re.compile(r"\b(\d{1,2}/\d{1,2}/\d{4})\b"), ["%d/%m/%Y"]),            # 24/11/2026 (Indian day-first)
    (re.compile(r"\b(\d{1,2}-\d{1,2}-\d{4})\b"), ["%d-%m-%Y"]),            # 24-11-2026
    (re.compile(r"\b(\d{1,2}\.\d{1,2}\.\d{4})\b"), ["%d.%m.%Y"]),        # 24.11.2026
    (re.compile(r"\b(\d{1,2}-[A-Za-z]{3}-\d{4})\b"), ["%d-%b-%Y"]),         # 24-Nov-2026
    (re.compile(r"\b(\d{4}-\d{2}-\d{2})\b"), ["%Y-%m-%d"]),                 # 2026-11-24
    (re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({MONTHS}),?\s+(\d{{4}})\b"), None),  # 25th November 2026
    (re.compile(rf"\b({MONTHS})\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b"), None),  # Nov 2, 2026
]

# ---------- amounts and total ----------
# Paise are optional and Indian invoices often end amounts with "/-": "Rs. 15,930/-".
AMOUNT = r"(?:Rs\.?|INR|₹)?\s*(\d[\d,]*(?:\.\d{2})?)\s*(?:/-)?\s*$"
# Strong labels mean "final invoice amount". Plain "Total" is weaker: on some
# invoices it is the pre-tax subtotal, so it is used only when no strong label exists.
# "Balance Due" is NOT a total: it is what is left after an advance payment.
# Case-sensitive on purpose so "Subtotal" never matches "Total".
STRONG_TOTAL_RE = re.compile(
    r"(?:Grand Total|Total Amount|Amount Payable|Total Payable|Net Amount|Net Payable|Invoice Total|Total \(INR\))"
    r"\s*:?\s*" + AMOUNT
)
WEAK_TOTAL_RE = re.compile(r"(?<![A-Za-z])Total\s*:?\s*" + AMOUNT)

# ---------- supplier ----------
SELLER_LABEL_RE = re.compile(r"\b(?:From|Sold\s*By|Seller|Supplier|Vendor)\s*:\s*(.+)", re.IGNORECASE)
SIGNATURE_RE = re.compile(r"^For\s+(.+)$")
TITLE_WORDS = {"INVOICE", "TAX INVOICE", "BILL", "BILL OF SUPPLY", "RECEIPT"}

# ---------- tax ----------
# "GST @ 18% 1,234.00", "CGST @ 9% 617.00". \b stops "GSTIN" from matching.
TAX_RE = re.compile(r"\b(CGST|SGST|IGST|GST)\b\s*(?:@\s*[\d.]+\s*%)?\s*:?\s*" + AMOUNT)


def parse_date(text):
    """Return the first date in text as YYYY-MM-DD, or None."""
    for pattern, fmts in DATE_FORMATS:
        m = pattern.search(text)
        if not m:
            continue
        if fmts:
            candidates = [(m.group(1), f) for f in fmts]
        else:
            g = m.groups()
            day, month, year = (g[0], g[1], g[2]) if g[0].isdigit() else (g[1], g[0], g[2])
            month = month[:3]
            candidates = [(f"{day} {month} {year}", "%d %b %Y")]
        for raw, fmt in candidates:
            try:
                return datetime.strptime(raw, fmt).date().isoformat()
            except ValueError:
                continue
    return None


def parse_amount(text):
    """'1,23,456.50' (Indian), '123,456.50' or '15,930' -> '123456.50' / '15930.00'."""
    return f"{Decimal(text.replace(',', '')):.2f}"


def _decide(candidates):
    """candidates: list of (value, page, line). Pick one or mark ambiguous."""
    if not candidates:
        return FieldResult()
    values = {c[0] for c in candidates}
    value, page, line = candidates[0]
    if len(values) == 1:
        return FieldResult(value, page, line, "found")
    # Different values compete: keep the first as a suggestion, but a person must check.
    return FieldResult(value, page, line, "ambiguous")


def _search(pages, regex, convert):
    found = []
    for p in pages:
        for line in p.lines:
            m = regex.search(line)
            if m:
                value = convert(m)
                if value:
                    found.append((value, p.page_no, line))
    return found


def value_below(page, label):
    """Table layout: labels in one row, values in the row below.

    Find the label's words on the page, then return the word directly under
    its first word (same column) plus the line of text that word sits on.
    """
    parts = label.split()
    words = page.words
    for i in range(len(words) - len(parts) + 1):
        if [w["text"].lower() for w in words[i:i + len(parts)]] != [x.lower() for x in parts]:
            continue
        x0, top = words[i]["x0"], words[i]["top"]
        below = [w for w in words if 5 < w["top"] - top < 30 and abs(w["x0"] - x0) < 25]
        if not below:
            return None, None
        word = min(below, key=lambda w: (w["top"], abs(w["x0"] - x0)))["text"]
        line = next((ln for ln in page.lines if word in ln.split()), None)
        return word, line
    return None, None


def _has_digit(s):
    return bool(s) and any(ch.isdigit() for ch in s)


def find_invoice_no(pages):
    found = []
    for p in pages:
        for line in p.lines:
            m = INV_NO_RE.search(line)
            if not m:
                continue
            value = m.group(1)
            if _has_digit(value):          # an ID always contains a digit
                found.append((value.upper(), p.page_no, line))
                continue
            # Label with no usable value next to it: try the value under it.
            label = line[m.start():m.start(1) if m.group(1) else m.end()].strip(" :#") or m.group(0)
            word, src = value_below(p, label)
            if _has_digit(word) and src:
                found.append((word.upper(), p.page_no, src))
    return _decide(found)


def find_date(pages):
    labelled = []
    for p in pages:
        for line in p.lines:
            for m in DATE_LABEL_RE.finditer(line):
                if OTHER_DATE_RE.search(line[:m.start()]):
                    continue                   # "PO Date", "Due Date", ...: not the invoice date
                d = parse_date(m.group(1))
                if d:
                    labelled.append((d, p.page_no, line))
                else:
                    label = re.match(r"[A-Za-z ]+", m.group(0)).group(0).strip()
                    word, src = value_below(p, label)
                    d = parse_date(word or "")
                    if d and src:
                        labelled.append((d, p.page_no, src))
                break                          # first acceptable label on the line wins
    if labelled:
        return _decide(labelled)
    # No labelled date: accept an unlabelled date only if there is exactly one.
    loose = []
    for p in pages:
        for line in p.lines:
            d = parse_date(line)
            if d:
                loose.append((d, p.page_no, line))
    return _decide(loose)


def find_total(pages):
    strong = _search(pages, STRONG_TOTAL_RE, lambda m: parse_amount(m.group(1)))
    if strong:
        return _decide(strong)
    return _decide(_search(pages, WEAK_TOTAL_RE, lambda m: parse_amount(m.group(1))))


def find_supplier(pages):
    lines = pages[0].lines
    # Rule 1: a seller label ("From:", "Sold By:", ...). Cut off anything after it on
    # the same line, e.g. "From: Marina Tech Services Invoice No: BL-1" -> "Marina Tech Services".
    for line in lines:
        m = SELLER_LABEL_RE.search(line)
        if m:
            name = m.group(1)
            cut = INV_NO_RE.search(name)
            if cut:
                name = name[:cut.start()]
            name = name.strip(" ,|")
            if name:
                return FieldResult(name, pages[0].page_no, line, "found")
    # Rule 2: the line just above the address/GSTIN line is the seller's name.
    for i, line in enumerate(lines[1:], start=1):
        if "GSTIN" in line.upper():
            name = lines[i - 1].strip()
            if name.upper() not in TITLE_WORDS:
                return FieldResult(name, pages[0].page_no, lines[i - 1], "found")
    # Rule 3: signature block "For <Seller>" followed by "Authorised Signatory".
    for p in pages:
        for i, line in enumerate(p.lines[:-1]):
            m = SIGNATURE_RE.match(line)
            if m and "signatory" in p.lines[i + 1].lower():
                return FieldResult(m.group(1).strip(), p.page_no, line, "found")
    # Fallback: first line that is not a title. Only a guess, so a person checks it.
    for line in lines[:5]:
        if line.upper() not in TITLE_WORDS and ":" not in line:
            return FieldResult(line, pages[0].page_no, line, "ambiguous")
    return FieldResult()


def find_tax(pages):
    hits = []  # (kind, amount, page, line)
    for p in pages:
        for line in p.lines:
            m = TAX_RE.search(line)
            if m:
                hits.append((m.group(1).upper(), Decimal(m.group(2).replace(",", "")), p.page_no, line))
    if not hits:
        return FieldResult()
    kinds = sorted({h[0] for h in hits})
    value = f"{sum(h[1] for h in hits):.2f}"
    evidence = " | ".join(h[3] for h in hits)
    # One clean pattern = found: a single GST line, a single IGST line, or one CGST + one SGST pair.
    clean = (
        (kinds in (["GST"], ["IGST"]) and len(hits) == 1)
        or (kinds == ["CGST", "SGST"] and len(hits) == 2)
    )
    return FieldResult(value, hits[0][2], evidence, "found" if clean else "ambiguous")


def extract(path):
    """Extract all fields from one PDF. Returns a plain dict (JSON-ready)."""
    pages = read_pages(path)
    doc_type = classify(pages)
    flags = []
    if doc_type != "typed":
        flags.append(doc_type)  # "scanned" or "mixed": send to a person
        fields = {name: FieldResult() for name in FIELDS}
    else:
        fields = {
            "invoice_no": find_invoice_no(pages),
            "date": find_date(pages),
            "total": find_total(pages),
            "supplier": find_supplier(pages),
            "tax": find_tax(pages),
        }
    for name, result in fields.items():
        if result.status != "found":
            flags.append(f"{name}_{result.status}")
    return {
        "file": str(path),
        "doc_type": doc_type,
        "fields": {name: asdict(r) for name, r in fields.items()},
        "flags": flags,
    }


if __name__ == "__main__":
    import json

    print(json.dumps(extract(sys.argv[1]), indent=2))
