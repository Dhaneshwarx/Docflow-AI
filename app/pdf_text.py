"""Read the text of each PDF page and decide whether the file is typed or scanned.

A typed PDF has a text layer we can read directly. A scanned PDF is only
pictures of pages, so there is no text to read and DocFlow must flag it
instead of guessing.

Usage (from the project root):
    python -m app.pdf_text samples/dev
"""
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pdfplumber

# A page with fewer readable characters than this is treated as an image.
MIN_CHARS_PER_PAGE = 20


@dataclass
class PageText:
    page_no: int          # 1-based, as a person would count pages
    text: str
    lines: list[str]
    # Each word with its position: {"text", "x0", "top"}. Used to read a value
    # printed under its label in a table header (column layout).
    words: list[dict] = field(default_factory=list)


def read_pages(path):
    """Return the text of every page in the PDF."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(path)
    pages = []
    with pdfplumber.open(path) as pdf:
        for i, page in enumerate(pdf.pages, start=1):
            text = page.extract_text() or ""
            lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
            words = [{"text": w["text"], "x0": w["x0"], "top": w["top"]} for w in page.extract_words()]
            pages.append(PageText(page_no=i, text=text, lines=lines, words=words))
    return pages


def classify(pages):
    """'typed' if every page has text, 'scanned' if none do, else 'mixed'."""
    has_text = [len(p.text.strip()) >= MIN_CHARS_PER_PAGE for p in pages]
    if all(has_text):
        return "typed"
    if not any(has_text):
        return "scanned"
    return "mixed"


def main(folder):
    for pdf_path in sorted(Path(folder).glob("*.pdf")):
        pages = read_pages(pdf_path)
        chars = sum(len(p.text) for p in pages)
        print(f"{pdf_path.name:14} {classify(pages):8} pages={len(pages)} chars={chars}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "samples/dev")
