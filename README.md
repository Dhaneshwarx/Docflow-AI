# DocFlow AI

Local-first invoice processing with a person in the loop. Upload a supplier invoice PDF; rules extract five fields (invoice number, date, total, supplier, tax), each with the exact line of PDF text it came from as evidence. A reviewer checks the values in a form, corrects anything wrong, and approves or rejects. Approved invoices export to CSV. Scanned (image-only) invoices are flagged, never guessed.

**Status: v0.5.** Upload → extract → human review → approved-only CSV works end to end (n8n forms + FastAPI + SQLite). Measured on synthetic invoices. Error handling, duplicate detection and AI help for hard fields are next (see [Roadmap](#roadmap)).

## Architecture

```
Browser --upload PDF--> n8n form (Docker, port 5678)
                            |  POST /invoices  (multipart, field "file")
                            v  via host.docker.internal:8000
                        FastAPI (Python, on the host)
                            |  pdf_text.py -> extract.py -> db.py (SQLite)
                            v  saved as "pending_review", returns invoice_id + fields + evidence
Browser <--review page-- n8n form: evidence table + correction boxes + Approve/Reject + note
                            |  POST /invoices/{id}/review  (JSON)
                            v
                        FastAPI: review.py checks the values, db.py saves final values
                            |
Browser <--result page-- n8n form ending: Approved / Rejected / Not saved (with reasons)

GET /export.csv  ->  approved invoices only, final values
```

## How it works

1. **Read** (`app/pdf_text.py`): pulls text from each page with pdfplumber and labels the document `typed`, `scanned` or `mixed`.
2. **Extract** (`app/extract.py`): finds each field with rules and returns `value`, `page`, `source_line` (the evidence) and `status` (`found`, `ambiguous` or `missing`).
3. **Store** (`app/db.py`): SQLite, two tables. `invoices` holds one row per upload with its review status; `fields` holds five rows per invoice with both the **extracted value** and the **final value** a person approved, so every correction is on record.
4. **Review** (`app/review.py`): checks a reviewer's decision before anything is saved.
5. **Export** (`app/export.py`): one SQL query pivots the five field rows of each approved invoice into one CSV row.
6. **Workflows** (`n8n/`): v0.1 shows extracted fields; v0.5 adds the review page and decision.

### API

| Method | Path | What it does |
|---|---|---|
| `POST` | `/extract` | Extract fields from an uploaded PDF. Nothing is stored. |
| `POST` | `/invoices` | Extract and save as `pending_review`. Returns `201` with the saved invoice. |
| `GET` | `/invoices/{id}` | Read one invoice: extracted values, evidence, status, final values. `404` if unknown. |
| `POST` | `/invoices/{id}/review` | `{"decision": "approve" or "reject", "fields": {corrections}, "note": "..."}` |
| `GET` | `/export.csv` | Approved invoices only, final values, plus which fields were corrected. |
| `GET` | `/health` | Liveness check. |

Uploads are checked for size (10 MB max) and a real PDF header before anything is read or saved.

### Review rules

- A blank correction keeps the extracted value; a typed one replaces it.
- **Approve** needs all five values; the date must be real and not in the future (stored as `YYYY-MM-DD`); amounts are cleaned (`Rs. 13,971.20` → `13971.20`); total must be more than 0 and tax less than the total.
- **Reject** needs a note explaining why.
- Each invoice can be reviewed **once**. The status check and the update are a single SQL statement (`UPDATE ... WHERE status = 'pending_review'`), so a second review gets `409 Conflict`.
- Problems come back as `422` with a list of reasons; nothing is saved.
- The CSV export prefixes values that start with `=`, `+`, `-` or `@` with `'`, so text from a PDF can't run as a spreadsheet formula.

## Results

Full details in [docs/results.md](docs/results.md). Pass rules are in [docs/acceptance.md](docs/acceptance.md).

| Set | Invoices | Fields correct (typed invoices) | Scanned flagged |
|---|---|---|---|
| dev | 12 | 55/55 | 1/1 |
| test | 8 | 35/35 | 1/1 |
| unseen layouts, before fixes | 6 | 22/30 (73%) | – |
| unseen layouts, after fixes | 6 | 30/30 | – |

Every `found` value has a source line that exists in the PDF. 145 automated tests (`python -m pytest`).

**Honest caveats:**
- All invoices are synthetic, made by this project's own generators.
- The rules were fixed while looking at the unseen set, so it is no longer truly unseen. A fresh set of new layouts is the next real test.

## Run it (Windows PowerShell)

### API only

```
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt

# API: then open http://127.0.0.1:8000/docs
python -m uvicorn app.api:app --port 8000

# One invoice from the command line
python -m app.extract samples/dev/dev_01.pdf

# Score against labels / run tests
python -m scripts.evaluate dev
python -m pytest
```

The database is created at `data/docflow.db` on first use (kept out of Git). Set `DOCFLOW_DB` to use another file.

### Full demo with n8n

```
# 1. Start n8n in Docker (first time only; afterwards it starts with Docker Desktop)
docker run -d --name n8n -p 5678:5678 -v n8n_data:/home/node/.n8n -e GENERIC_TIMEZONE=Asia/Kolkata -e TZ=Asia/Kolkata --restart unless-stopped docker.n8n.io/n8nio/n8n

# 2. Import the workflows (first time only)
docker cp n8n\docflow_v0_5_review.json n8n:/home/node/docflow_v0_5_review.json
docker exec n8n n8n import:workflow --input=/home/node/docflow_v0_5_review.json
docker cp n8n\docflow_workflows.json n8n:/home/node/docflow_workflows.json
docker exec n8n n8n import:workflow --input=/home/node/docflow_workflows.json

# 3. Start the API so the container can reach it
python -m uvicorn app.api:app --host 0.0.0.0 --port 8000

# 4. Open http://localhost:5678, open "DocFlow v0.5 - Review", click Execute workflow, upload a PDF from samples/
# 5. Approved invoices: http://localhost:8000/export.csv
```

`--host 0.0.0.0` lets the n8n container reach the API through `host.docker.internal`. If Windows Firewall asks, allow **Private networks only**.

To save workflow changes back to the repo (the clean step removes the owner's name and email that n8n adds to exports):

```
docker exec n8n n8n export:workflow --all --pretty --output=/home/node/docflow_workflows.json
docker cp n8n:/home/node/docflow_workflows.json n8n\docflow_workflows.json
python scripts/clean_n8n_export.py n8n\docflow_workflows.json
```

## Project structure

```
app/        pdf_text.py (read + classify), extract.py (rules), db.py (SQLite),
            review.py (review checks), export.py (CSV), api.py (FastAPI)
n8n/        docflow_v0_5_review.json (review workflow), docflow_workflows.json (v0.1 extract workflow)
samples/    dev/, test/, unseen/ : synthetic invoice PDFs + labels.csv
scripts/    make_samples.py, make_unseen.py (generate invoices), evaluate.py (score),
            clean_n8n_export.py (strip personal data from workflow exports)
tests/      pytest: text reading, extraction, unseen layouts, API, database, review, export
docs/       acceptance.md (pass rules), results.md (scores)
```

## Data

All invoices are generated by `scripts/make_samples.py` and `scripts/make_unseen.py`. Supplier and buyer names are fictional. No real invoices are included.

## Tech stack

Python 3.12, pdfplumber, pypdfium2, FastAPI, Uvicorn, SQLite, pytest, ReportLab (sample generation), n8n, Docker.

## Roadmap

- [x] n8n upload form -> API -> result page (v0.1)
- [x] Human review in an n8n form, stored in SQLite with original and final values (v0.5)
- [x] CSV export of approved invoices only (v0.5)
- [ ] Error paths: API down -> n8n error workflow; retry a "Not saved" review without uploading again
- [ ] Duplicate detection: flag an invoice number already approved for the same supplier
- [ ] Local LLM (Ollama) help only for fields the rules mark `ambiguous` or `missing`
- [ ] A fresh set of unseen layouts for an honest score
