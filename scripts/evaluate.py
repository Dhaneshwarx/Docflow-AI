"""Score the extraction rules against labels.csv.

Usage (from the project root):
    python -m scripts.evaluate dev

Only run on "test" when scoring a finished version, never while writing rules.
"""
import csv
import sys
from pathlib import Path

from app.extract import FIELDS, extract
from app.pdf_text import read_pages

ROOT = Path(__file__).resolve().parent.parent


def main(set_name):
    folder = ROOT / "samples" / set_name
    with open(folder / "labels.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    correct = total = 0
    evidence_ok = evidence_total = 0
    scanned_flagged = scanned_total = 0
    problems = []

    for row in rows:
        result = extract(folder / row["file"])
        if row["kind"] == "scanned":
            scanned_total += 1
            scanned_flagged += "scanned" in result["flags"]
            continue
        pdf_lines = {ln for p in read_pages(folder / row["file"]) for ln in p.lines}
        for name in FIELDS:
            got = result["fields"][name]
            expected = row[name] or None   # empty label = field truly absent
            ok = (got["value"] == expected) if expected else (got["status"] == "missing")
            ok = ok and (got["status"] == "found" or expected is None)
            total += 1
            correct += ok
            if got["status"] == "found":
                evidence_total += 1
                evidence_ok += all(part in pdf_lines for part in got["source_line"].split(" | "))
            if not ok:
                problems.append(f"  {row['file']:12} {name:10} expected={expected!r:16} got={got['value']!r} ({got['status']})")

    print(f"Set: {set_name}  ({len(rows)} invoices)")
    print(f"Fields correct (typed):        {correct}/{total} = {correct / total:.0%}   target >= 90%")
    print(f"'found' values with evidence:  {evidence_ok}/{evidence_total}   target 100%")
    print(f"Scanned invoices flagged:      {scanned_flagged}/{scanned_total}   target 100%")
    print("Problems:" if problems else "Problems: none")
    print("\n".join(problems))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "dev")
