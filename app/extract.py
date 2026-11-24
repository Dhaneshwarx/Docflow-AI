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
# Label variants seen on invoices: "Invoice No:", "Invoice Number:", "Inv #", "Bill No."
# "Bill To:" must NOT match, so the label needs "No" / "Number" / "#".
INV_NO_RE = re.compile(
    r"\b(?:Invoice\s*(?:No\.?|Number)|Inv\s*#|Bill\s*No\.?)\s*[:#]?\s*([A-Z0-9][A-Z0-9/\-]{2,})",
    re.IGNORECASE,
)

# ---------- date ----------
DATE_LABEL_RE = re.compile(r"\b(?:Invoice\s*Date|Bill\s*Date|Dated|Date)\s*:?\s*(.+)", re.IGNORECASE)
DATE_FORMATS = [
    (re.compile(r"\b(\d{1,2}/\d{1,2}/\d{4})\b"), "%d/%m/%Y"),   # 24/11/2026 (Indian day-first)
    (re.compile(r"\b(\d{1,2}-[A-Za-z]{3}-\d{4})\b"), "%d-%b-%Y"),  # 24-Nov-2026
    (re.compile(r"\b(\d{4}-\d{2}-\d{2})\b"), "%Y-%m-%d"),       # 2026-11-24
]

# ---------- total ----------
AMOUNT = r"(?:Rs\.?|INR|₹)?\s*([\d,]+\.\d{2})\s*$"
# Strong labels mean "final amount to pay". Plain "Total" is weaker: on some
# invoices it is the pre-tax subtotal, so it is used only when no strong label exists.
# Case-sensitive on purpose so "Subtotal" never matches "Total".
STRONG_TOTAL_RE = re.compile(r"(?:Grand Total|Total Amount|Amount Payable|Total \(INR\)|Net Payable)\s*:?\s*" + AMOUNT)
WEAK_TOTAL_RE = re.compile(r"(?<![A-Za-z])Total\s*:?\s*" + AMOUNT)


# ---------- supplier ----------
FROM_RE = re.compile(r"\bFrom\s*:\s*(.+)", re.IGNORECASE)
TITLE_WORDS = {"INVOICE", "TAX INVOICE", "BILL", "BILL OF SUPPLY", "RECEIPT"}

# ---------- tax ----------
# "GST @ 18% 1,234.00", "CGST @ 9% 617.00". \b stops "GSTIN" from matching.
TAX_RE = re.compile(r"\b(CGST|SGST|IGST|GST)\b\s*(?:@\s*[\d.]+\s*%)?\s*:?\s*" + AMOUNT)


def parse_date(text):
    """Return the first date in text as YYYY-MM-DD, or None."""
    for pattern, fmt in DATE_FORMATS:
        m = pattern.search(text)
        if m:
            try:
                return datetime.strptime(m.group(1), fmt).date().isoformat()
            except ValueError:
                continue
    return None


def parse_amount(text):
    """'1,23,456.50' (Indian) or '123,456.50' -> '123456.50'."""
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


def find_invoice_no(pages):
    return _decide(_search(pages, INV_NO_RE, lambda m: m.group(1).upper()))


def find_date(pages):
    labelled = _search(pages, DATE_LABEL_RE, lambda m: parse_date(m.group(1)))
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
    # Rule 1: a "From:" label. Cut off anything after it on the same line,
    # e.g. "From: Marina Tech Services Invoice No: BL-1" -> "Marina Tech Services".
    for line in lines:
        m = FROM_RE.search(line)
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
