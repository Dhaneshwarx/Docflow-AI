"""Rules for a person's review of one invoice.

check_review() takes the invoice's extracted fields plus what the reviewer sent,
and returns (final_values, errors). It never touches the database, so the rules
are easy to test on their own.
"""
import re
from datetime import date
from decimal import Decimal

from app.extract import FIELDS, parse_date

AMOUNT_RE = re.compile(r"^\d[\d,]*(\.\d{1,2})?$")


def clean_amount(text):
    """'Rs. 13,971.20', '13971.2' or '15,930/-' -> '13971.20' style. None if it is not a valid amount."""
    t = re.sub(r"(?i)^\s*(rs\.?|inr|₹)\s*", "", text or "").replace("/-", "").strip()
    if not AMOUNT_RE.match(t):
        return None
    return f"{Decimal(t.replace(',', '')):.2f}"


def check_review(fields, decision, corrections, note):
    """Check a review before it is saved.

    fields       the invoice's stored fields (from get_invoice)
    decision     "approve" or "reject"
    corrections  {field name: value typed by the reviewer}; blank = keep the extracted value
    note         the reviewer's comment (required when rejecting)

    Returns (final_values, errors). final_values holds cleaned values, and only when approving.
    """
    errors = [f"{name}: unknown field" for name in sorted(set(corrections) - set(FIELDS))]

    if decision == "reject":
        if not (note or "").strip():
            errors.append("note: a reason is required when rejecting")
        return {}, errors

    final = {}
    for name in FIELDS:
        typed = (corrections.get(name) or "").strip()
        value = typed or (fields[name]["extracted_value"] or "")
        if not value:
            errors.append(f"{name}: a value is required to approve")
            continue
        if name == "date":
            iso = parse_date(value)
            if iso is None:
                errors.append(f"date: '{value}' is not a valid date")
                continue
            if iso > date.today().isoformat():
                errors.append(f"date: {iso} is in the future")
                continue
            value = iso
        elif name in ("total", "tax"):
            amount = clean_amount(value)
            if amount is None:
                errors.append(f"{name}: '{value}' is not a valid amount")
                continue
            value = amount
        final[name] = value

    if "total" in final and "tax" in final:
        total, tax = Decimal(final["total"]), Decimal(final["tax"])
        if total <= 0:
            errors.append("total: must be more than 0")
        elif tax >= total:
            errors.append("tax: must be less than the total")

    return (final if not errors else {}), errors
