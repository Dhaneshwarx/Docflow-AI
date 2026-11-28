import csv
from pathlib import Path

from fastapi.testclient import TestClient

from app.api import app

client = TestClient(app)
DEV = Path(__file__).resolve().parent.parent / "samples" / "dev"


def label(kind):
    with open(DEV / "labels.csv", encoding="utf-8") as f:
        return next(r for r in csv.DictReader(f) if r["kind"] == kind)


def upload(path, name=None, content_type="application/pdf"):
    with open(path, "rb") as f:
        return client.post("/extract", files={"file": (name or path.name, f, content_type)})


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_extract_typed_invoice_returns_all_fields():
    row = label("normal")
    r = upload(DEV / row["file"])
    assert r.status_code == 200
    body = r.json()
    assert body["file"] == row["file"]
    assert body["doc_type"] == "typed"
    for field in ("invoice_no", "date", "total", "supplier", "tax"):
        assert body["fields"][field]["value"] == row[field]
        assert body["fields"][field]["status"] == "found"
    assert body["flags"] == []


def test_scanned_invoice_is_flagged():
    r = upload(DEV / label("scanned")["file"])
    assert r.status_code == 200
    assert "scanned" in r.json()["flags"]


def test_non_pdf_is_rejected(tmp_path):
    fake = tmp_path / "notes.pdf"            # right extension, wrong content
    fake.write_text("hello, I am not a PDF")
    r = upload(fake)
    assert r.status_code == 400
    assert "Not a PDF" in r.json()["detail"]


def test_empty_file_is_rejected(tmp_path):
    empty = tmp_path / "empty.pdf"
    empty.write_bytes(b"")
    assert upload(empty).status_code == 400


def test_damaged_pdf_gives_422(tmp_path):
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"%PDF-1.4\n this is not really a pdf body")
    assert upload(broken).status_code == 422


def test_missing_file_field_gives_422():
    assert client.post("/extract").status_code == 422


def test_root_redirects_to_docs():
    r = client.get("/", follow_redirects=False)
    assert r.status_code in (302, 307)
    assert r.headers["location"] == "/docs"
