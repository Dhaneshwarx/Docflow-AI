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
        "fields": {
            r["name"]: {
                **{k: r[k] for k in r.keys() if k != "name"},
                # True when a reviewer changed what the rules extracted
                "corrected": r["final_value"] is not None and r["final_value"] != r["extracted_value"],
            }
            for r in rows
        },
    }


def save_review(conn, invoice_id, decision, final_values, note):
    """Record a person's decision. Returns False if the invoice was no longer waiting for review."""
    status = "approved" if decision == "approve" else "rejected"
    with conn:
        # "AND status = 'pending_review'" makes the check and the change one single step:
        # if two reviews arrive at the same moment, only the first one can match.
        cur = conn.execute(
            "UPDATE invoices SET status = ?, reviewed_at = ?, review_note = ?"
            " WHERE id = ? AND status = 'pending_review'",
            (status, now(), (note or "").strip() or None, invoice_id),
        )
        if cur.rowcount != 1:
            return False
        conn.executemany(
            "UPDATE fields SET final_value = ? WHERE invoice_id = ? AND name = ?",
            [(value, invoice_id, name) for name, value in final_values.items()],
        )
    return True


DUPLICATE_SQL = """
SELECT i.id, i.status
FROM invoices AS i
JOIN fields   AS n ON n.invoice_id = i.id AND n.name = 'invoice_no'
JOIN fields   AS s ON s.invoice_id = i.id AND s.name = 'supplier'
WHERE LOWER(TRIM(COALESCE(n.final_value, n.extracted_value))) = LOWER(TRIM(?))
  AND LOWER(TRIM(COALESCE(s.final_value, s.extracted_value))) = LOWER(TRIM(?))
  AND i.id != ?
ORDER BY i.id
"""


def find_duplicates(conn, invoice_no, supplier, exclude_id=0, statuses=("pending_review", "approved")):
    """Ids of other invoices with the same invoice number and supplier (case and outer spaces ignored).

    Uses the reviewed value when there is one, otherwise the extracted value.
    Rejected invoices are ignored by default: rejecting a copy must not block the real one.
    """
    if not invoice_no or not supplier:
        return []
    rows = conn.execute(DUPLICATE_SQL, (invoice_no, supplier, exclude_id)).fetchall()
    return [r["id"] for r in rows if r["status"] in statuses]


FIELD_NAMES = ("invoice_no", "date", "total", "supplier", "tax")

LIST_SQL = """
SELECT i.id AS invoice_id, i.file_name AS file, i.status, i.uploaded_at, i.reviewed_at, i.flags,
       MAX(CASE WHEN f.name = 'invoice_no' THEN COALESCE(f.final_value, f.extracted_value) END) AS invoice_no,
       MAX(CASE WHEN f.name = 'supplier'   THEN COALESCE(f.final_value, f.extracted_value) END) AS supplier,
       MAX(CASE WHEN f.name = 'total'      THEN COALESCE(f.final_value, f.extracted_value) END) AS total
FROM invoices AS i
JOIN fields   AS f ON f.invoice_id = i.id
WHERE (? IS NULL OR i.status = ?)
GROUP BY i.id
ORDER BY i.id DESC
LIMIT ?
"""


def list_invoices(conn, status=None, limit=100):
    """Newest first. Shows the reviewed value when there is one, otherwise the extracted value."""
    rows = conn.execute(LIST_SQL, (status, status, limit)).fetchall()
    return [{**dict(r), "flags": json.loads(r["flags"])} for r in rows]


def oldest_pending(conn):
    """Id of the invoice that has waited longest for review, or None."""
    row = conn.execute("SELECT id FROM invoices WHERE status = 'pending_review' ORDER BY id LIMIT 1").fetchone()
    return row["id"] if row else None


STATS_SQL = """
SELECT f.name,
       COUNT(*)                                                                   AS approved,
       SUM(CASE WHEN f.final_value IS NOT f.extracted_value THEN 1 ELSE 0 END)    AS corrected,
       SUM(CASE WHEN f.extracted_status = 'found'
                 AND f.final_value IS NOT f.extracted_value THEN 1 ELSE 0 END)    AS found_but_corrected
FROM fields   AS f
JOIN invoices AS i ON i.id = f.invoice_id
WHERE i.status = 'approved'
GROUP BY f.name
"""


def review_stats(conn):
    """Invoice counts by status, and per field how often a reviewer had to correct the extracted value.

    found_but_corrected counts the dangerous case: the rules said "found" but were wrong.
    """
    counts = {"pending_review": 0, "approved": 0, "rejected": 0}
    for r in conn.execute("SELECT status, COUNT(*) AS n FROM invoices GROUP BY status"):
        counts[r["status"]] = r["n"]
    by_name = {r["name"]: r for r in conn.execute(STATS_SQL)}
    fields = {}
    for name in FIELD_NAMES:
        r = by_name.get(name)
        approved = r["approved"] if r else 0
        corrected = r["corrected"] if r else 0
        fields[name] = {
            "approved": approved,
            "corrected": corrected,
            "found_but_corrected": r["found_but_corrected"] if r else 0,
            "correction_rate": round(corrected / approved, 3) if approved else 0.0,
        }
    return {"invoices": counts, "fields": fields}
