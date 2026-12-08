from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api import app

DEV = Path(__file__).resolve().parent.parent / "samples" / "dev"


@pytest.fixture
def client(tmp_path, monkeypatch):
    # Every test gets its own empty database, so the real data/docflow.db is never touched.
    monkeypatch.setenv("DOCFLOW_DB", str(tmp_path / "test.db"))
    return TestClient(app)


def upload(client, path):
    with open(path, "rb") as f:
        return client.post("/invoices", files={"file": (path.name, f, "application/pdf")})


def test_upload_saves_invoice_for_review(client):
    r = upload(client, DEV / "dev_01.pdf")
    assert r.status_code == 201                      # 201 = "Created"
    body = r.json()
    assert body["invoice_id"] == 1
    assert body["status"] == "pending_review"
    assert body["file"] == "dev_01.pdf"
    assert body["fields"]["invoice_no"]["extracted_value"] == "BL-2026-3290"
    assert body["fields"]["invoice_no"]["final_value"] is None


def test_saved_invoice_can_be_read_back(client):
    created = upload(client, DEV / "dev_01.pdf").json()
    r = client.get(f"/invoices/{created['invoice_id']}")
    assert r.status_code == 200
    assert r.json() == created


def test_unknown_invoice_gives_404(client):
    assert client.get("/invoices/999").status_code == 404


def test_scanned_invoice_is_saved_with_its_flags(client):
    body = upload(client, DEV / "dev_12.pdf").json()
    assert "scanned" in body["flags"]
    assert body["fields"]["total"]["extracted_status"] == "missing"


def test_rejected_upload_is_not_saved(client, tmp_path):
    fake = tmp_path / "notes.pdf"
    fake.write_text("not a pdf")
    assert upload(client, fake).status_code == 400
    assert client.get("/invoices/1").status_code == 404