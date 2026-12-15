from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api import app
from app.db import connect, find_duplicates, save_extraction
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


def test_second_upload_is_flagged_as_possible_duplicate(client):
    first = create(client)
    second = create(client)
    assert not any(f.startswith("possible_duplicate") for f in first["flags"])
    assert f"possible_duplicate_of_{first['invoice_id']}" in second["flags"]


def test_same_invoice_cannot_be_approved_twice(client):
    first, second = create(client), create(client)
    assert review(client, first["invoice_id"], decision="approve").status_code == 200
    r = review(client, second["invoice_id"], decision="approve")
    assert r.status_code == 422
    assert "duplicate" in r.json()["detail"][0]
    assert client.get(f"/invoices/{second['invoice_id']}").json()["status"] == "pending_review"
    # the copy can still be rejected
    assert review(client, second["invoice_id"], decision="reject", note="Duplicate of #1").status_code == 200


def test_duplicate_check_ignores_case_and_spaces(client):
    first = create(client, "dev_01.pdf")
    assert review(client, first["invoice_id"], decision="approve").status_code == 200
    other = create(client, "dev_02.pdf")          # different invoice, typed in to look like the first one
    r = review(client, other["invoice_id"], decision="approve",
               fields={"invoice_no": "bl-2026-3290", "supplier": "  guindy software solutions "})
    assert r.status_code == 422 and "duplicate" in r.json()["detail"][0]


def test_rejected_copy_does_not_block_the_real_one(client):
    copy = create(client)
    assert review(client, copy["invoice_id"], decision="reject", note="Blurred copy").status_code == 200
    real = create(client)
    assert not any(f.startswith("possible_duplicate") for f in real["flags"])
    assert review(client, real["invoice_id"], decision="approve").status_code == 200


def test_invoices_without_number_are_never_called_duplicates(client):
    create(client, "dev_12.pdf")                  # scanned: no invoice number
    second = create(client, "dev_12.pdf")
    assert not any(f.startswith("possible_duplicate") for f in second["flags"])


def test_find_duplicates_in_the_database(tmp_path):
    conn = connect(tmp_path / "t.db")
    a = save_extraction(conn, SAMPLE)
    b = save_extraction(conn, SAMPLE)
    assert find_duplicates(conn, "BL-2026-3290", "Guindy Software Solutions", exclude_id=b) == [a]
    assert find_duplicates(conn, None, "Guindy Software Solutions") == []
    assert find_duplicates(conn, "BL-2026-3290", "Guindy Software Solutions", statuses=("approved",)) == []
