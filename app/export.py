"""CSV export of approved invoices.

approved_rows() turns the five field rows of each approved invoice into one row
(a "pivot" with CASE + GROUP BY). to_csv() writes those rows as CSV text.
"""
import csv
import io

COLUMNS = ["invoice_id", "file", "invoice_no", "date", "total", "supplier", "tax",
           "reviewed_at", "corrected_fields"]

EXPORT_SQL = """
SELECT i.id                                                         AS invoice_id,
       i.file_name                                                  AS file,
       MAX(CASE WHEN f.name = 'invoice_no' THEN f.final_value END)  AS invoice_no,
       MAX(CASE WHEN f.name = 'date'       THEN f.final_value END)  AS date,
       MAX(CASE WHEN f.name = 'total'      THEN f.final_value END)  AS total,
       MAX(CASE WHEN f.name = 'supplier'   THEN f.final_value END)  AS supplier,
       MAX(CASE WHEN f.name = 'tax'        THEN f.final_value END)  AS tax,
       i.reviewed_at                                                AS reviewed_at,
       GROUP_CONCAT(CASE WHEN f.final_value IS NOT f.extracted_value THEN f.name END, ';')
                                                                    AS corrected_fields
FROM invoices AS i
JOIN fields   AS f ON f.invoice_id = i.id
WHERE i.status = 'approved'
GROUP BY i.id
ORDER BY i.id
"""


def approved_rows(conn):
    """One dict per approved invoice, final values only."""
    return [dict(r) for r in conn.execute(EXPORT_SQL).fetchall()]


def safe_cell(value):
    """Stop spreadsheet programs from running text as a formula ("CSV injection").

    Supplier names and invoice numbers come from untrusted PDFs. A value that starts
    with = + - @ (or a tab / carriage return) gets a leading apostrophe, so Excel
    shows it as plain text instead of running it.
    """
    if value is None:
        return ""
    text = str(value)
    if text[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def to_csv(rows):
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(COLUMNS)
    for row in rows:
        writer.writerow([safe_cell(row[c]) for c in COLUMNS])
    return buf.getvalue()
