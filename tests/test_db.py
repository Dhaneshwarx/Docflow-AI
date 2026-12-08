import sqlite3

import pytest

from app.db import connect, get_invoice, save_extraction

SAMPLE = {
    "file": "dev_01.pdf",
    "doc_type": "typed",
    "flags": ["tax_missing"],
    "fields": {
        "invoice_no": {"value": "BL-2026-3290", "page": 1, "source_line": "Bill No. BL-2026-3290", "status": "found"},
        "date": {"value": "2026-10-04", "page": 1, "source_line": "Bill Date: 04/10/2026", "status": "found"},
        "total": {"value": "13971.20", "page": 1, "source_line": "Grand Total Rs. 13,971.20", "status": "found"},
        "supplier": {"value": "Guindy Software Solutions", "page": 1, "source_line": "From: Guindy Software Solutions", "status": "found"},
        "tax": {"value": None, "page": None, "source_line": None, "status": "missing"},
    },
}


def test_save_and_read_back(tmp_path):
    conn = connect(tmp_path / "t.db")
    invoice_id = save_extraction(conn, SAMPLE)
    inv = get_invoice(conn, invoice_id)
    assert inv["status"] == "pending_review"
    assert inv["file"] == "dev_01.pdf"
    assert inv["flags"] == ["tax_missing"]
    assert inv["fields"]["invoice_no"]["extracted_value"] == "BL-2026-3290"
    assert inv["fields"]["tax"]["extracted_status"] == "missing"
    assert inv["fields"]["total"]["final_value"] is None      # nobody has reviewed it yet
    assert list(inv["fields"]) == ["invoice_no", "date", "total", "supplier", "tax"]


def test_ids_count_up(tmp_path):
    conn = connect(tmp_path / "t.db")
    assert save_extraction(conn, SAMPLE) == 1
    assert save_extraction(conn, SAMPLE) == 2


def test_unknown_invoice_returns_none(tmp_path):
    assert get_invoice(connect(tmp_path / "t.db"), 999) is None


def test_database_refuses_an_invalid_status(tmp_path):
    conn = connect(tmp_path / "t.db")
    invoice_id = save_extraction(conn, SAMPLE)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE invoices SET status = 'maybe' WHERE id = ?", (invoice_id,))
        