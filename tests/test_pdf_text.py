import csv
from pathlib import Path

import pytest

from app.pdf_text import PageText, classify, read_pages

DEV = Path(__file__).resolve().parent.parent / "samples" / "dev"


def load_labels():
    with open(DEV / "labels.csv", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@pytest.mark.parametrize("row", load_labels(), ids=lambda r: r["file"])
def test_dev_samples_classified_correctly(row):
    pages = read_pages(DEV / row["file"])
    expected = "scanned" if row["kind"] == "scanned" else "typed"
    assert classify(pages) == expected


def test_typed_page_contains_its_invoice_number():
    row = next(r for r in load_labels() if r["kind"] == "normal")
    pages = read_pages(DEV / row["file"])
    assert any(row["invoice_no"] in line for line in pages[0].lines)


def test_mixed_when_only_some_pages_have_text():
    pages = [PageText(1, "Invoice No: INV-1 total 100.00", ["x"]), PageText(2, "", [])]
    assert classify(pages) == "mixed"


def test_missing_file_raises():
    with pytest.raises(FileNotFoundError):
        read_pages(DEV / "does_not_exist.pdf")
