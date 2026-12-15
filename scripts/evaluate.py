"""Score the extraction rules against labels.csv.

Usage (from the project root):
    python -m scripts.evaluate dev

Every field of a typed invoice ends up in one of three groups:
    correct   the right value put forward (or a field that truly isn't there, marked missing)
    flagged   marked missing or ambiguous: a person fills it in during review (safe)
    wrong     a wrong value put forward as found: the dangerous case a reviewer could miss

Only run on "test" or "fresh" when scoring a finished version, never while writing rules.
"""
import csv
import sys
from pathlib import Path

from app.extract import FIELDS, extract
from app.pdf_text import read_pages

ROOT = Path(__file__).resolve().parent.parent
PUT_FORWARD = ("found", "suggested")      # statuses that offer a value ("suggested" = verified AI help)


def load_labels(set_name):
    with open(ROOT / "samples" / set_name / "labels.csv", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def score(set_name, extract_fn=extract):
    """Score one sample set. extract_fn(path) -> result dict (rules only by default)."""
    folder = ROOT / "samples" / set_name
    rows = load_labels(set_name)
    s = {"set": set_name, "invoices": len(rows), "fields": 0, "correct": 0, "flagged": 0, "wrong": 0,
         "evidence_ok": 0, "evidence_total": 0, "scanned": 0, "scanned_flagged": 0, "problems": []}
    for row in rows:
        path = folder / row["file"]
        result = extract_fn(path)
        if row["kind"] == "scanned":
            s["scanned"] += 1
            s["scanned_flagged"] += "scanned" in result["flags"]
            continue
        pdf_lines = {ln for p in read_pages(path) for ln in p.lines}
        for name in FIELDS:
            got = result["fields"][name]
            expected = row[name] or None          # empty label = field truly absent
            put_forward = got["status"] in PUT_FORWARD
            if put_forward:
                s["evidence_total"] += 1
                s["evidence_ok"] += all(part in pdf_lines for part in (got["source_line"] or "").split(" | "))
            if expected is None:
                outcome = "correct" if got["status"] == "missing" else ("wrong" if put_forward else "flagged")
            elif put_forward:
                outcome = "correct" if got["value"] == expected else "wrong"
            else:
                outcome = "flagged"
            s["fields"] += 1
            s[outcome] += 1
            if outcome != "correct":
                s["problems"].append(f"  {row['file']:14} {name:10} expected={expected!r:24} "
                                     f"got={got['value']!r} ({got['status']}) [{outcome}]")
    return s


def report(s):
    pct = s["correct"] / s["fields"] if s["fields"] else 0
    lines = [
        f"Set: {s['set']}  ({s['invoices']} invoices)",
        f"Fields correct (typed):        {s['correct']}/{s['fields']} = {pct:.0%}   target >= 90%",
        f"Flagged for a person:          {s['flagged']}   (missing/ambiguous: a reviewer fills these in)",
        f"Wrong but marked found:        {s['wrong']}   (dangerous: target 0)",
        f"'found' values with evidence:  {s['evidence_ok']}/{s['evidence_total']}   target 100%",
        f"Scanned invoices flagged:      {s['scanned_flagged']}/{s['scanned']}   target 100%",
        "Problems:" if s["problems"] else "Problems: none",
    ]
    return "\n".join(lines + s["problems"])


if __name__ == "__main__":
    print(report(score(sys.argv[1] if len(sys.argv) > 1 else "dev")))
