"""DocFlow HTTP API.

n8n (or any client) uploads a PDF and gets the fields back as JSON.

    POST /extract              extract only, nothing is stored
    POST /invoices             extract and save for human review (returns invoice_id)
    GET  /invoices/{id}        read one saved invoice
    POST /invoices/{id}/review approve (with optional corrections) or reject (with a reason)
    GET  /export.csv           download approved invoices (final values) as CSV
    GET  /invoices             list invoices (optionally ?status=pending_review|approved|rejected)
    GET  /queue/next           the invoice that has waited longest for review
    GET  /stats                counts by status + how often reviewers corrected each field

Optional AI help: set DOCFLOW_AI_MODEL (e.g. "llama3.2:3b") and Ollama fills fields the rules
missed, as verified "suggested" values (see app/llm.py).

Run from the project root:
    python -m uvicorn app.api:app --port 8000
Then open http://127.0.0.1:8000/docs to try it in the browser.
"""
import os
import tempfile
from contextlib import closing
from typing import Literal

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel, Field

from app.db import (connect, find_duplicates, get_invoice, list_invoices, oldest_pending, review_stats,
                    save_extraction, save_review)
from app import llm
from app.export import approved_rows, to_csv
from app.extract import extract
from app.pdf_text import read_pages
from app.review import check_review

MAX_BYTES = 10 * 1024 * 1024  # 10 MB is plenty for an invoice

app = FastAPI(title="DocFlow AI", version="0.5.0")


class ReviewIn(BaseModel):
    """What a reviewer sends. Example: {"decision": "approve", "fields": {"total": "13,971.20"}}"""

    decision: Literal["approve", "reject"]
    fields: dict[str, str | None] = Field(default_factory=dict)  # corrections; blank = keep extracted value
    note: str | None = None


@app.get("/", include_in_schema=False)
def root():
    """Opening the bare address shows the interactive docs instead of a 404."""
    return RedirectResponse(url="/docs")


@app.get("/health")
def health():
    """Quick check that the service is running. "ai_model" is the Ollama model switched on, or null (rules only)."""
    return {"status": "ok", "ai_model": os.environ.get("DOCFLOW_AI_MODEL") or None}


async def _extract_upload(file: UploadFile):
    """Check the uploaded file, run the extraction rules, return the result dict."""
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Empty file.")
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="File is larger than 10 MB.")
    # Check the file's first bytes, not just its name: every PDF starts with "%PDF".
    if not data.startswith(b"%PDF"):
        raise HTTPException(status_code=400, detail="Not a PDF file.")

    # pdfplumber reads from a path, so save the upload to a temporary file.
    # delete=False + manual removal works on Windows, where an open temp file can't be reopened.
    tmp = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
    try:
        tmp.write(data)
        tmp.close()
        try:
            result = extract(tmp.name)
        except Exception:
            raise HTTPException(status_code=422, detail="Could not read this PDF (damaged or encrypted?).")
        model = os.environ.get("DOCFLOW_AI_MODEL")
        if model:
            # Off unless switched on. Only fields the rules missed are asked about, and every
            # suggestion must quote a real line of this PDF (see app/llm.py).
            llm.ai_fill(result, read_pages(tmp.name), model)
    finally:
        os.unlink(tmp.name)

    result["file"] = file.filename  # report the user's file name, not the temp path
    return result


@app.post("/extract")
async def extract_invoice(file: UploadFile = File(...)):
    """Upload one invoice PDF; get invoice_no, date, total, supplier, tax with evidence. Nothing is stored."""
    return await _extract_upload(file)


@app.post("/invoices", status_code=201)
async def create_invoice(file: UploadFile = File(...)):
    """Upload one invoice PDF; extract it and save it as 'pending_review'. Returns the saved invoice."""
    result = await _extract_upload(file)
    # closing() makes sure the database connection is closed when the block ends.
    with closing(connect()) as conn:
        # Same supplier + invoice number already uploaded (and not rejected)? Flag it for the reviewer.
        fields = result["fields"]
        for other_id in find_duplicates(conn, fields["invoice_no"]["value"], fields["supplier"]["value"]):
            result["flags"].append(f"possible_duplicate_of_{other_id}")
        invoice_id = save_extraction(conn, result)
        return get_invoice(conn, invoice_id)


@app.get("/invoices/{invoice_id}")
def read_invoice(invoice_id: int):
    """Read one saved invoice: extracted values, evidence, review status and final values."""
    with closing(connect()) as conn:
        invoice = get_invoice(conn, invoice_id)
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    return invoice


@app.post("/invoices/{invoice_id}/review")
def review_invoice(invoice_id: int, review: ReviewIn):
    """Approve (optionally correcting fields) or reject (with a reason). Each invoice can be reviewed once."""
    with closing(connect()) as conn:
        invoice = get_invoice(conn, invoice_id)
        if invoice is None:
            raise HTTPException(status_code=404, detail="Invoice not found.")
        if invoice["status"] != "pending_review":
            raise HTTPException(
                status_code=409, detail=f"Invoice is already {invoice['status']}; it cannot be reviewed again."
            )
        final_values, errors = check_review(invoice["fields"], review.decision, review.fields, review.note)
        if errors:
            raise HTTPException(status_code=422, detail=errors)
        if review.decision == "approve":
            # Never approve the same supplier + invoice number twice: that is how invoices get paid twice.
            approved = find_duplicates(conn, final_values["invoice_no"], final_values["supplier"],
                                       exclude_id=invoice_id, statuses=("approved",))
            if approved:
                raise HTTPException(status_code=422, detail=[
                    f"invoice_no: {final_values['invoice_no']} from {final_values['supplier']} is already "
                    f"approved as invoice #{approved[0]} (duplicate) - reject this one instead"])
        if not save_review(conn, invoice_id, review.decision, final_values, review.note):
            raise HTTPException(status_code=409, detail="Invoice was reviewed by someone else just now.")
        return get_invoice(conn, invoice_id)


@app.get("/export.csv")
def export_approved():
    """Download every approved invoice (final values only) as a CSV file. Pending and rejected ones are left out."""
    with closing(connect()) as conn:
        rows = approved_rows(conn)
    # "utf-8-sig" adds a small marker at the start so Excel reads the file as UTF-8 (e.g. the ₹ sign).
    return Response(
        content=to_csv(rows).encode("utf-8-sig"),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="docflow_approved.csv"'},
    )


@app.get("/invoices")
def list_all_invoices(
    status: Literal["pending_review", "approved", "rejected"] | None = None,
    limit: int = Query(100, ge=1, le=500),
):
    """Newest first: id, file, status, times, flags and the main values (reviewed value if there is one)."""
    with closing(connect()) as conn:
        return list_invoices(conn, status, limit)


@app.get("/queue/next")
def next_for_review():
    """The invoice that has waited longest for review. 404 when nothing is waiting."""
    with closing(connect()) as conn:
        invoice_id = oldest_pending(conn)
        if invoice_id is None:
            raise HTTPException(status_code=404, detail="No invoices are waiting for review.")
        return get_invoice(conn, invoice_id)


@app.get("/stats")
def stats():
    """Invoice counts by status, and per field how often reviewers corrected the extracted value."""
    with closing(connect()) as conn:
        return review_stats(conn)
