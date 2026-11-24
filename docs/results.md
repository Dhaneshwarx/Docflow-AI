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
