"""Optional AI help for the fields the rules could not find.

The rules always run first. Only fields they marked "missing" or "ambiguous" are sent to a
local model (Ollama, on this computer, so invoice text never leaves the machine). The model
must answer with the value AND the exact line of the PDF it read it from. A suggestion is kept
only if:
  1. that line really exists in the PDF text (no invented evidence), and
  2. the value can be read back from that line (the same date or amount, or the same text).
Kept suggestions get status "suggested", never "found": a person still checks them in review.

Turn it on for the API by setting DOCFLOW_AI_MODEL (for example "llama3.2:3b").
"""
import json
import os
import re
import time
import urllib.error
import urllib.request

from app.extract import DATE_FORMATS, FIELDS, parse_date
from app.review import clean_amount

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
TARGET_STATUSES = ("missing", "ambiguous")
MIN_QUOTE = 6            # a shorter "quote" could match almost any line
AMOUNT_IN_TEXT = re.compile(r"\d[\d,]*(?:\.\d{1,2})?")
# Ollama runs on this computer: connect directly, never through a proxy configured for the internet.
_LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))

FIELD_HELP = {
    "invoice_no": "the invoice number: the seller's own number for this invoice (not a PO number, order number or GSTIN)",
    "date": "the invoice date (not a due date, PO date or order date)",
    "total": "the final amount to pay for this invoice, including tax",
    "supplier": "the name of the company that issued the invoice (the seller, not the buyer)",
    "tax": "the total tax amount (GST, CGST + SGST, IGST or VAT added together)",
}


# ---------- talking to Ollama ----------

def _post(url, payload, timeout):
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    with _LOCAL.open(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def list_models(url=OLLAMA_URL, timeout=5):
    """Names of the models installed in Ollama. Raises URLError if Ollama isn't running."""
    with _LOCAL.open(url + "/api/tags", timeout=timeout) as resp:
        return [m["name"] for m in json.loads(resp.read().decode("utf-8")).get("models", [])]


def ollama_chat(prompt, model, schema, url=OLLAMA_URL, timeout=180):
    """Ask the local model; the answer is forced into JSON matching `schema`. Returns the JSON text."""
    payload = {"model": model, "messages": [{"role": "user", "content": prompt}], "stream": False,
               "format": schema, "options": {"temperature": 0}, "think": False}
    try:
        return _post(url + "/api/chat", payload, timeout)["message"]["content"]
    except urllib.error.HTTPError as e:
        # Older Ollama versions or models without a "thinking" mode may refuse the think option.
        if e.code == 400 and "think" in e.read().decode("utf-8", "ignore").lower():
            payload.pop("think")
            return _post(url + "/api/chat", payload, timeout)["message"]["content"]
        raise


# ---------- building the question ----------

def build_prompt(pages, targets):
    text = "\n".join(line for p in pages for line in p.lines)
    wanted = "\n".join(f"- {name}: {FIELD_HELP[name]}" for name in targets)
    return (
        "You read text taken from an invoice PDF and find some fields.\n"
        "Rules:\n"
        "- Use only the invoice text below. Never guess.\n"
        "- For each field give \"value\" and \"line\". \"line\" must be copied exactly from the invoice text.\n"
        "- If a field is not in the text, give \"\" for both.\n\n"
        f"Fields to find:\n{wanted}\n\n"
        f"Invoice text:\n<<<\n{text}\n>>>\n"
        "Answer only with JSON."
    )


def schema_for(targets):
    item = {"type": "object", "properties": {"value": {"type": "string"}, "line": {"type": "string"}},
            "required": ["value", "line"]}
    return {"type": "object", "properties": {name: item for name in targets}, "required": list(targets)}


# ---------- checking the answer ----------

def _norm(text):
    return re.sub(r"\s+", " ", text or "").strip()


def find_line(quote, pages):
    """(page number, PDF line) of the first line containing the quote, or None."""
    q = _norm(quote).lower()
    if len(q) < MIN_QUOTE:
        return None
    for p in pages:
        for line in p.lines:
            if q in _norm(line).lower():
                return p.page_no, line
    return None


def dates_in(line):
    """Every date written in the line, as YYYY-MM-DD."""
    found = set()
    for pattern, _ in DATE_FORMATS:
        for m in pattern.finditer(line):
            iso = parse_date(m.group(0))
            if iso:
                found.add(iso)
    return found


def value_from_line(name, value, line):
    """The cleaned value if it can be read from the line, else None."""
    value = _norm(value)
    if not value:
        return None
    if name == "date":
        iso = parse_date(value)
        return iso if iso and iso in dates_in(line) else None
    if name in ("total", "tax"):
        amount = clean_amount(value)
        amounts = {clean_amount(a) for a in AMOUNT_IN_TEXT.findall(line)}
        return amount if amount and amount in amounts else None
    if name == "invoice_no" and not any(ch.isdigit() for ch in value):
        return None
    return value if value.lower() in _norm(line).lower() else None


def verify(name, value, quote, pages):
    """(clean value, page, PDF line) if the suggestion is backed by a real line of the PDF, else None."""
    located = find_line(quote, pages)
    if located is None:
        return None
    page_no, line = located
    clean = value_from_line(name, value, line)
    return (clean, page_no, line) if clean else None


# ---------- putting it together ----------

def ai_fill(result, pages, model, ask=None, url=OLLAMA_URL):
    """Fill missing/ambiguous fields of an extraction result with verified AI suggestions (in place)."""
    ask = ask or ollama_chat
    targets = [n for n in FIELDS if result["fields"][n]["status"] in TARGET_STATUSES]
    info = {"model": model, "asked": [], "accepted": [], "rejected": [], "error": None, "seconds": 0.0,
            "skipped": None}
    result["ai"] = info
    if result["doc_type"] != "typed":
        info["skipped"] = result["doc_type"]   # scanned pages have no text to read: nothing is sent
        return result
    if not targets:
        return result                          # the rules found everything
    info["asked"] = targets

    started = time.time()
    try:
        answer = json.loads(ask(build_prompt(pages, targets), model, schema_for(targets), url))
        if not isinstance(answer, dict):
            raise ValueError("answer is not a JSON object")
    except Exception as e:                # Ollama down, timeout, bad JSON: keep the rules' result as it is
        info["error"] = f"{type(e).__name__}: {e}"
        result["flags"].append("ai_error")
        return result
    finally:
        info["seconds"] = round(time.time() - started, 2)

    for name in targets:
        item = answer.get(name) if isinstance(answer.get(name), dict) else {}
        checked = verify(name, item.get("value"), item.get("line"), pages)
        if checked is None:
            if _norm(item.get("value")):
                info["rejected"].append(name)          # the model answered, but its evidence didn't hold up
            continue
        value, page_no, line = checked
        result["fields"][name] = {"value": value, "page": page_no, "source_line": line, "status": "suggested"}
        result["flags"] = [f for f in result["flags"] if not f.startswith(name + "_")] + [f"{name}_suggested"]
        info["accepted"].append(name)
    return result
