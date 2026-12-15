"""Lock in the fixes made after the unseen-layout run (28 Nov)."""
import csv
from pathlib import Path

import pytest

from app.extract import extract, parse_amount, parse_date

UNSEEN = Path(__file__).resolve().parent.parent / "samples" / "unseen"


def labels():
    with open(UNSEEN / "labels.csv", encoding="utf-8") as f:
        return {r["template"]: r for r in csv.DictReader(f)}


def fields(template):
    row = labels()[template]
    return row, extract(UNSEEN / row["file"])["fields"]


@pytest.mark.parametrize("text,expected", [
    ("Date of Issue: 25th November 2026", "2026-11-25"),
    ("Date: Nov 2, 2026", "2026-11-02"),
    ("1st Sept 2026", "2026-09-01"),
    ("Date: 15-02-2026", "2026-02-15"),       # dashes, day first (found in the v0.5 review test)
    ("Dated 15.02.2026", "2026-02-15"),       # dots, day first
    ("31-02-2026", None),                     # 31 February does not exist
    ("2026-02-15", "2026-02-15"),             # ISO still wins over the new patterns
])
def test_written_dates(text, expected):
    assert parse_date(text) == expected


def test_amount_without_paise_and_slash_dash():
    assert parse_amount("15,930") == "15930.00"


def test_table_header_value_read_from_column_below():
    row, f = fields("u1")
    assert f["invoice_no"]["value"] == row["invoice_no"]       # not the word "Invoice"
    assert f["date"]["value"] == row["date"]                   # Invoice Date column, not Due Date
    assert row["invoice_no"] in f["invoice_no"]["source_line"]


def test_net_amount_with_slash_dash_is_the_total():
    row, f = fields("u2")
    assert f["total"]["value"] == row["total"]                 # not the Sub Total
    assert "Net Amount" in f["total"]["source_line"]


def test_sold_by_and_invoice_hash_labels():
    row, f = fields("u2")
    assert f["supplier"]["value"] == row["supplier"]
    assert f["invoice_no"]["value"] == row["invoice_no"]


def test_supplier_from_signature_block():
    row, f = fields("u3")
    assert f["supplier"]["value"] == row["supplier"]
    assert f["supplier"]["status"] == "found"


def test_igst_counts_as_tax():
    row, f = fields("u3")
    assert f["tax"]["value"] == row["tax"]


def test_totals_on_page_two_and_balance_due_ignored():
    row, f = fields("u4")
    assert f["total"]["value"] == row["total"]                 # 33,600 not Balance Due 23,600
    assert f["total"]["page"] == 2


def test_po_date_is_not_the_invoice_date():
    row, f = fields("u6")
    assert f["date"]["value"] == row["date"]
    assert f["date"]["status"] == "found"
    assert "Invoice Date" in f["date"]["source_line"]
