from scripts.evaluate import report, score


def fake_extract(values):
    """An extract function that returns the same field results for every invoice."""
    def run(path):
        return {"doc_type": "typed", "flags": [], "fields": values}
    return run


def test_tuned_sets_score_perfectly_with_the_rules():
    for name, fields in (("dev", 55), ("test", 35), ("unseen", 30)):
        s = score(name)
        assert (s["correct"], s["fields"], s["wrong"], s["flagged"]) == (fields, fields, 0, 0)


def test_missing_counts_as_flagged_and_a_wrong_found_value_as_wrong():
    blank = {"value": None, "page": None, "source_line": None, "status": "missing"}
    wrong = {"value": "WRONG", "page": 1, "source_line": "made up", "status": "found"}
    fields = {"invoice_no": wrong, "date": blank, "total": blank, "supplier": blank, "tax": blank}
    s = score("fresh", fake_extract(fields))
    # fresh_07 has no invoice number at all, so "WRONG" is wrong there as well
    assert s["wrong"] == 8                       # invoice_no on all 8 invoices
    assert s["flagged"] == 8 * 4                 # the other four fields, all marked missing
    assert s["evidence_ok"] == 0 and s["evidence_total"] == 8
    assert "Wrong but marked found:        8" in report(s)


def test_fresh_set_baseline_is_recorded_honestly():
    # The first and only rules-only score on the fresh layouts (15 Dec 2026). If the rules change,
    # this test fails on purpose: then the fresh set has been "used" and a new one is needed.
    s = score("fresh")
    assert (s["correct"], s["flagged"], s["wrong"], s["fields"]) == (28, 10, 2, 40)
