from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api import app
from app.db import connect, save_extraction, save_review
from app.review import clean_amount
from tests.test_db import SAMPLE

DEV = Path(__file__).resolve().parent.parent / "samples" / "dev"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DOCFLOW_DB", str(tmp_path / "test.db"))
    return TestClient(app)


def create(client, name="dev_01.pdf"):
    with open(DEV / name, "rb") as f:
        return client.post("/invoices", files={"file": (name, f, "application/pdf")}).json()


def review(client, invoice_id, **body):
    return client.post(f"/invoices/{invoice_id}/review", json=body)


def test_approve_without_changes_keeps_extracted_values(client):
    inv = create(client)
    r = review(client, inv["invoice_id"], decision="approve")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "approved"
    assert body["reviewed_at"]
    for field in body["fields"].values():
        assert field["final_value"] == field["extracted_value"]
        assert field["corrected"] is False


def test_corrections_are_cleaned_and_marked(client):
    inv = create(client)
    r = review(client, inv["invoice_id"], decision="approve",
               fields={"total": "Rs. 13,972.00", "date": "05/10/2026"})
    fields = r.json()["fields"]
    assert fields["total"]["final_value"] == "13972.00"
    assert fields["total"]["corrected"] is True
    assert fields["date"]["final_value"] == "2026-10-05"
    assert fields["date"]["corrected"] is True
    assert fields["supplier"]["corrected"] is False


def test_blank_correction_keeps_the_extracted_value(client):
    inv = create(client)
    r = review(client, inv["invoice_id"], decision="approve", fields={"total": "   "})
    assert r.json()["fields"]["total"]["final_value"] == inv["fields"]["total"]["extracted_value"]


def test_scanned_invoice_needs_every_value_typed_in(client):
    inv = create(client, "dev_12.pdf")          # scanned: the rules extracted nothing
    r = review(client, inv["invoice_id"], decision="approve")
    assert r.status_code == 422
    errors = r.json()["detail"]
    assert len(errors) == 5 and all("required" in e for e in errors)
    # still pending, so the reviewer can type the values from the paper copy and approve
    r = review(client, inv["invoice_id"], decision="approve", fields={
        "invoice_no": "SI-2026-0001", "date": "2026-11-02", "total": "11,800",
        "supplier": "Typed By Reviewer", "tax": "1800"})
    assert r.status_code == 200
    assert r.json()["status"] == "approved"


@pytest.mark.parametrize("fields,message", [
    ({"date": "31/02/2026"}, "not a valid date"),
    ({"date": "2999-01-01"}, "in the future"),
    ({"total": "abc"}, "not a valid amount"),
    ({"tax": "99999999"}, "less than the total"),
    ({"total": "0"}, "more than 0"),
    ({"discount": "10"}, "unknown field"),
])
def test_bad_values_are_refused_and_nothing_is_saved(client, fields, message):
    inv = create(client)
    r = review(client, inv["invoice_id"], decision="approve", fields=fields)
    assert r.status_code == 422
    assert any(message in e for e in r.json()["detail"])
    assert client.get(f"/invoices/{inv['invoice_id']}").json()["status"] == "pending_review"


def test_reject_needs_a_reason(client):
    inv = create(client)
    assert review(client, inv["invoice_id"], decision="reject").status_code == 422
    r = review(client, inv["invoice_id"], decision="reject", note="Duplicate of an invoice already paid")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "rejected"
    assert body["review_note"] == "Duplicate of an invoice already paid"
    assert all(f["final_value"] is None for f in body["fields"].values())


def test_invoice_can_only_be_reviewed_once(client):
    inv = create(client)
    assert review(client, inv["invoice_id"], decision="approve").status_code == 200
    r = review(client, inv["invoice_id"], decision="reject", note="changed my mind")
    assert r.status_code == 409
    assert client.get(f"/invoices/{inv['invoice_id']}").json()["status"] == "approved"


def test_unknown_invoice_gives_404(client):
    assert review(client, 999, decision="approve").status_code == 404


def test_unknown_decision_is_refused(client):
    inv = create(client)
    assert review(client, inv["invoice_id"], decision="maybe").status_code == 422


def test_database_accepts_only_one_review(tmp_path):
    conn = connect(tmp_path / "t.db")
    invoice_id = save_extraction(conn, SAMPLE)
    assert save_review(conn, invoice_id, "reject", {}, "first") is True
    assert save_review(conn, invoice_id, "approve", {}, "second") is False


@pytest.mark.parametrize("text,expected", [
    ("Rs. 13,971.20", "13971.20"),
    ("13971.2", "13971.20"),
    ("15,930/-", "15930.00"),
    ("INR 500", "500.00"),
    ("12.345", None),
    ("-5", None),
    ("", None),
])
def test_clean_amount(text, expected):
    assert clean_amount(text) == expected


def test_reviewer_can_type_dates_with_dashes_or_dots(client):
    # two different invoices: approving the same one twice would (rightly) be blocked as a duplicate
    for name, typed in (("dev_01.pdf", "05-10-2026"), ("dev_02.pdf", "05.10.2026")):
        inv = create(client, name)
        r = review(client, inv["invoice_id"], decision="approve", fields={"date": typed})
        assert r.status_code == 200, r.text
        assert r.json()["fields"]["date"]["final_value"] == "2026-10-05"
