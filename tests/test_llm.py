"""AI help, tested with fake models that give known answers (no Ollama needed)."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.llm as llm
from app.api import app
from app.extract import extract
from app.pdf_text import PageText, read_pages
from scripts import ai_experiment

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
FRESH_02 = SAMPLES / "fresh" / "fresh_02.pdf"      # rules miss the total ("Amount Due: INR 49,560.00")


def model_says(answer):
    """A fake model that always gives this answer (a dict) and records what it was asked."""
    calls = []

    def ask(prompt, model, schema, url):
        calls.append({"prompt": prompt, "schema": schema})
        return json.dumps(answer)
    ask.calls = calls
    return ask


def run(path, ask):
    return llm.ai_fill(extract(path), read_pages(path), "fake-model", ask=ask)


def test_only_the_missing_field_is_asked_about():
    ask = model_says({"total": {"value": "", "line": ""}})
    result = run(FRESH_02, ask)
    assert result["ai"]["asked"] == ["total"]
    assert list(ask.calls[0]["schema"]["properties"]) == ["total"]
    assert "Amount Due: INR 49,560.00" in ask.calls[0]["prompt"]      # the model sees the PDF text


def test_suggestion_backed_by_a_real_line_is_accepted_as_suggested():
    result = run(FRESH_02, model_says({"total": {"value": "INR 49,560.00", "line": "Amount Due: INR 49,560.00"}}))
    total = result["fields"]["total"]
    assert total == {"value": "49560.00", "page": 1, "source_line": "Amount Due: INR 49,560.00", "status": "suggested"}
    assert "total_suggested" in result["flags"] and "total_missing" not in result["flags"]
    assert result["ai"]["accepted"] == ["total"]


def test_invented_evidence_is_rejected():
    result = run(FRESH_02, model_says({"total": {"value": "49,560.00", "line": "Grand Total Rs. 49,560.00"}}))
    assert result["fields"]["total"]["status"] == "missing"
    assert result["ai"]["rejected"] == ["total"]


def test_value_that_is_not_in_the_quoted_line_is_rejected():
    result = run(FRESH_02, model_says({"total": {"value": "50,000.00", "line": "Amount Due: INR 49,560.00"}}))
    assert result["fields"]["total"]["status"] == "missing"


def test_found_fields_are_never_changed_by_the_model():
    before = extract(FRESH_02)["fields"]["supplier"]
    result = run(FRESH_02, model_says({"total": {"value": "", "line": ""},
                                       "supplier": {"value": "Someone Else", "line": "Bill To: DocFlow Demo"}}))
    assert result["fields"]["supplier"] == before


def test_broken_answer_keeps_the_rules_result():
    def ask(*args):
        return "this is not json"
    result = run(FRESH_02, ask)
    assert result["fields"]["total"]["status"] == "missing"
    assert "ai_error" in result["flags"] and result["ai"]["error"]


def test_model_not_running_keeps_the_rules_result():
    def ask(*args):
        raise ConnectionRefusedError("Ollama is not running")
    result = run(FRESH_02, ask)
    assert "ai_error" in result["flags"]
    assert "ConnectionRefusedError" in result["ai"]["error"]


def test_scanned_invoices_are_not_sent_to_the_model():
    def ask(*args):
        raise AssertionError("must not be called")
    result = run(SAMPLES / "dev" / "dev_12.pdf", ask)
    assert result["ai"]["asked"] == [] and result["ai"]["skipped"] == "scanned"
    assert all(f["status"] == "missing" for f in result["fields"].values())


def test_nothing_is_asked_when_the_rules_found_everything():
    def ask(*args):
        raise AssertionError("must not be called")
    assert run(SAMPLES / "dev" / "dev_01.pdf", ask)["ai"]["asked"] == []


@pytest.mark.parametrize("name,value,line,expected", [
    ("date", "01/11/2026", "Bill Date 02/10/2026 Due Date 01/11/2026", "2026-11-01"),   # any date in the line
    ("date", "05/11/2026", "Bill Date 02/10/2026 Due Date 01/11/2026", None),           # not in the line
    ("tax", "1,500", "CGST @ 2.5% 750.00 SGST total 1,500.00", "1500.00"),
    ("invoice_no", "KT-2207", "Ref No.: KT-2207", "KT-2207"),
    ("invoice_no", "Kanchi", "Kanchi Textiles", None),                                 # an invoice number needs a digit
    ("supplier", "Kanchi Textiles", "Kanchi Textiles", "Kanchi Textiles"),
    ("supplier", "", "Kanchi Textiles", None),
])
def test_value_from_line(name, value, line, expected):
    assert llm.value_from_line(name, value, line) == expected


def test_quotes_must_be_long_enough_and_real():
    pages = [PageText(1, "x", ["Ref No.: KT-2207", "Grand Total 31,500.00"])]
    assert llm.find_line("Ref No.: KT-2207", pages) == (1, "Ref No.: KT-2207")
    assert llm.find_line("ref   no.: kt-2207", pages) == (1, "Ref No.: KT-2207")    # spacing/case ignored
    assert llm.find_line("Tot", pages) is None                                        # too short to prove anything
    assert llm.find_line("Invoice No: KT-2207", pages) is None


def test_api_uses_the_model_only_when_switched_on(tmp_path, monkeypatch):
    monkeypatch.setenv("DOCFLOW_DB", str(tmp_path / "t.db"))
    fake = model_says({"total": {"value": "49,560.00", "line": "Amount Due: INR 49,560.00"}})
    monkeypatch.setattr(llm, "ollama_chat", fake)
    client = TestClient(app)

    def upload():
        with open(FRESH_02, "rb") as f:
            return client.post("/invoices", files={"file": ("fresh_02.pdf", f, "application/pdf")}).json()

    assert upload()["fields"]["total"]["extracted_status"] == "missing" and fake.calls == []   # off by default
    monkeypatch.setenv("DOCFLOW_AI_MODEL", "fake-model")
    total = upload()["fields"]["total"]
    assert (total["extracted_value"], total["extracted_status"]) == ("49560.00", "suggested")


def test_experiment_compares_rules_with_rules_plus_ai(tmp_path):
    oracle = model_says({"total": {"value": "49,560.00", "line": "Amount Due: INR 49,560.00"}})
    rows = ai_experiment.run("fake-model", ["fresh"], ask=oracle)
    rules, with_ai = rows[0]["rules"], rows[0]["ai"]
    assert rules["correct"] == 28
    assert with_ai["correct"] == 29                    # fresh_02's total, now a verified suggestion
    assert with_ai["wrong"] == rules["wrong"]          # and nothing new went wrong
    text = ai_experiment.write_results("fake-model", rows, path=tmp_path / "ai.md")
    assert "Keep (as reviewed suggestions): +1 correct" in text


def test_experiment_rejects_a_model_that_adds_wrong_values(tmp_path):
    liar = model_says({"invoice_no": {"value": "4500012345", "line": "PO No: 4500012345"}})   # the PO, not an invoice no
    rows = ai_experiment.run("fake-model", ["fresh"], ask=liar)
    assert rows[0]["ai"]["wrong"] == rows[0]["rules"]["wrong"] + 1
    assert "Do not use" in ai_experiment.decision(rows)


def test_experiment_explains_when_ollama_is_not_running(capsys):
    assert ai_experiment.main(["--url", "http://127.0.0.1:9"]) == 2
    assert "Ollama is not reachable" in capsys.readouterr().out


def test_experiment_reports_scanned_invoices_as_skipped():
    def ask(*args):
        return json.dumps({})
    rows = ai_experiment.run("fake-model", ["dev"], ask=ask)
    log = rows[0]["log"]
    assert log["asked"] == 1                          # only dev_10's missing invoice number was sent
    assert any("dev_12.pdf: scanned document, not sent" in d for d in log["details"])
