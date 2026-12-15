# DocFlow AI: interview guide

Everything here matches the code and the measured results in this repository. Practise saying the pitches out loud.

## One line

"DocFlow reads invoice PDFs with rules, shows a person every value with the exact line it came from, and only exports what that person approved."

## 30-second pitch

"DocFlow AI is a local invoice-processing pipeline. A rule engine in Python extracts the invoice number, date, total, supplier and tax from a PDF, and every value comes with the exact line of the PDF it came from. An n8n form shows a reviewer those values with their evidence; the reviewer corrects anything wrong and approves or rejects. A FastAPI service validates every decision, blocks duplicates and saves both the original and the corrected values in SQLite, and approved invoices export to CSV. On new layouts it was never tuned on, the rules get 70% of fields right and send the rest to the reviewer instead of guessing; adding a small local model only for those gaps raised it to 92.5% without adding a single wrong value."

## 2-minute walkthrough

1. **Problem.** Accounts teams type invoice details by hand. Fully automatic extraction is risky: one wrong total gets paid.
2. **Design idea.** Automate what is certain, show the evidence, and let a person decide. Every field has a status (`found`, `ambiguous`, `missing`, or `suggested` from AI), and nothing reaches the CSV without approval.
3. **Extraction.** pdfplumber reads the text and word positions. Rules handle label variations ("Invoice No", "Inv #", "Bill No."), date formats, Indian number grouping, split CGST + SGST, and values printed under a header row. Scanned PDFs are detected and flagged rather than guessed.
4. **Review.** n8n runs in Docker and calls the FastAPI service. The review page shows an evidence table; blank boxes keep the extracted value. The API rejects bad input (impossible dates, tax bigger than the total, rejections without a reason) and allows only one review per invoice.
5. **Data.** SQLite with two tables: one row per invoice, five rows per invoice for fields, keeping the extracted and the final value. That gives an audit trail and a `/stats` page showing how often reviewers corrected each field.
6. **Measurement.** 201 automated tests. 100% on the sets the rules were developed on, but I also built sets of new layouts. The first one exposed gaps (73%), which I fixed; the latest one I scored once and left alone: 70%, with 10 fields safely flagged and 2 confidently wrong.
7. **AI.** An optional local model (Ollama, qwen3.5:4b on my laptop) is asked only about fields the rules missed, must quote the PDF line it used, and the code checks the quote is real and contains the value before accepting anything. Accepted values are only "suggested", so a person still checks them. Result on the fresh set: 70% → 92.5%, no new wrong values, about 7.6 seconds per invoice that needed it.

## Design decisions and why

| Decision | Why | Trade-off |
|---|---|---|
| Rules first, AI only for gaps | Rules are fast, free, explainable and testable; AI is used only where rules fail | Rules need work for each new layout family |
| Evidence line for every value | A reviewer checks a value in seconds; nothing is invented | Slightly more data per field |
| Statuses instead of "best guess" | "Missing" sends work to a person; a wrong "found" is the dangerous case, measured separately | Lower automation rate, higher safety |
| Human review before export | Money decisions need accountability | Someone has to review |
| FastAPI service + n8n for the forms | Logic stays in tested Python; n8n handles the UI and orchestration without custom frontend code | Two moving parts to run |
| SQLite, two tables | One file, no server, enough for one user; extracted and final values kept for audit | Not for many concurrent users (would move to PostgreSQL) |
| One-step SQL status check (`UPDATE ... WHERE status = 'pending_review'`) | Two reviewers can't both approve the same invoice | — |
| Local-first, local AI | Invoices contain business data; nothing leaves the laptop | Smaller models than cloud APIs |
| Honest evaluation sets | A score on data you tuned on proves little | Reported numbers are lower, but believable |

## Numbers to remember

- **202** automated tests.
- dev / test: **100%** of fields; scanned invoices **100%** flagged; **every** "found" value has a real evidence line.
- First new-layout set: **73% → 100%** after fixing the root causes (then it no longer counts as unseen).
- Fresh new-layout set, scored once: **70%** correct, **10** flagged for a person, **2** wrong but marked found.
- Rules + local AI on the fresh set: **92.5%** (37/40), **9 of 10** gaps filled with verified suggestions, **0** new wrong values, **1** suggestion rejected by the evidence check, about **7.6 s** per invoice that needed the model.

## Problems I hit and how I fixed them (STAR stories)

1. **Overfitting risk.** The rules scored 100% on test invoices from the same generator. I built 6 invoices in new layouts: 73%. I grouped the failures by cause (values printed under header labels, written dates, "PO Date" picked instead of "Invoice Date", "Net Amount ... /-") and fixed each with a regression test. Then I made a fresh set and scored it once, so the reported number stays honest.
2. **Bug found by a manual test.** Testing the review form, I typed a date with dashes (`31-02-2016`). It was rightly refused, but it showed that even a valid `15-02-2026` would have been refused, a very common Indian format. I added dd-mm-yyyy and dd.mm.yyyy to the shared date reader, so extraction and review both got the fix, and re-ran all scores to make sure nothing else changed.
3. **Personal data in a commit.** The exported n8n workflow contained my account name and email. I removed it, added a script that cleans every export, and a test that fails if an email appears in a workflow file.
4. **Docker networking.** n8n in Docker couldn't reach the API: inside a container, `localhost` is the container itself. I used `host.docker.internal`, bound the API to `0.0.0.0`, and allowed it only on private networks in the firewall.
5. **Duplicate payments.** Added a duplicate check that ignores case and spaces, flags repeat uploads, and blocks approving the same supplier + invoice number twice, while a rejected copy never blocks the real one.

## Likely questions, short answers

1. **Why not just use an LLM for everything?** Cost, speed, privacy, and above all checkability. Rules give exact evidence and are tested; the model only fills gaps, and its answers are verified against the PDF text.
2. **How do you stop the AI from hallucinating?** It must quote the line it used; the code accepts the value only if that line exists in the PDF and the value can be read from it. Even then it's only "suggested" and a person approves it.
3. **What can still go wrong with that check?** The line can be real but the wrong field, for example a PO number offered as the invoice number. That's why review stays mandatory, and the experiment counts any new wrong values against the AI.
4. **How do you measure accuracy?** Labelled sample sets; per field I count correct, flagged (safe) and wrong-but-found (dangerous). In use, `/stats` shows how often reviewers corrected each field.
5. **Why is "wrong but found" worse than "missing"?** A missing value is visible work for the reviewer; a confident wrong value can slip through.
6. **What happens with scanned invoices?** They're detected (no text layer) and flagged; no values are guessed. OCR is the next step.
7. **How do you prevent two people approving the same invoice?** The status check and update are a single SQL statement; the second request gets 409.
8. **How do you detect duplicates?** Same supplier + invoice number, comparing the reviewed value if there is one, ignoring case and spaces. Uploads are flagged; a second approval is refused.
9. **Why SQLite and not PostgreSQL?** One local user, one file, nothing to run. For several reviewers I'd switch to PostgreSQL and add login.
10. **Why n8n?** It gives forms and workflow orchestration with no frontend code, while the business logic stays in tested Python behind an API.
11. **What's a 422 vs a 409 here?** 422: the request is understood but the values are invalid (bad date, tax over total). 409: it conflicts with the current state (already reviewed).
12. **How do you test it?** pytest: unit tests for rules and checks, API tests with a temporary database, tests with fake AI models, scoring tests that pin the honest baseline, and tests that validate the n8n workflow files.
13. **What is CSV injection and why handle it?** Excel can run a cell starting with `=` as a formula. Supplier names come from untrusted PDFs, so those cells get a leading apostrophe.
14. **What would you do next?** Column-aware reading to remove the two dangerous supplier errors, OCR for scans, and a test on real invoices.
15. **Biggest lesson?** Measure on data you didn't tune on, and treat "confidently wrong" separately from "don't know".
16. **Did the AI actually help?** Yes, measured: on the fresh layouts it filled 9 of the 10 gaps (70% → 92.5%) and added no wrong values. Where a field truly doesn't exist, it returned nothing. It can't fix the two wrong supplier names, because the rules mark those "found" and only gaps are sent to the model.
17. **Why was one AI answer rejected?** The tax on that invoice is CGST and SGST on two lines, so the total tax isn't written on any single line, and the check requires the value to appear in the quoted line. Rejecting it is the safe choice; the reviewer types it.

## How it was built (say this honestly if asked)

I used an AI coding assistant (Claude) to write much of the code and tests; commits it wrote are marked "Co-Authored-By: Claude". I set the goals and the order of work, set up Docker and n8n myself, ran everything on my own laptop, tested the forms by hand, found a bug through that manual testing (the dd-mm-yyyy date gap), ran the AI experiment, and pushed every commit. Be ready to explain any file line by line; the commit history shows how it was built step by step.
