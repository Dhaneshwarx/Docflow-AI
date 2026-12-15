# DocFlow AI

Local-first invoice processing with a person in the loop. Upload a supplier invoice PDF; rules extract five fields (invoice number, date, total, supplier, tax), each with the exact line of PDF text it came from as evidence. A reviewer checks the values in a form, corrects anything wrong, and approves or rejects. Approved invoices export to CSV. Duplicates are flagged and can't be approved twice. An optional local AI model (Ollama) suggests only the fields the rules missed, and every suggestion must quote a real line of the PDF.

**Status: v1.0** (portfolio version). Upload → extract → review queue → approve/reject → CSV works end to end with n8n forms, FastAPI and SQLite. 202 automated tests. Measured honestly on synthetic invoices, including a set of new layouts scored once: rules alone 70%, rules + a local model (qwen3.5:4b) 92.5% with no new wrong values (see [Results](#results)).

## Architecture

```
Browser --upload PDF--> n8n form (Docker, port 5678)
                            |  POST /invoices  (multipart, field "file")
                            v  via host.docker.internal:8000
                        FastAPI (Python, on the host)
                            |  pdf_text.py -> extract.py (rules) -> [llm.py: optional local AI for missed fields]
                            |  -> duplicate check -> db.py (SQLite): saved as "pending_review"
                            v
Browser <--review page-- n8n form: evidence table + correction boxes + Approve/Reject + note
                            |  POST /invoices/{id}/review  (JSON)
                            v
                        FastAPI: review.py checks values, duplicate check, db.py saves final values
                            |
Browser <--result page-- Approved / Rejected / Not saved (with reasons) / API not running

Review queue workflow:  GET /queue/next -> same review page (a manager reviews later, or retries)
GET /export.csv -> approved invoices only        GET /stats -> how often reviewers corrected each field
```

## How it works

1. **Read** (`app/pdf_text.py`): text of each page with pdfplumber, plus word positions; labels the document `typed`, `scanned` or `mixed`.
2. **Extract** (`app/extract.py`): rules find each field and return `value`, `page`, `source_line` (the evidence) and `status`: `found`, `ambiguous` or `missing`. Scanned PDFs are flagged, never guessed.
3. **AI help, optional** (`app/llm.py`): only fields marked `missing`/`ambiguous` go to a local Ollama model. It must answer with the value and the exact PDF line; the code keeps a suggestion only if that line exists and the value can be read from it. Kept values get status `suggested`, so a person still checks them.
4. **Store** (`app/db.py`): SQLite with two tables. `invoices` holds one row per upload and its review status; `fields` holds five rows per invoice with the **extracted value** and the **final value** a person approved.
5. **Review** (`app/review.py`): checks a reviewer's decision before anything is saved.
6. **Export** (`app/export.py`): one SQL query pivots the five field rows of each approved invoice into one CSV row.
7. **Workflows** (`n8n/`): v0.1 extract-only, v0.5 upload + review, and the review queue.

### API

| Method | Path | What it does |
|---|---|---|
| `POST` | `/extract` | Extract fields from an uploaded PDF. Nothing is stored. |
| `POST` | `/invoices` | Extract, check for duplicates, save as `pending_review`. Returns `201` with the saved invoice. |
| `GET` | `/invoices` | List invoices, newest first. Optional `?status=pending_review\|approved\|rejected`. |
| `GET` | `/invoices/{id}` | One invoice: extracted values, evidence, status, final values. `404` if unknown. |
| `POST` | `/invoices/{id}/review` | `{"decision": "approve" or "reject", "fields": {corrections}, "note": "..."}` |
| `GET` | `/queue/next` | The invoice that has waited longest for review. `404` when nothing is waiting. |
| `GET` | `/export.csv` | Approved invoices only, final values, plus which fields were corrected. |
| `GET` | `/stats` | Counts by status, and per field how often reviewers corrected the extracted value. |
| `GET` | `/health` | Liveness check. Also shows `ai_model`: the Ollama model that is switched on, or `null` for rules only. |

Uploads are checked for size (10 MB max) and a real PDF header before anything is read or saved.

### Review rules

- A blank correction keeps the extracted value; a typed one replaces it.
- **Approve** needs all five values; the date must be real and not in the future (accepted as `15/02/2026`, `15-02-2026`, `15.02.2026`, `2026-02-15`, `15-Feb-2026` or written out; stored as `YYYY-MM-DD`); amounts are cleaned (`Rs. 13,971.20` → `13971.20`); total must be more than 0 and tax less than the total.
- **Reject** needs a note explaining why.
- **Duplicates**: an upload with the same supplier + invoice number as an existing invoice is flagged `possible_duplicate_of_<id>`; approving a second copy of an already approved invoice is refused (case and spaces ignored). Rejected copies never block the real one.
- Each invoice can be reviewed **once**. The status check and the update are one SQL statement (`UPDATE ... WHERE status = 'pending_review'`), so a second review gets `409 Conflict`.
- Problems come back as `422` with a list of reasons; nothing is saved and the invoice stays in the queue.
- The CSV export prefixes values that start with `=`, `+`, `-` or `@` with `'`, so text from a PDF can't run as a spreadsheet formula.

## Results

Full details in [docs/results.md](docs/results.md); AI comparison in [docs/ai_results.md](docs/ai_results.md). Pass rules: [docs/acceptance.md](docs/acceptance.md).

| Set | Invoices | Fields correct (typed) | Flagged for a person (safe) | Wrong but marked found (dangerous) | Scanned flagged |
|---|---|---|---|---|---|
| dev (rules written on these) | 12 | 55/55 | 0 | 0 | 1/1 |
| test | 8 | 35/35 | 0 | 0 | 1/1 |
| unseen, before fixes | 6 | 22/30 (73%) | – | – | – |
| unseen, after fixes (now used for tuning) | 6 | 30/30 | 0 | 0 | – |
| **fresh: new layouts, scored once** | 8 | **28/40 (70%)** | 10 | 2 | – |
| **fresh, rules + local AI** (qwen3.5:4b, verified suggestions) | 8 | **37/40 (92.5%)** | 1 | 2 | – |

Every value put forward has a source line that exists in the PDF. The fresh scores are the honest ones. The AI filled 9 of the 10 gaps, each backed by a real PDF line, invented nothing where a field truly doesn't exist, and added no wrong values; it took about 7.6 s per invoice that needed it on a laptop (16 GB RAM, RTX 2050 with 4 GB). The two dangerous errors are supplier names merged with text from the other half of the page; the rules mark them "found", so the AI is never asked about them.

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
python -m scripts.evaluate fresh
python -m pytest
```

The database is created at `data/docflow.db` on first use (kept out of Git). Set `DOCFLOW_DB` to use another file.

### Full demo with n8n

```
# 1. Start n8n in Docker (first time only; afterwards it starts with Docker Desktop)
docker run -d --name n8n -p 5678:5678 -v n8n_data:/home/node/.n8n -e GENERIC_TIMEZONE=Asia/Kolkata -e TZ=Asia/Kolkata --restart unless-stopped docker.n8n.io/n8nio/n8n

# 2. Import the workflows (first time, and after a workflow file changes)
foreach ($f in "docflow_v0_5_review.json", "docflow_review_queue.json") {
  docker cp "n8n\$f" "n8n:/home/node/$f"; docker exec n8n n8n import:workflow --input="/home/node/$f" }

# 3. Start the API so the container can reach it
python -m uvicorn app.api:app --host 0.0.0.0 --port 8000

# 4. http://localhost:5678 -> "DocFlow v0.5 - Review" (upload + review) or "DocFlow - Review queue" -> Execute workflow
# 5. Approved invoices: http://localhost:8000/export.csv   Statistics: http://localhost:8000/stats
```

`--host 0.0.0.0` lets the n8n container reach the API through `host.docker.internal`. If Windows Firewall asks, allow **Private networks only**. A step-by-step demo script is in [docs/DEMO.md](docs/DEMO.md).

To save workflow changes back to the repo (the clean step removes the owner's name and email that n8n adds to exports):

```
docker exec n8n n8n export:workflow --all --pretty --output=/home/node/docflow_workflows.json
docker cp n8n:/home/node/docflow_workflows.json n8n\docflow_workflows.json
python scripts/clean_n8n_export.py n8n\docflow_workflows.json
```

### Optional: AI help with Ollama

```
# Compare rules only vs rules + AI on all sample sets (Ollama app running); writes docs/ai_results.md
python -m scripts.ai_experiment                    # or: --model llama3.2:3b

# Use it in the API: only fields the rules missed, as "suggested" values
$env:DOCFLOW_AI_MODEL = "qwen3.5:4b"
python -m uvicorn app.api:app --host 0.0.0.0 --port 8000
```

## Project structure

```
app/        pdf_text.py (read + classify), extract.py (rules), llm.py (optional AI help),
            db.py (SQLite), review.py (review checks), export.py (CSV), api.py (FastAPI)
n8n/        docflow_v0_5_review.json (upload + review), docflow_review_queue.json (review queue),
            docflow_workflows.json (v0.1 extract-only)
samples/    dev/, test/, unseen/, fresh/ : synthetic invoice PDFs + labels.csv
scripts/    make_samples.py, make_unseen.py, make_fresh.py (generate invoices), evaluate.py (score),
            ai_experiment.py (rules vs rules + AI), clean_n8n_export.py (strip personal data from exports)
tests/      pytest (202): reading, rules, layouts, API, database, review, duplicates, queue, export,
            AI help (with fake models), scoring, and checks on the workflow files
docs/       CODE_AND_N8N.md (every module and n8n node explained), acceptance.md, results.md, ai_results.md, DEMO.md, INTERVIEW.md
```

## Data

All invoices are generated by the scripts in `scripts/`. Supplier and buyer names are fictional. No real invoices are included.

## Tech stack

Python 3.12, pdfplumber, pypdfium2, FastAPI, Uvicorn, SQLite, pytest, ReportLab (sample generation), n8n, Docker, Ollama (optional).

## Known limitations

- All invoices are synthetic, and the same author wrote the fresh layouts knowing how the rules work. Real invoices from other companies are the next real test.
- Two-column layouts can merge left and right text into one line; this caused both dangerous errors on the fresh set (supplier name). Fix: use word positions to keep columns apart, as `value_below()` already does for table headers.
- The AI check proves the evidence line is real, not that it is the right field (a PO number would pass as an invoice number). That's why AI values are only `suggested` and a person reviews them.
- A value split over two lines (CGST + SGST) can't be quoted from one line, so the AI check rejects it; the reviewer fills it in.
- Scanned PDFs are flagged but not read (no OCR yet).
- Single-user design: SQLite, no login for reviewers. A multi-user version would add authentication and a server database such as PostgreSQL.

## Roadmap

- [x] n8n upload form -> API -> result page (v0.1)
- [x] Human review in an n8n form, stored in SQLite with original and final values (v0.5)
- [x] CSV export of approved invoices only (v0.5)
- [x] Review queue: review later or retry a "Not saved" review without uploading again
- [x] Clear "API not running" page in the workflows
- [x] Duplicate detection: flag repeat uploads, block approving the same invoice twice
- [x] A fresh set of new layouts for an honest score
- [x] Optional local AI (Ollama) for missed fields, with evidence checks: fresh set 70% → 92.5%, no new wrong values
- [ ] Column-aware reading to remove the two "wrong but found" supplier errors (then a new fresh set)
- [ ] OCR for scanned invoices
- [ ] Test on real invoices (with permission), and reviewer login
