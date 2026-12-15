"""Compare "rules only" with "rules + local AI (Ollama)" on the sample sets.

Usage (from the project root, with the Ollama app running):
    python -m scripts.ai_experiment                       # picks a small installed model
    python -m scripts.ai_experiment --model llama3.2:3b --sets fresh test

Writes docs/ai_results.md. Decision rule: keep the AI only if it adds correct values
without adding any wrong ones.
"""
import argparse
import sys
import urllib.error
from datetime import datetime

from app.extract import extract
from app.llm import OLLAMA_URL, ai_fill, list_models
from app.pdf_text import read_pages
from scripts.evaluate import ROOT, score

PREFERRED = ("qwen3.5:4b", "qwen3:4b", "llama3.2:3b", "llama3.2:latest", "qwen2.5:3b", "phi3:mini", "mistral:7b")
RESULTS = ROOT / "docs" / "ai_results.md"


def pick_model(installed):
    usable = [m for m in installed if "embed" not in m]
    for name in PREFERRED:
        if name in usable:
            return name
    return usable[0] if usable else None


def run(model, sets, ask=None, url=OLLAMA_URL):
    """Score each set with rules only and with rules + AI. Returns one row of numbers per set."""
    rows = []
    for set_name in sets:
        log = {"asked": 0, "accepted": 0, "rejected": 0, "errors": 0, "seconds": 0.0, "calls": 0, "details": []}

        def with_ai(path):
            result = ai_fill(extract(path), read_pages(path), model, ask=ask, url=url)
            info = result["ai"]
            if info["skipped"]:
                log["details"].append(f"{path.name}: {info['skipped']} document, not sent to the model")
            if info["asked"]:
                log["calls"] += 1
                log["asked"] += len(info["asked"])
                log["accepted"] += len(info["accepted"])
                log["rejected"] += len(info["rejected"])
                log["errors"] += bool(info["error"])
                log["seconds"] += info["seconds"]
                log["details"].append(f"{path.name}: asked {', '.join(info['asked'])}; "
                                      f"accepted {', '.join(info['accepted']) or '-'}; "
                                      f"rejected {', '.join(info['rejected']) or '-'}"
                                      + (f"; error {info['error']}" if info["error"] else ""))
            return result

        rules, with_model = score(set_name), score(set_name, extract_fn=with_ai)
        rows.append({"set": set_name, "rules": rules, "ai": with_model, "log": log})
    return rows


def decision(rows):
    gained = sum(r["ai"]["correct"] - r["rules"]["correct"] for r in rows)
    new_wrong = sum(r["ai"]["wrong"] - r["rules"]["wrong"] for r in rows)
    if new_wrong > 0:
        return f"Do not use: the AI added {new_wrong} wrong value(s)."
    if gained > 0:
        return f"Keep (as reviewed suggestions): +{gained} correct values and no new wrong ones."
    return "No benefit on these sets: the AI added no correct values."


def write_results(model, rows, path=RESULTS):
    lines = [
        "# AI experiment: rules only vs rules + local model",
        "",
        f"Run on {datetime.now():%d %b %Y %H:%M} with Ollama model `{model}`.",
        "Only fields the rules marked missing/ambiguous were sent to the model. A suggestion was kept only if",
        "its quoted line exists in the PDF and the value can be read from that line (status \"suggested\").",
        "",
        "| Set | Correct: rules | Correct: rules + AI | Wrong: rules | Wrong: rules + AI | Asked | Accepted | Rejected | Avg seconds per call |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        ru, ai, log = r["rules"], r["ai"], r["log"]
        avg = log["seconds"] / log["calls"] if log["calls"] else 0
        lines.append(f"| {r['set']} | {ru['correct']}/{ru['fields']} | {ai['correct']}/{ai['fields']} | {ru['wrong']} | "
                     f"{ai['wrong']} | {log['asked']} | {log['accepted']} | {log['rejected']} | {avg:.1f} |")
    lines += ["", f"**Decision:** {decision(rows)}", "", "## Details", ""]
    for r in rows:
        lines.append(f"**{r['set']}**")
        lines += [f"- {d}" for d in r["log"]["details"]] or ["- nothing needed the AI"]
        problems = [p.strip() for p in r["ai"]["problems"]]
        if problems:
            lines.append("- still not correct with AI: " + "; ".join(problems))
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", help="Ollama model name (default: a small installed one)")
    parser.add_argument("--sets", nargs="+", default=["fresh", "test", "unseen", "dev"])
    parser.add_argument("--url", default=OLLAMA_URL)
    args = parser.parse_args(argv)

    try:
        installed = list_models(args.url)
    except (urllib.error.URLError, OSError):
        print(f"Ollama is not reachable at {args.url}. Open the Ollama app (or run 'ollama serve') and try again.")
        return 2
    model = args.model or pick_model(installed)
    if not model:
        print("No chat model is installed. Install a small one, for example:  ollama pull llama3.2:3b")
        return 2
    if model not in installed:
        print(f"Model {model!r} is not installed. Installed: {', '.join(installed) or 'none'}")
        return 2

    print(f"Using {model}. This can take a few minutes on a laptop GPU...")
    print(write_results(model, run(model, args.sets, url=args.url)))
    print(f"\nSaved to {RESULTS.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
