"""DocFlow HTTP API.

n8n (or any client) uploads a PDF to POST /extract and gets the fields back as JSON.

Run from the project root:
    python -m uvicorn app.api:app --port 8000
Then open http://127.0.0.1:8000/docs to try it in the browser.
"""
import os
import tempfile

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import RedirectResponse

from app.extract import extract

MAX_BYTES = 10 * 1024 * 1024  # 10 MB is plenty for an invoice

app = FastAPI(title="DocFlow AI", version="0.1.0")


@app.get("/", include_in_schema=False)
def root():
    """Opening the bare address shows the interactive docs instead of a 404."""
    return RedirectResponse(url="/docs")


@app.get("/health")
def health():
    """Quick check that the service is running (n8n can call this first)."""
    return {"status": "ok"}


@app.post("/extract")
async def extract_invoice(file: UploadFile = File(...)):
    """Upload one invoice PDF; get invoice_no, date, total, supplier, tax with evidence."""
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
    finally:
        os.unlink(tmp.name)

    result["file"] = file.filename  # report the user's file name, not the temp path
    return result
