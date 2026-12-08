"""SQLite storage for DocFlow.

One database file (data/docflow.db by default) with two tables:

invoices  one row per uploaded PDF: file name, upload time, doc type, flags,
          review status (pending_review / approved / rejected), review note.
fields    five rows per invoice: what the rules extracted (value, status,
          source line, page) and, after review, the final value a person approved.

Keeping both the extracted value and the final value shows how often
reviewers had to correct each field.
"""
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "docflow.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS invoices (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    file_name    TEXT NOT NULL,
    uploaded_at  TEXT NOT NULL,
    doc_type     TEXT NOT NULL,
    flags        TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'pending_review'
                 CHECK (status IN ('pending_review', 'approved', 'rejected')),
    reviewed_at  TEXT,
    review_note  TEXT
);
CREATE TABLE IF NOT EXISTS fields (
    invoice_id        INTEGER NOT NULL REFERENCES invoices(id),
    name              TEXT NOT NULL,
    extracted_value   TEXT,
    extracted_status  TEXT NOT NULL,
    source_line       TEXT,
    page              INTEGER,
    final_value       TEXT,
    PRIMARY KEY (invoice_id, name)
);
"""


def connect(db_path=None):
    """Open the database (creating the file and tables the first time)."""
    path = Path(db_path or os.environ.get("DOCFLOW_DB", DEFAULT_DB))
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row          # rows behave like dicts: row["status"]
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def save_extraction(conn, result):
    """Store one extraction result as a new invoice awaiting review. Returns its id."""
    with conn:  # one transaction: both tables are written, or neither
        cur = conn.execute(
            "INSERT INTO invoices (file_name, uploaded_at, doc_type, flags) VALUES (?, ?, ?, ?)",
            (result["file"], now(), result["doc_type"], json.dumps(result["flags"])),
        )
        invoice_id = cur.lastrowid
        conn.executemany(
            "INSERT INTO fields (invoice_id, name, extracted_value, extracted_status, source_line, page)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            [(invoice_id, name, f["value"], f["status"], f["source_line"], f["page"])
             for name, f in result["fields"].items()],
        )
    return invoice_id


def get_invoice(conn, invoice_id):
    """Return one invoice with its fields as a dict, or None if it doesn't exist."""
    row = conn.execute("SELECT * FROM invoices WHERE id = ?", (invoice_id,)).fetchone()
    if row is None:
        return None
    rows = conn.execute(
        "SELECT name, extracted_value, extracted_status, source_line, page, final_value"
        " FROM fields WHERE invoice_id = ? ORDER BY rowid",
        (invoice_id,),
    ).fetchall()
    return {
        "invoice_id": row["id"],
        "file": row["file_name"],
        "uploaded_at": row["uploaded_at"],
        "doc_type": row["doc_type"],
        "flags": json.loads(row["flags"]),
        "status": row["status"],
        "reviewed_at": row["reviewed_at"],
        "review_note": row["review_note"],
        "fields": {r["name"]: {k: r[k] for k in r.keys() if k != "name"} for r in rows},
    }
