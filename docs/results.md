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
