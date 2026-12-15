# DocFlow demo script (about 4 minutes)

## Before the demo (5 minutes earlier)

1. Open **Docker Desktop** and wait for "Engine running" (n8n starts by itself).
2. Optional, for a clean demo: stop the API if it runs, then delete the demo database:
   `Remove-Item D:\docflow\data\docflow.db` (it is recreated empty on the next start).
3. Start the API in PowerShell and leave the window open:
   ```
   cd D:\docflow; .\.venv\Scripts\python.exe -m uvicorn app.api:app --host 0.0.0.0 --port 8000
   ```
4. Open three browser tabs: `http://localhost:5678` (n8n), `http://localhost:8000/docs` (API),
   and the GitHub README (results table).

## The demo

| # | Do | Say |
|---|---|---|
| 1 | Show the README results table | "Rules were built on dev; the fresh set was scored once: 70%, with 10 fields sent to a person and 2 confidently wrong. I report both kinds separately." |
| 2 | n8n → **DocFlow v0.5 - Review** → Execute workflow → upload `samples\dev\dev_01.pdf` | "The rules run and the invoice is saved as waiting for review." |
| 3 | On the review page, point at the evidence table | "Every value shows the exact line of the PDF it came from. Empty box = keep the value." |
| 4 | Approve → result page | "The API validated it and saved both the extracted and final values." |
| 5 | Execute again → upload `dev_01.pdf` again → see `possible_duplicate_of_1` → Approve | "Same supplier and invoice number: flagged on upload, and the approval is refused, so it can't be paid twice." Then show the "Not saved" reason. |
| 6 | Execute again → upload `samples\fresh\fresh_02.pdf` → Total is `missing` → type `49,560.00` → Approve | "On a new layout the rules didn't find the total, so they said missing instead of guessing; the reviewer types it." |
| 7 | n8n → **DocFlow - Review queue** → Execute workflow → leave the box empty | "A manager can review later; this opens the oldest waiting invoice: the duplicate from step 5." Reject it with the note "Duplicate of #1". |
| 8 | Open `http://localhost:8000/export.csv` | "Only approved invoices, with the corrected total and which fields were corrected." |
| 9 | Open `http://localhost:8000/stats` | "Total was corrected once: that's how I'd measure the rules on real invoices." |
| 10 | Optional: stop the API (Ctrl+C), run the queue workflow again | "If the service is down, the form says so and how to start it." |

## If something goes wrong

- **n8n page says "Could not reach DocFlow"**: the API window isn't running; start it (step 3 above).
- **`docker` errors**: Docker Desktop isn't running yet; open it and wait.
- **Port error (WinError 10013 / 10048)**: another API window is still running; close it first.
- **No error, but the API behaves like the old one** (for example the AI help does nothing): on Windows a second API can
  start on the same port without any error while the first one keeps answering. See what is listening:
  `Get-NetTCPConnection -LocalPort 8000 -State Listen | Select-Object LocalAddress, OwningProcess`.
  Close every API window (Ctrl+C), check that nothing listens on port 8000 any more, then start one API.

## Optional: AI help

Stop the API, then start it with a local model (Ollama app running):
```
$env:DOCFLOW_AI_MODEL = "qwen3.5:4b"
cd D:\docflow; .\.venv\Scripts\python.exe -m uvicorn app.api:app --host 0.0.0.0 --port 8000
```
Check that it is on before you upload: `curl.exe -s http://127.0.0.1:8000/health` must show `"ai_model":"qwen3.5:4b"`
(`null` means the API is running without the AI).

Upload `samples\fresh\fresh_02.pdf` (or `fresh_06.pdf` if `fresh_02` is already approved): if the model finds the total and quotes a real line, the review page shows it with status `suggested`. Results of the full comparison: `docs/ai_results.md`.
