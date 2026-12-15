# DocFlow AI: code and n8n guide

This guide explains every part of DocFlow in plain English: the Python code, the database, the API, the scripts, the tests and the three n8n workflows. It was written from the real files of v1.0 (202 tests passing), not from memory.

How to use it: read sections 1 to 4 once to understand the whole system, then use the tables as a reference. Related files: [README.md](../README.md) (summary, results, how to run), [DEMO.md](DEMO.md) (4-minute demo), [INTERVIEW.md](INTERVIEW.md) (interview answers).

## 1. The idea in one minute

DocFlow reads a supplier invoice PDF and finds five fields: **invoice number, date, total, supplier, tax**. A person then checks them and approves or rejects the invoice. Rules (code you can read) do the first pass. An optional small AI model, running on the same laptop, helps only with fields the rules could not find.

Six design rules explain most of the code:

1. **Evidence for every value.** Each field carries the exact PDF line it came from (`source_line`) and the page.
2. **Honest status.** `found` (clear), `ambiguous` (several candidates), `missing` (nothing found), `suggested` (found by the AI and checked by code). The code prefers "missing" to a guess. Scanned PDFs are flagged, never guessed.
3. **A person decides.** Nothing is approved automatically. Both what the machine extracted and what the person approved are stored.
4. **The AI is a helper, not a judge.** It sees only the gaps, must quote a real PDF line, and the code checks the quote and the value before keeping anything.
5. **Fail safe.** Bad input, a stopped AI or a duplicate never saves something wrong: the API answers with a reason and the invoice stays in the queue.
6. **Local only.** PDFs, database and AI model all stay on the laptop.

## 2. The journey of one invoice

```
Browser --PDF--> n8n form "Upload invoice"            (Docker, port 5678)
                   | POST /invoices  (multipart, field "file")
                   v                                   via host.docker.internal:8000
FastAPI  api.py  _extract_upload
   1. checks: not empty, <= 10 MB, starts with "%PDF"      (else 400 / 413)
   2. pdf_text.py   read_pages + classify                  typed / scanned / mixed
   3. extract.py    rules -> 5 fields, each with value, page, source_line, status
   4. llm.py        ONLY if DOCFLOW_AI_MODEL is set: ask Ollama for missing/ambiguous
                    fields, keep only answers that pass the evidence check
   5. db.py         find_duplicates -> flag "possible_duplicate_of_<id>"
   6. db.py         save_extraction -> invoice saved as "pending_review"   (201)
                   v
n8n "Build review page" + "Review page": evidence table, 5 boxes, Approve/Reject, Note
                   | POST /invoices/{id}/review  (JSON)
                   v
FastAPI  review_invoice
   1. 404 if unknown, 409 if not "pending_review"
   2. review.py     check_review -> final values, or a list of reasons (422)
   3. approve only: refuse if the same supplier + invoice number is already approved (422)
   4. db.py         save_review: one atomic UPDATE; a lost race gives 409
                   v
n8n "Result" page: Approved / Rejected / Not saved (with the reasons)

Later:  GET /export.csv (approved invoices only)     GET /stats (how often reviewers corrected each field)
        n8n "DocFlow - Review queue" opens the oldest waiting invoice (GET /queue/next)
```

## 3. Folder map

| Path | What it holds |
|---|---|
| `app/pdf_text.py` | Reads PDF text and word positions; decides typed / scanned / mixed |
| `app/extract.py` | The rules that find the five fields |
| `app/llm.py` | Optional AI help through Ollama, plus the checks on its answers |
| `app/db.py` | SQLite storage and every SQL query except the CSV one |
| `app/review.py` | The rules a review must pass before it is saved |
| `app/export.py` | The CSV export (SQL query + safe CSV writing) |
| `app/api.py` | The FastAPI web service that ties everything together |
| `n8n/` | Three workflow files: `docflow_v0_5_review.json`, `docflow_review_queue.json`, `docflow_workflows.json` |
| `scripts/` | Sample generators, scoring, the AI experiment, the n8n export cleaner |
| `samples/` | Synthetic invoice PDFs with answers: `dev` (12), `test` (8), `unseen` (6), `fresh` (8), each with a `labels.csv` |
| `tests/` | 202 automated tests (section 9) |
| `docs/` | `acceptance.md`, `results.md`, `ai_results.md`, `DEMO.md`, `INTERVIEW.md`, this guide |
| `data/` | The SQLite file `docflow.db`, created on first use and kept out of Git |

Settings come from three environment variables:

| Variable | Meaning | Default |
|---|---|---|
| `DOCFLOW_DB` | Path of the SQLite file | `data/docflow.db` in the project |
| `DOCFLOW_AI_MODEL` | Ollama model to use for AI help (for example `qwen3.5:4b`). Not set = rules only | not set |
| `OLLAMA_URL` | Where Ollama listens | `http://localhost:11434` |

Ports: API 8000, n8n 5678, Ollama 11434.

## 4. Data shapes (what the pieces pass around)

### 4.1 Extraction result: what `extract()` returns and `POST /extract` answers

A real example (`samples/fresh/fresh_06.pdf`, rules only):

```json
{
  "file": "fresh_06.pdf",
  "doc_type": "typed",
  "fields": {
    "invoice_no": {"value": "HI-0425", "page": 1, "source_line": "Seller: Horizon Imports LLP Invoice Number: HI-0425", "status": "found"},
    "date":       {"value": "2026-11-30", "page": 1, "source_line": "Consignee: DocFlow Demo Buyer Pvt Ltd, Chennai 600001 Invoice Date: 30 Nov 2026", "status": "found"},
    "total":      {"value": null, "page": null, "source_line": null, "status": "missing"},
    "supplier":   {"value": "Horizon Imports LLP", "page": 1, "source_line": "Seller: Horizon Imports LLP Invoice Number: HI-0425", "status": "found"},
    "tax":        {"value": null, "page": null, "source_line": null, "status": "missing"}
  },
  "flags": ["total_missing", "tax_missing"]
}
```

With the AI switched on, `/extract` (only) adds an `ai` report: `{"model": "qwen3.5:4b", "asked": ["total", "tax"], "accepted": ["total", "tax"], "rejected": [], "error": null, "seconds": 7.6, "skipped": null}`. The `/invoices` answers do not include it.

### 4.2 Saved invoice: what `GET /invoices/{id}` and `POST /invoices` answer

Same invoice after saving with the AI on (a stand-in model answered; see section 8):

```json
{
  "invoice_id": 1, "file": "fresh_06.pdf", "uploaded_at": "2026-12-15T18:14:23+00:00",
  "doc_type": "typed", "flags": ["total_suggested", "tax_suggested"],
  "status": "pending_review", "reviewed_at": null, "review_note": null,
  "fields": {
    "total": {"extracted_value": "21000.00", "extracted_status": "suggested", "source_line": "Total due: 21,000.00",
              "page": 1, "final_value": null, "corrected": false},
    "...": "the other four fields have the same shape"
  }
}
```

`final_value` stays `null` until a person approves. `corrected` is true when the approved value differs from the extracted one.

### 4.3 Words with a fixed meaning

| Word | Values | Where it appears |
|---|---|---|
| Field status | `found`, `ambiguous`, `missing`, `suggested` | every field |
| Invoice status | `pending_review`, `approved`, `rejected` | `invoices.status` (the database refuses any other value) |
| Document type | `typed`, `scanned`, `mixed` | `doc_type` |
| Flag | `scanned`, `mixed`, `<field>_missing`, `<field>_ambiguous`, `<field>_suggested`, `ai_error`, `possible_duplicate_of_<id>` | `flags` list: things a reviewer should look at |

## 5. The code, file by file

### 5.1 `app/pdf_text.py`: read the PDF

| Item | What it does |
|---|---|
| `PageText` | One page: `page_no` (starts at 1), `text`, `lines` (non-empty, trimmed), `words` (each word with `x0` and `top`, its position on the page) |
| `read_pages(path)` | Opens the PDF with pdfplumber and returns a list of `PageText`. Raises `FileNotFoundError` if the file is missing |
| `classify(pages)` | `typed` if every page has at least 20 characters of text (`MIN_CHARS_PER_PAGE`), `scanned` if none does, otherwise `mixed` |

A *typed* PDF has a text layer the code can read. A *scanned* PDF is only a picture of a page, so there is nothing to read and DocFlow flags it instead of guessing (no OCR yet). Run `python -m app.pdf_text samples/dev` to see the type of each sample.

### 5.2 `app/extract.py`: the rules

`extract(path)` reads the pages, classifies them and runs one finder per field. For a scanned or mixed document every field is `missing` and the document type is added to `flags`.

**How a field gets its status (`_decide`).** Each finder collects candidates `(value, page, line)`. No candidate: `missing`. All candidates have the same value: `found`. Different values compete: `ambiguous`, and the first one is kept as a suggestion for the reviewer.

| Field | What the rules look for |
|---|---|
| `invoice_no` | A label (`Invoice No`, `Invoice No.`, `Invoice Number`, `Invoice #`, `Inv #`, `Bill No`) followed by an ID of letters, digits, `/` and `-`. The ID must contain a digit, so "Bill To:" never matches. If the label has no value next to it, `value_below()` reads the word directly under the label (table layout). Result is upper-cased |
| `date` | A date label (`Invoice Date`, `Bill Date`, `Date of Issue`, `Dated`, `Date`) and the date after it. Labels preceded by PO, Order, Due, Delivery, Shipping, Supply or Payment are skipped, so a PO date is never taken for the invoice date. If the label has no date next to it, the date under it is used. With no labelled date at all, every date on the page is a candidate (all the same = found, different = ambiguous) |
| `total` | Strong labels first: `Grand Total`, `Total Amount`, `Amount Payable`, `Total Payable`, `Net Amount`, `Net Payable`, `Invoice Total`, `Total (INR)`, followed by an amount at the end of the line. Only if none exists, a plain `Total` is used (weak: on some invoices it is the amount before tax). `Subtotal` and `Balance Due` never count as the total |
| `supplier` | Rule 1: a seller label (`From:`, `Sold By:`, `Seller:`, `Supplier:`, `Vendor:`) on page 1; text after an invoice-number label on the same line is cut off. Rule 2: the line just above the line that contains `GSTIN`. Rule 3: a `For <name>` line followed by a line containing "Authorised Signatory". Fallback: the first of the first five lines that is not a title and has no colon, marked `ambiguous` |
| `tax` | Every line with `CGST`, `SGST`, `IGST` or `GST` (`@ 9%` is optional) and an amount at the end of the line. The amounts are added. One `GST` line, one `IGST` line, or exactly one `CGST` + one `SGST` is `found`; anything else is `ambiguous`. The evidence is all the lines joined with ` | `. `GSTIN` is not read as tax |

Helpers worth knowing:

| Helper | What it does |
|---|---|
| `parse_date(text)` | First date in the text as `YYYY-MM-DD`, or `None`. Accepts `24/11/2026`, `24-11-2026`, `24.11.2026` (day first, the Indian way), `24-Nov-2026`, `2026-11-24`, `25th November 2026`, `Nov 2, 2026`. An impossible date such as `31-02-2016` gives `None` |
| `parse_amount(text)` | `1,23,456.50`, `123,456.50` or `15,930` becomes `123456.50` / `15930.00` (always two decimals) |
| `value_below(page, label)` | Table layout: labels in one row, values in the row below. Finds the label's words by position and returns the word under the first label word (5 to 30 points down, less than 25 points to the left or right) plus the line it sits on |
| `AMOUNT` | Optional `Rs.` / `INR` / `₹`, digits with commas, optional paise, optional `/-`, at the end of the line |

Run one invoice: `python -m app.extract samples/dev/dev_01.pdf` prints the JSON of section 4.1.

### 5.3 `app/llm.py`: optional AI help

Switched on only when `DOCFLOW_AI_MODEL` is set. Ollama runs on the same laptop, so invoice text never leaves it. The requests bypass any internet proxy (`_LOCAL` opener).

`ai_fill(result, pages, model)` works in this order:

1. **Choose what to ask.** Fields whose status is `missing` or `ambiguous`. Scanned and mixed documents are skipped (`info["skipped"]`). If the rules found everything, nothing is sent.
2. **Ask.** `build_prompt` sends the invoice text and the list of wanted fields with a short definition each (`FIELD_HELP`). The model must answer in JSON that matches `schema_for(targets)`: for each field a `value` and a `line` copied from the invoice. Settings: `temperature 0` (same input, same answer), `think: false`, 180 second timeout. If Ollama says it does not accept `think`, the call is repeated without it.
3. **Check every answer (`verify`).** Both checks must pass:
   - `find_line`: the quoted line really exists in the PDF (spaces and capitals ignored, at least 6 characters, so a tiny "quote" cannot match anything).
   - `value_from_line`: the value can be read from that line. A date must be one of the dates written on the line; a total or tax must equal one of the numbers on the line; an invoice number must contain a digit and appear in the line; a supplier must appear in the line.
4. **Keep or drop.** A passing answer replaces the field with status `suggested`, the real line as evidence, and the flag `<field>_suggested` (the old `<field>_missing` / `<field>_ambiguous` flag is removed). A failing answer is listed in `rejected` when the model gave a value, and the rules' result stays.
5. **Never break the pipeline.** If Ollama is stopped, times out or answers badly, the rules' result is kept, `info["error"]` explains and the flag `ai_error` is added.

Fields the rules marked `found` are never sent, so the AI cannot change them. Known weakness: the check proves the line is real, not that it is the right line (a PO number quoted from "PO No: 4500012345" would pass as an invoice number). That is why AI values are only `suggested` and a person reviews every invoice.

Other functions: `list_models()` (what Ollama has installed), `ollama_chat()` (the HTTP call), `dates_in(line)`.

### 5.4 `app/db.py`: SQLite storage

One file, two tables, created automatically by `connect()` (`CREATE TABLE IF NOT EXISTS`, foreign keys on).

**`invoices`**: one row per uploaded PDF.

| Column | Meaning |
|---|---|
| `id` | Number that counts up |
| `file_name`, `uploaded_at` (UTC), `doc_type`, `flags` (JSON text) | What was uploaded and the flags at upload time |
| `status` | `pending_review` (default), `approved`, `rejected`; the database refuses anything else |
| `reviewed_at`, `review_note` | Filled when a person decides |

**`fields`**: five rows per invoice, primary key `(invoice_id, name)`.

| Column | Meaning |
|---|---|
| `extracted_value`, `extracted_status`, `source_line`, `page` | What the rules (or the checked AI) produced |
| `final_value` | What the person approved; `NULL` until then (and for rejected invoices) |

Keeping both values is what makes `/stats` possible: how often the machine was wrong.

| Function | What it does |
|---|---|
| `save_extraction(conn, result)` | One transaction: insert the invoice and its five fields, or nothing |
| `get_invoice(conn, id)` | The invoice as a dict (section 4.2), or `None`; adds `corrected` per field |
| `save_review(conn, id, decision, final_values, note)` | `UPDATE invoices ... WHERE id = ? AND status = 'pending_review'`, then writes the final values. Returns `False` if no row matched. Because the check and the change are one statement, two reviews arriving together cannot both win |
| `find_duplicates(conn, invoice_no, supplier, exclude_id, statuses)` | Ids of other invoices with the same invoice number and supplier, comparing the reviewed value if there is one, otherwise the extracted value, ignoring capitals and outer spaces. Default statuses: pending and approved, so a rejected copy never blocks the real invoice. No number or no supplier means never a duplicate |
| `list_invoices(conn, status, limit)` | Newest first; one pivot query (`MAX(CASE WHEN ...) ... GROUP BY`) turns the field rows into columns `invoice_no`, `supplier`, `total` |
| `oldest_pending(conn)` | Id of the invoice that has waited longest, or `None` |
| `review_stats(conn)` | Counts by status, and per field: `approved`, `corrected`, `found_but_corrected` (the machine said "found" but a person changed it: the dangerous case), `correction_rate` |

### 5.5 `app/review.py`: rules for a review

`check_review(fields, decision, corrections, note)` returns `(final_values, errors)` and never touches the database, so it is easy to test.

| Rule | Detail |
|---|---|
| Unknown field name in the corrections | Error |
| Reject | Needs a non-blank note ("a reason is required when rejecting"). No values are kept |
| Approve | All five values are required. A blank correction keeps the extracted value; a typed one replaces it |
| Date | Must be a real date (same reader as extraction, so the same formats work), must not be in the future; stored as `YYYY-MM-DD` |
| Total and tax | Cleaned by `clean_amount`: `Rs. 13,971.20`, `15,930/-` and `13971.2` all become two-decimal numbers; anything else is an error |
| Together | Total must be more than 0 and tax must be less than the total |
| If any error | Nothing is returned for saving; the API answers 422 with the whole list |

### 5.6 `app/export.py`: CSV of approved invoices

`approved_rows()` runs one SQL query that pivots the five final values of each approved invoice into one row and lists which fields were corrected (`corrected_fields`, separated by `;`). `to_csv()` writes columns `invoice_id, file, invoice_no, date, total, supplier, tax, reviewed_at, corrected_fields`.

`safe_cell()` protects against CSV injection: supplier names and invoice numbers come from untrusted PDFs, and a value starting with `=`, `+`, `-`, `@`, a tab or a carriage return would run as a formula in Excel. Such values get a leading `'` so Excel shows them as plain text.

### 5.7 `app/api.py`: the web service

FastAPI app "DocFlow AI". Run: `python -m uvicorn app.api:app --host 0.0.0.0 --port 8000`, then open `http://127.0.0.1:8000/docs` for an interactive page that lists and tries every endpoint.

| Method and path | Success | Errors | Notes |
|---|---|---|---|
| `GET /` | redirect to `/docs` | | |
| `GET /health` | `{"status": "ok", "ai_model": ...}` | | `ai_model` is the Ollama model switched on, or `null` for rules only |
| `POST /extract` | 200, the result of 4.1 | 400 empty or not a PDF; 413 over 10 MB; 422 unreadable PDF or missing `file` | Stores nothing. With AI on, also returns the `ai` report |
| `POST /invoices` | 201, the saved invoice of 4.2 | same as `/extract` | Adds `possible_duplicate_of_<id>` flags, then saves as `pending_review` |
| `GET /invoices` | 200, list | 422 for a bad `status` | `?status=pending_review\|approved\|rejected`, `?limit=1..500` (default 100) |
| `GET /invoices/{id}` | 200 | 404 | One invoice with evidence and final values |
| `POST /invoices/{id}/review` | 200, the updated invoice | 404; 409 already reviewed (or reviewed by someone else a moment ago); 422 reasons list | Body: `{"decision": "approve" or "reject", "fields": {"total": "13,971.20"}, "note": "..."}` |
| `GET /queue/next` | 200, the invoice that has waited longest | 404 "No invoices are waiting for review." | |
| `GET /export.csv` | CSV file `docflow_approved.csv` | | UTF-8 with a marker at the start so Excel shows the `₹` sign correctly |
| `GET /stats` | counts by status + per-field correction numbers | | |

How an upload is handled (`_extract_upload`): read the file, refuse if empty, over 10 MB, or not starting with `%PDF` (the real file signature, not just the name); write it to a temporary file (pdfplumber reads from a path; `delete=False` plus a manual delete works on Windows); run `extract`; if `DOCFLOW_AI_MODEL` is set, run `llm.ai_fill`; always delete the temporary file; report the user's file name instead of the temporary path.

The review endpoint checks in this order: invoice exists (404), still `pending_review` (409), `check_review` passes (422), when approving no already-approved invoice has the same supplier and invoice number (422, "reject this one instead"), then the atomic `save_review` (409 if it lost a race).

## 6. Scripts (`scripts/`)

| Script | Run | What it does |
|---|---|---|
| `make_samples.py` | `python scripts/make_samples.py` | Makes `samples/dev` (12) and `samples/test` (8) with a fixed random seed (same files every time). Each set has 4 layouts and 3 edge cases: missing invoice number, two totals, a scanned (image-only) PDF |
| `make_unseen.py` | `python scripts/make_unseen.py` | Six invoices in layouts the rules were not written for (labels above values, `Sold By:`, written dates, IGST, totals on page 2, PO date before invoice date). The rules were later fixed while looking at them, so this set is "used" |
| `make_fresh.py` | `python scripts/make_fresh.py` | Eight new layouts, scored once and then left alone. `labels.csv` has a `pattern` column describing what each invoice tests |
| `evaluate.py` | `python -m scripts.evaluate fresh` | Scores a set against `labels.csv`: **correct**, **flagged** (missing or ambiguous, a person fills it in: safe) and **wrong** (a wrong value marked found: dangerous). Also checks that every `found` value's evidence line exists in the PDF and that scanned PDFs are flagged |
| `ai_experiment.py` | `python -m scripts.ai_experiment` (options `--model`, `--sets`, `--url`) | Scores every set with rules only and with rules + AI, writes `docs/ai_results.md`. Rule: keep the AI only if it adds correct values and no wrong ones. Exit code 2 if Ollama is not running or the model is not installed |
| `clean_n8n_export.py` | `python scripts/clean_n8n_export.py n8n\docflow_workflows.json` | Removes owner and instance data (`shared`, which contains the owner's email, plus timestamps and version counters) from an n8n export before it is committed |

Scores (reproduced while writing this guide): dev 55/55, test 35/35, unseen 30/30 (rules were tuned on these), **fresh 28/40 = 70%** with 10 flagged and 2 wrong. With the AI on `fresh` reaches 37/40 = 92.5% with the same 2 wrong (`docs/ai_results.md`).

## 7. n8n: the three workflows

### 7.1 How n8n fits in

n8n runs in Docker (container `n8n`, port 5678, data in the volume `n8n_data`). It draws the web pages and sends requests; all the thinking happens in the API. From inside a container, the Windows computer is called `host.docker.internal`, so every request goes to `http://host.docker.internal:8000/...`. That is why the API must start with `--host 0.0.0.0` (listen to other addresses, not only `127.0.0.1`).

Node types used, in simple words:

| Node | What it does here |
|---|---|
| Form Trigger | Starts the workflow with a web form (the first page) |
| Form (page) | Shows a form in the middle of a workflow and waits for the person to submit it |
| Form (completion) | The last page: a title and a message |
| HTTP Request | Calls the API |
| Code | A few lines of JavaScript that build the review page |
| IF | Sends the flow one way or the other |

Reading n8n expressions: `={{ ... }}` means "calculate this". `$json` is the data coming from the previous node. `$('Save for review').first().json` is the data of the node with that exact name, so **renaming a node breaks the expressions that mention it**.

Error handling used in every workflow: `On Error: Continue (using error output)` gives an HTTP Request node a second output for failures; it leads to the "API problem" page. `Full response` + `Never error` (on `Send decision` in both review workflows and on `Get invoice` in the queue workflow) makes a 404, 409 or 422 arrive as a normal answer with `statusCode` and `body`, so the page can print the API's reasons. Only a real connection failure (API not running) uses the error output. `Save for review` does not use `Never error`, so a refused upload (400, 413, 422) also ends on "API problem".

The workflow files are saved as inactive: open one in n8n and use **Execute workflow**; the form opens in the browser.

### 7.2 Workflow "DocFlow v0.5 - Review" (`n8n/docflow_v0_5_review.json`)

Upload and review in one flow. Seven nodes:

| # | Node | Type | What it does |
|---|---|---|---|
| 1 | `Upload invoice` | Form Trigger | Form "DocFlow - Review an invoice" with one required file field `invoice` (`.pdf` only) |
| 2 | `Save for review` | HTTP Request | `POST /invoices`, multipart; sends the uploaded file as the part named `file`. Failure output goes to node 7 (this includes a 400, 413 or 422 for a bad file) |
| 3 | `Build review page` | Code | Builds the HTML table: for each of the five fields its extracted value, status and evidence line; the flags; and "waiting for review" (or "already approved/rejected"). Every value is HTML-escaped so text inside a PDF cannot inject HTML into the page. Accepts both the plain API answer and a full-response answer (where the invoice sits in `.body`) |
| 4 | `Review page` | Form (page) | Shows the table, then five text boxes (Invoice number, Date, Total, Supplier, Tax) whose grey hint is the extracted value or "not found - type it here", a required **Decision** dropdown (Approve / Reject) and a **Note** box. Button: "Submit decision". An empty box means "keep the extracted value" |
| 5 | `Send decision` | HTTP Request | `POST /invoices/{id}/review` with a JSON body built from the form: `decision` in lower case, `note` (or null), and the five `fields`. The id comes from `Save for review`. Full response + never error; failure output goes to node 7 |
| 6 | `Result` | Form (completion) | Title "Approved", "Rejected" or "Not saved". Success: "Invoice N (file) is now approved." plus the CSV link for approved ones. Failure: the API's reasons, "Nothing was saved", and a pointer to "DocFlow - Review queue" to try again |
| 7 | `API problem` | Form (completion) | "Could not reach DocFlow": the API is not running or the file is not a readable PDF, with the PowerShell command to start it |

Flow: 1 → 2 → (ok) 3 → 4 → 5 → (ok) 6; the failure outputs of 2 and 5 go to 7.

The body of node 5 reads the form values by their exact labels (`$json['Invoice number']`, `['Date']`, `['Total']`, `['Supplier']`, `['Tax']`, `['Decision']`, `['Note']`). If a label is renamed in node 4, that value silently stops reaching the API. A test (`test_review_pages_send_every_field`) guards this.

### 7.3 Workflow "DocFlow - Review queue" (`n8n/docflow_review_queue.json`)

Review later, or retry a "Not saved" review, without uploading again. Nine nodes:

| # | Node | Type | What it does |
|---|---|---|---|
| 1 | `Open review queue` | Form Trigger | One optional box "Invoice id" ("empty = next waiting invoice") |
| 2 | `Get invoice` | HTTP Request | `GET /invoices/<id>` if an id was typed, otherwise `GET /queue/next`. Full response + never error; failure output goes to node 9 |
| 3 | `Found?` | IF | Is `statusCode` equal to 200? Yes goes to node 4, no to node 8 |
| 4 | `Build review page` | Code | The same code as in 7.2 |
| 5 | `Review page` | Form (page) | The same review form as in 7.2 |
| 6 | `Send decision` | HTTP Request | Same as in 7.2, but the id comes from `Build review page` |
| 7 | `Result` | Form (completion) | Same as in 7.2 |
| 8 | `Nothing to review` | Form (completion) | Shows the API's message ("No invoices are waiting for review.") or "The API answered <code>" |
| 9 | `API problem` | Form (completion) | "The DocFlow API is not running" with the start command |

Typing the id of an invoice that is already approved or rejected shows it as "already approved ... it cannot be reviewed again"; submitting gives the API's 409, shown as "Not saved".

### 7.4 Workflow "Docflow Project" (`n8n/docflow_workflows.json`, v0.1)

The first, extract-only version: `on form submission` (file field `invoice`) → `HTTP Request` (`POST /extract`, nothing stored) → `Form` completion page that prints the file name, the five values with their status, and the flags. It has no error output; it is kept to show where the project started.

### 7.5 Working with the workflow files

```
# Start n8n the first time (afterwards it starts with Docker Desktop)
docker run -d --name n8n -p 5678:5678 -v n8n_data:/home/node/.n8n -e GENERIC_TIMEZONE=Asia/Kolkata -e TZ=Asia/Kolkata --restart unless-stopped docker.n8n.io/n8nio/n8n

# Import (first time, and after a workflow file changes)
foreach ($f in "docflow_v0_5_review.json", "docflow_review_queue.json") {
  docker cp "n8n\$f" "n8n:/home/node/$f"; docker exec n8n n8n import:workflow --input="/home/node/$f" }

# Save changes made in the n8n editor back to the repo, then clean them
docker exec n8n n8n export:workflow --all --pretty --output=/home/node/docflow_workflows.json
docker cp n8n:/home/node/docflow_workflows.json n8n\docflow_workflows.json
python scripts/clean_n8n_export.py n8n\docflow_workflows.json
```

Never commit a raw export: n8n adds the owner's email to it. Before committing, scan the tracked files for secrets. Expected hits: only the test that checks no email is present, and this guide, which quotes the command:

```
git grep -n -i -E "password|apikey|api_key|token|secret|@gmail"
```

## 8. Running it and checking it

PowerShell 5.1, from `D:\docflow`:

```
python -m pytest                                      # all 202 tests
python -m scripts.evaluate fresh                      # score a set: dev, test, unseen or fresh
python -m app.extract samples\dev\dev_01.pdf          # one invoice as JSON

# API, rules only
python -m uvicorn app.api:app --host 0.0.0.0 --port 8000

# API with AI help: set the variable first, in the same window, then start it
$env:DOCFLOW_AI_MODEL = "qwen3.5:4b"
python -m uvicorn app.api:app --host 0.0.0.0 --port 8000

# Which API is answering? Shows "ai_model": the model name, or null when the AI is off
curl.exe -s http://127.0.0.1:8000/health
```

Windows gotcha: a second API can start on a port that another API already uses, **without any error**, and the first one keeps answering. So after a restart, check `/health` (the `ai_model` value tells you which API answers) and see what is listening:

```
Get-NetTCPConnection -LocalPort 8000 -State Listen | Select-Object LocalAddress, OwningProcess
```

Close every API window (Ctrl+C) until nothing listens on 8000, then start one.

What was and was not verified while writing this guide: the Python code and all 202 tests were run (Linux, Python 3.10); the scores in section 6 were reproduced; the AI path through `POST /invoices` was exercised with a stand-in model that answers like a good one (`total_suggested`, `tax_suggested`). The real model, Ollama, Docker and the PowerShell commands run on your laptop.

| What you see | Meaning | What to do |
|---|---|---|
| n8n page "Could not reach DocFlow" | API not running, or the file is not a readable PDF | Start the API; try a real PDF |
| `WinError 10013` or `10048` when starting | Another API window is running | Close it |
| AI switched on but nothing is suggested, no error | The API that answers is not the one with the AI | `curl.exe -s http://127.0.0.1:8000/health`, then the listener check above |
| "Not saved ... a reason is required when rejecting" | The Note box was empty | Click inside the Note box, type the reason, then submit (typing before the Decision list has closed can leave it empty) |
| "Not saved ... already approved as invoice #N (duplicate)" | Same supplier and invoice number is already approved | Correct behaviour: reject this copy |
| Page says "already approved ... cannot be reviewed again" | The invoice was decided before | Correct behaviour: it can be reviewed once |
| A field shows `missing` | The rules did not find it | Type the value in the box |
| `docker` errors | Docker Desktop is not running | Open it and wait for "Engine running" |

## 9. Tests (202, all passing)

Run with `python -m pytest`. No test needs Ollama: the AI tests use stand-in models that answer with fixed text.

| File | Tests | What it protects |
|---|---|---|
| `test_extract.py` | 67 | Date and amount readers; every field of every `dev` invoice against `labels.csv`; two totals picks Grand Total; scanned is flagged, not guessed; missing invoice number; CGST + SGST summed with both lines as evidence; `GSTIN` is not tax |
| `test_unseen.py` | 15 | One test per new layout pattern (written dates, `Sold By:`, signature supplier, IGST, PO date, totals on page 2, ...) |
| `test_pdf_text.py` | 15 | Typed / scanned / mixed detection; page text; missing file |
| `test_review.py` | 23 | Every review rule, blank corrections, amount cleaning, dates with dashes or dots, reject needs a reason, one review per invoice, a database that accepts only one review |
| `test_llm.py` | 22 | AI asks only about gaps; real evidence accepted; invented evidence rejected; the model cannot change `found` fields; broken or missing Ollama keeps the rules' result; scanned documents not sent; API uses the model only when switched on; the experiment script |
| `test_export.py` | 11 | Header-only CSV when empty; approved only; corrected fields listed; formula-like text made safe |
| `test_api.py` | 8 | `/health` (with and without AI), extraction, scanned flag, non-PDF, empty file, damaged PDF, missing file field, redirect from `/` |
| `test_invoices_api.py` | 5 | Upload saves for review, read back, 404, scanned saved with flags, bad upload not saved |
| `test_queue_stats.py` | 6 | List and filter, oldest waiting first, a "Not saved" review can be retried, statistics |
| `test_duplicates.py` | 6 | Repeat upload flagged; cannot approve twice; case and spaces ignored; rejected copy does not block; no number means no duplicate |
| `test_db.py` | 4 | Save and read back, ids count up, unknown id, invalid status refused |
| `test_evaluate.py` | 3 | Tuned sets score perfectly; wrong-but-found counts as wrong; the fresh baseline (28/40) is pinned, so any rule change shows up |
| `test_workflows.py` | 15 | Workflow files exist; connections point to real nodes; every node is reachable; the API addresses they call exist in the API; error outputs are connected; form ids are unique; the review pages send every field |
| `test_clean_n8n_export.py` | 2 | Personal data is removed; committed workflows contain no email address |

## 10. Where to change what

| I want to... | Change |
|---|---|
| Accept a new date format | `DATE_FORMATS` in `extract.py` (pattern + format), then a test |
| Recognise another total label | `STRONG_TOTAL_RE` (final amount) or `WEAK_TOTAL_RE` |
| Recognise another invoice-number label | `INV_NO_RE` |
| Handle another tax wording | `TAX_RE` |
| Improve supplier detection | `find_supplier` (the two known wrong results come from left and right page halves read as one line; word positions, as in `value_below`, are the fix) |
| Make the AI check stricter | `value_from_line` and `MIN_QUOTE` in `llm.py` |
| Add a review rule | `check_review` in `review.py` |
| Add a sixth field | `FIELDS` (`extract.py`) and its finder, `FIELD_HELP` (`llm.py`), `FIELD_NAMES` (`db.py`), the export query and `COLUMNS` (`export.py`), the review form and the `Send decision` body in both n8n workflows, `labels.csv` and the tests |
| Change what the reviewer sees | The `Build review page` Code node and the `Review page` form (in both workflows) |

## 11. Limits (also in the README)

- All invoices are synthetic, and the same author wrote the fresh layouts. Real invoices from other companies are the next honest test.
- Two-column layouts can merge left and right text into one line (both wrong results on the fresh set).
- A value split across two lines (CGST on one, SGST on the next) cannot be quoted from one line, so the AI check rejects it; the reviewer types it.
- No OCR: scanned PDFs are flagged, not read.
- Single user: SQLite, no login for reviewers. A multi-user version needs authentication and a server database such as PostgreSQL.

## 12. Glossary

| Word | Meaning |
|---|---|
| API / endpoint | A program other programs talk to over HTTP. An endpoint is one address of it, such as `/invoices` |
| JSON | Text format for data: `{"name": "value"}` |
| Regex | A pattern that finds text, for example "the word Invoice, then No, then an ID" |
| FastAPI / uvicorn | The Python library that defines the endpoints / the server that runs them |
| SQLite | A database stored in a single file |
| Transaction | A group of database changes that all happen or none do |
| Atomic | Done as one indivisible step, so two requests cannot interfere halfway |
| Docker container | A small isolated computer that runs one program (here n8n) |
| `host.docker.internal` | How a container refers to the Windows computer it runs on |
| Ollama | A program that runs AI models on your own computer |
| LLM | Large language model, the kind of AI that reads and writes text |
| JSON schema | A description of the exact shape an answer must have; Ollama forces the model to follow it |
| Status code | The number an API answers with: 200 ok, 201 created, 400 bad request, 404 not found, 409 conflict, 413 too large, 422 values refused |
| CSV injection | Text starting with `=` that a spreadsheet would run as a formula |
