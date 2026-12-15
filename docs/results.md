# DocFlow evaluation results

## v0.1 rules — commit a1e7fbf (25 Nov 2026)
Fields: invoice_no, date, total, supplier, tax.

| Set | Fields correct (typed) | "found" values with evidence | Scanned flagged |
|---|---|---|---|
| dev (12) | 55/55 (100%) | 54/54 | 1/1 |
| test (8), first run | 35/35 (100%) | 34/34 | 1/1 |

Caveat: the test invoices come from the same generator and the same 4 layouts as dev,
so this shows the rules work, not that they generalise. Next: add invoices with layouts
the rules have never seen before trusting the score.

## Unseen layouts — baseline before fixes (28 Nov 2026)
6 invoices in new layouts (`samples/unseen`, made by `scripts/make_unseen.py`), rules from a1e7fbf unchanged.
Fields correct: 22/30 (73%). Evidence for "found" values: 24/24. Main gaps: labels above values,
"Invoice #", written dates, "Net Amount ... /-", "Sold By:", signature-only supplier, PO date chosen over invoice date.

## Unseen layouts — after fixes (28 Nov 2026)
| Set | Fields correct | Evidence | Scanned flagged |
|---|---|---|---|
| dev | 55/55 | 54/54 | 1/1 |
| test | 35/35 | 34/34 | 1/1 |
| unseen | 30/30 | 30/30 | – |

Fixes: column reading for labels-above-values tables; "Invoice #"; written dates
("25th November 2026", "Nov 2, 2026"); PO/Due dates skipped; amounts without paise and "/-";
"Net Amount"/"Invoice Total" as strong totals, "Balance Due" excluded; "Sold By:" and
"For <name> / Authorised Signatory" supplier rules; IGST. 93 tests.
Caveat: the rules were fixed while looking at `unseen`, so it is no longer an unseen set.
A fresh set of new layouts is needed for the next honest score.

## Fresh layouts: honest score, rules only (15 Dec 2026)
8 invoices in new layouts (`samples/fresh`, made by `scripts/make_fresh.py`), scored **once**, rules unchanged
afterwards. A test (`tests/test_evaluate.py`) pins this baseline, so any later rule change shows up.

| Set | Fields correct | Flagged for a person (safe) | Wrong but marked found (dangerous) | Evidence for "found" values |
|---|---|---|---|---|
| fresh (8) | 28/40 (70%) | 10 | 2 | 29/29 |

What the rules miss (flagged, a reviewer fills these in):
- totals labelled "Total Invoice Value", "Amount Due:", "Total due:" and uppercase "TOTAL" (4)
- tax written without "@" ("CGST 9%", "GST 18%") or as VAT (3)
- invoice numbers labelled "No." or "Ref No." (2)
- a shop name with no GSTIN line below it (found, but only "ambiguous") (1)

The two dangerous errors are both the supplier, caused by text from the left and right halves of the page being
read as one line: `fresh_01` gave "Invoice No. : SBA/245/26-27", `fresh_07` gave "Nilgiri Tea Traders TAX INVOICE".
In review the evidence line makes both obvious, but the fix belongs in the rules: use word positions to keep page
columns apart (as `value_below()` already does for table headers).

Caveat: the same author wrote these layouts knowing how the rules work. Real invoices from other companies would be
a fairer test.

## Fresh layouts: rules + local AI (15 Dec 2026)
Same 8 invoices, rules unchanged, with the optional AI step (`app/llm.py`) using Ollama `qwen3.5:4b` on the
laptop (16 GB RAM, RTX 2050 with 4 GB). Only fields the rules marked missing/ambiguous were sent; a suggestion was kept only if
it quoted a real PDF line containing the value. Full details: [ai_results.md](ai_results.md).

| Set | Fields correct | Flagged for a person | Wrong but marked found |
|---|---|---|---|
| fresh, rules only | 28/40 (70%) | 10 | 2 |
| fresh, rules + AI | 37/40 (92.5%) | 1 | 2 |

The AI added 9 correct values and no wrong ones (about 7.6 s per invoice that needed it). On test and dev it was
asked only for invoice numbers that truly don't exist, and correctly gave none.

