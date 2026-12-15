from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api import app

DEV = Path(__file__).resolve().parent.parent / "samples" / "dev"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DOCFLOW_DB", str(tmp_path / "test.db"))
    return TestClient(app)


def create(client, name):
    with open(DEV / name, "rb") as f:
        return client.post("/invoices", files={"file": (name, f, "application/pdf")}).json()["invoice_id"]


def review(client, invoice_id, **body):
    return client.post(f"/invoices/{invoice_id}/review", json=body)


def test_list_is_empty_at_first(client):
    assert client.get("/invoices").json() == []


def test_list_shows_newest_first_and_filters_by_status(client):
    a, b, c = create(client, "dev_01.pdf"), create(client, "dev_02.pdf"), create(client, "dev_03.pdf")
    review(client, a, decision="approve")
    review(client, b, decision="reject", note="Wrong buyer")

    everything = client.get("/invoices").json()
    assert [row["invoice_id"] for row in everything] == [c, b, a]

    approved = client.get("/invoices", params={"status": "approved"}).json()
    assert len(approved) == 1
    row = approved[0]
    assert row["file"] == "dev_01.pdf" and row["invoice_no"] == "BL-2026-3290"
    assert row["supplier"] == "Guindy Software Solutions" and row["total"] == "13971.20"
    assert row["flags"] == []

    assert client.get("/invoices", params={"status": "maybe"}).status_code == 422
    assert len(client.get("/invoices", params={"limit": 2}).json()) == 2


def test_queue_gives_the_oldest_waiting_invoice(client):
    first, second = create(client, "dev_01.pdf"), create(client, "dev_02.pdf")
    assert client.get("/queue/next").json()["invoice_id"] == first
    review(client, first, decision="approve")
    assert client.get("/queue/next").json()["invoice_id"] == second
    review(client, second, decision="reject", note="Not ours")
    r = client.get("/queue/next")
    assert r.status_code == 404 and "No invoices" in r.json()["detail"]


def test_not_saved_review_can_be_retried_from_the_queue(client):
    invoice_id = create(client, "dev_02.pdf")
    assert review(client, invoice_id, decision="approve", fields={"date": "31-02-2026"}).status_code == 422
    assert client.get("/queue/next").json()["invoice_id"] == invoice_id      # still waiting, nothing lost
    assert review(client, invoice_id, decision="approve", fields={"date": "15-02-2026"}).status_code == 200


def test_stats_count_statuses_and_corrections(client):
    a, b, c = create(client, "dev_01.pdf"), create(client, "dev_02.pdf"), create(client, "dev_03.pdf")
    review(client, a, decision="approve")                                   # nothing corrected
    review(client, b, decision="approve", fields={"total": "30,000.00"})    # rules found 30985.50: corrected
    stats = client.get("/stats").json()
    assert stats["invoices"] == {"pending_review": 1, "approved": 2, "rejected": 0}
    total = stats["fields"]["total"]
    assert total == {"approved": 2, "corrected": 1, "found_but_corrected": 1, "correction_rate": 0.5}
    assert stats["fields"]["supplier"]["corrected"] == 0
    assert list(stats["fields"]) == ["invoice_no", "date", "total", "supplier", "tax"]
    assert c  # third invoice stays pending


def test_stats_on_an_empty_database(client):
    stats = client.get("/stats").json()
    assert stats["invoices"] == {"pending_review": 0, "approved": 0, "rejected": 0}
    assert stats["fields"]["date"] == {"approved": 0, "corrected": 0, "found_but_corrected": 0, "correction_rate": 0.0}
