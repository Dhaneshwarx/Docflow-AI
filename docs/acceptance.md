# DocFlow acceptance criteria (v0.1)

Measured on `samples/test` only. Do not open those files while writing rules.

## Sample sets
- `samples/dev`: 12 invoices (9 normal + 3 edge cases). Use these to build and debug.
- `samples/test`: 8 invoices (5 normal + 3 edge cases). Use these for scoring only.
- Edge cases in each set: missing invoice number, two totals ("Total" before tax plus "Grand Total"), scanned (image only).
- True values live in each folder's `labels.csv`. Regenerate the sets with `python scripts/make_samples.py`.

## Fields
invoice number, date, total, supplier, tax.
For each field, return: value, page, source line, status (`found` / `ambiguous` / `missing`).

## Pass rules
- A value is correct if it matches the label after cleanup (date as YYYY-MM-DD, amounts to 2 decimals).
- At least 90% of fields on typed invoices are correct.
- 100% of `found` values have a source line that actually exists in the PDF text.
- 100% of scanned invoices are flagged, never guessed.
