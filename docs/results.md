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
