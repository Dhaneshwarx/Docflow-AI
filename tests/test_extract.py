import csv
from pathlib import Path

import pytest

from app.extract import extract, parse_amount, parse_date

DEV = Path(__file__).resolve().parent.parent / "samples" / "dev"


def labels():
    with open(DEV / "labels.csv", encoding="utf-8") as f:
        return list(csv.DictReader(f))


TYPED = [r for r in labels() if r["kind"] != "scanned"]


@pytest.mark.parametrize("text,expected", [
    ("Date: 24/11/2026", "2026-11-24"),
    ("Dated 05-Jan-2026", "2026-01-05"),
    ("Bill Date: 2026-03-09", "2026-03-09"),
    ("no date here", None),
])
def test_parse_date_formats(text, expected):
    assert parse_date(text) == expected


@pytest.mark.parametrize("text,expected", [
    ("1,23,456.50", "123456.50"),   # Indian grouping
    ("123,456.50", "123456.50"),    # western grouping
    ("600.00", "600.00"),
])
def test_parse_amount(text, expected):
    assert parse_amount(text) == expected


@pytest.mark.parametrize("row", TYPED, ids=lambda r: r["file"])
@pytest.mark.parametrize("field", ["invoice_no", "date", "total", "supplier", "tax"])
def test_dev_field_matches_label(row, field):
    got = extract(DEV / row["file"])["fields"][field]
    if row[field]:
        assert got["status"] == "found"
        assert got["value"] == row[field]
        assert got["page"] == 1
    else:
        assert got["status"] == "missing"


def test_two_totals_picks_grand_total():
    row = next(r for r in labels() if r["kind"] == "two_totals")
    got = extract(DEV / row["file"])["fields"]["total"]
    assert got["value"] == row["total"]
    assert "Grand Total" in got["source_line"]


def test_scanned_is_flagged_not_guessed():
    row = next(r for r in labels() if r["kind"] == "scanned")
    result = extract(DEV / row["file"])
    assert "scanned" in result["flags"]
    assert all(f["status"] == "missing" for f in result["fields"].values())


def test_missing_invoice_no_is_flagged():
    row = next(r for r in labels() if r["kind"] == "missing_invoice_no")
    assert "invoice_no_missing" in extract(DEV / row["file"])["flags"]


def test_split_gst_is_summed_with_both_lines_as_evidence():
    row = next(r for r in TYPED if r["template"] == "1")
    got = extract(DEV / row["file"])["fields"]["tax"]
    assert got["value"] == row["tax"]
    assert "CGST" in got["source_line"] and "SGST" in got["source_line"]


def test_gstin_line_is_not_read_as_tax():
    row = next(r for r in TYPED if r["template"] in ("0", "2"))
    got = extract(DEV / row["file"])["fields"]["tax"]
    assert "GSTIN" not in got["source_line"]
