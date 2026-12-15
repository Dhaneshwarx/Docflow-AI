# AI experiment: rules only vs rules + local model

Run on 15 Dec 2026 22:58 with Ollama model `qwen3.5:4b`.
Only fields the rules marked missing/ambiguous were sent to the model. A suggestion was kept only if
its quoted line exists in the PDF and the value can be read from that line (status "suggested").

| Set | Correct: rules | Correct: rules + AI | Wrong: rules | Wrong: rules + AI | Asked | Accepted | Rejected | Avg seconds per call |
|---|---|---|---|---|---|---|---|---|
| fresh | 28/40 | 37/40 | 2 | 2 | 11 | 9 | 1 | 7.6 |
| test | 35/35 | 35/35 | 0 | 0 | 1 | 0 | 0 | 3.6 |
| unseen | 30/30 | 30/30 | 0 | 0 | 0 | 0 | 0 | 0.0 |
| dev | 55/55 | 55/55 | 0 | 0 | 1 | 0 | 0 | 3.6 |

Correction after the run: the first version of the script also counted the 5 fields of each scanned invoice
(test_08, dev_12) as "asked", although scanned pages are never sent to the model. The test and dev rows above
are corrected from the run's own details (1 real call each, about 3.6 s); the script is fixed.

What the details show:
- 9 of the 10 gaps on the fresh layouts were filled, each backed by a real line of the PDF.
- Where an invoice truly has no invoice number (fresh_07 has only a PO number, and test_06 / dev_10), the model gave
  none: nothing was invented.
- The one rejection (fresh_01 tax) is the check working: CGST and SGST are on two lines, so the total tax is not
  written on any single line.
- The 2 wrong supplier names stay wrong: the rules marked them "found", so the model is never asked about them.

**Decision:** Keep (as reviewed suggestions): +9 correct values and no new wrong ones.

## Details

**fresh**
- fresh_01.pdf: asked total, tax; accepted total; rejected tax
- fresh_02.pdf: asked total; accepted total; rejected -
- fresh_04.pdf: asked invoice_no, total, supplier, tax; accepted invoice_no, total, supplier, tax; rejected -
- fresh_06.pdf: asked total, tax; accepted total, tax; rejected -
- fresh_07.pdf: asked invoice_no; accepted -; rejected -
- fresh_08.pdf: asked invoice_no; accepted invoice_no; rejected -
- still not correct with AI: fresh_01.pdf   supplier   expected='SRI BALAJI AGENCIES'    got='Invoice No. : SBA/245/26-27' (found) [wrong]; fresh_01.pdf   tax        expected='9000.00'                got=None (missing) [flagged]; fresh_07.pdf   supplier   expected='Nilgiri Tea Traders'    got='Nilgiri Tea Traders TAX INVOICE' (found) [wrong]

**test**
- test_06.pdf: asked invoice_no; accepted -; rejected -
- test_08.pdf: scanned document, not sent to the model

**unseen**
- nothing needed the AI

**dev**
- dev_10.pdf: asked invoice_no; accepted -; rejected -
- dev_12.pdf: scanned document, not sent to the model
