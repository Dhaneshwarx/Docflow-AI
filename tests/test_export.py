import csv
import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api import app
from app.export import COLUMNS, safe_cell

DEV = Path(__file__).resolve().parent.parent / "samples" / "dev"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DOCFLOW_DB", str(tmp_path / "test.db"))
    return TestClient(app)


def create(client, name):
    with open(DEV / name, "rb") as f:
        return client.post("/invoices", files={"file": (name, f, "application/pdf")}).json()["invoice_id"]


def review(client, invoice_id, **body):
    r = client.post(f"/invoices/{invoice_id}/review", json=body)
    assert r.status_code == 200, r.text


def download(client):
    r = client.get("/export.csv")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert "docflow_approved.csv" in r.headers["content-disposition"]
    return list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig"))))


def test_empty_export_has_only_the_header(client):
    r = client.get("/export.csv")
    first_line = r.content.decode("utf-8-sig").splitlines()[0]
    assert first_line.split(",") == COLUMNS
    assert download(client) == []


def test_only_approved_invoices_are_exported(client):
    approved = create(client, "dev_01.pdf")
    rejected = create(client, "dev_02.pdf")
    create(client, "dev_03.pdf")                              # stays pending
    review(client, approved, decision="approve", fields={"total": "13,972.00"})
    review(client, rejected, decision="reject", note="Wrong buyer")

    rows = download(client)
    assert len(rows) == 1
    row = rows[0]
    assert row["invoice_id"] == str(approved)
    assert row["file"] == "dev_01.pdf"
    assert row["invoice_no"] == "BL-2026-3290"
    assert row["date"] == "2026-10-04"
    assert row["total"] == "13972.00"                       # the corrected value, not the extracted one
    assert row["supplier"] == "Guindy Software Solutions"
    assert row["tax"] == "2131.20"
    assert row["reviewed_at"]
    assert row["corrected_fields"] == "total"


def test_scanned_invoice_typed_in_by_hand_shows_all_fields_corrected(client):
    invoice_id = create(client, "dev_12.pdf")
    review(client, invoice_id, decision="approve", fields={
        "invoice_no": "SI-1", "date": "2026-11-02", "total": "118", "supplier": "Typed", "tax": "18"})
    row = download(client)[0]
    assert set(row["corrected_fields"].split(";")) == {"invoice_no", "date", "total", "supplier", "tax"}


def test_formula_like_values_are_made_safe(client):
    invoice_id = create(client, "dev_01.pdf")
    review(client, invoice_id, decision="approve", fields={"supplier": '=HYPERLINK("http://evil.example","Click")'})
    assert download(client)[0]["supplier"].startswith("'=")


@pytest.mark.parametrize("value,expected", [
    ("=1+1", "'=1+1"), ("+91 98400", "'+91 98400"), ("-5", "'-5"), ("@SUM(A1)", "'@SUM(A1)"),
    ("Guindy Software Solutions", "Guindy Software Solutions"), (None, ""), ("13971.20", "13971.20"),
])
def test_safe_cell(value, expected):
    assert safe_cell(value) == expected
