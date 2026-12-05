"""
FAQ-aware text extraction and parsing.

A generic RAG pipeline cuts text into fixed-size chunks, which can split a
question from its answer. Here we instead turn the document into
(question, answer, category) items so that each FAQ entry is one retrievable unit.

Recognised question formats:
  - "Q: ...", "Q1.", "Question 3:" prefixes (answers may use "A:" / "Answer:")
  - any single line ending in "?" (e.g. "How do I apply for leave?")
  - Markdown / Word headings that are questions ("## How do I ...?")
Recognised category formats:
  - Markdown / Word headings that are not questions ("## Leave Policy")
  - "Category: ..." or "Section: ..." lines
  - ALL-CAPS lines ("LEAVE POLICY")
Word tables with a Question | Answer layout are also supported.

Known limitation: PDFs whose questions wrap onto two lines may be split badly.
When fewer than `min_faq_items` pairs are found, the caller falls back to
generic chunking, so such files still work (just less precisely).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass
class FAQItem:
    question: str
    answer: str
    category: str = ""


# ---------------------------------------------------------------- extraction

def extract_text(path: Path) -> str:
    """Return the text of a .pdf / .docx / .txt / .md file."""
    ext = path.suffix.lower()

    if ext == ".pdf":
        from utils.pdf_parser import extract_text_from_pdf  # your existing helper
        return extract_text_from_pdf(path)

    if ext == ".docx":
        return _extract_docx(path)

    if ext in (".txt", ".md"):
        return path.read_text(encoding="utf-8", errors="ignore")

    raise ValueError(f"Unsupported file type: {ext}")


def _extract_docx(path: Path) -> str:
    from docx import Document  # python-docx

    doc = Document(str(path))
    lines: list[str] = []

    for p in doc.paragraphs:
        text = p.text.strip()
        if not text:
            lines.append("")
            continue
        style = p.style.name if p.style is not None and p.style.name else ""
        # Keep Word headings as markdown headings so the parser sees them.
        if style.startswith("Heading") or style == "Title":
            lines.append(f"## {text}")
        else:
            lines.append(text)

    # FAQs are often written as a two-column table: Question | Answer.
    for table in doc.tables:
        lines.append("")
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells]
            if len(cells) < 2 or not cells[0] or not cells[1]:
                continue
            if cells[0].lower() in ("question", "questions", "q"):
                continue  # header row
            lines.append(f"Q: {cells[0]}")
            lines.append(f"A: {cells[1]}")
            lines.append("")

    return "\n".join(lines)


# ------------------------------------------------------------------- parsing

_Q_EXPLICIT = re.compile(r"^\s*Q(?:uestion)?\s*\d*\s*[:.)\-–]\s*(.+)$", re.I)
_NUMBERED = re.compile(r"^\s*\d+\s*[.)]\s*(.+)$")
_A_MARKER = re.compile(r"^\s*A(?:nswer)?\s*\d*\s*[:.)\-–]\s*(.*)$", re.I)
_CATEGORY_PREFIX = re.compile(r"^\s*(?:Category|Section|Topic)\s*:\s*(.+)$", re.I)


def _clean_inline(text: str) -> str:
    text = text.replace("**", "").replace("__", "")
    return re.sub(r"[ \t]+", " ", text).strip()


def _is_plain_question(text: str) -> bool:
    """A standalone one-line question: ends with '?', 3+ words, one sentence."""
    if not text.endswith("?") or len(text) > 250 or len(text.split()) < 3:
        return False
    # "Ask HR. Why wait?" is an answer line, not a question line.
    return re.search(r"[.!?]\s", text[:-1] + " ") is None


def _match_question(line: str) -> str | None:
    """Return the question text if `line` starts a new FAQ entry, else None."""
    text = _clean_inline(re.sub(r"^\s*#{1,6}\s*", "", line))
    text = re.sub(r"^[•\-\*]\s+", "", text)  # bullet marker

    m = _Q_EXPLICIT.match(text)
    if m:
        return m.group(1).strip()

    m = _NUMBERED.match(text)
    if m and _is_plain_question(m.group(1).strip()):
        # Numbered lines count only if they end in '?', so numbered steps
        # inside an answer ("1. Log in") are not mistaken for questions.
        return m.group(1).strip()

    if _is_plain_question(text):
        return text

    return None


def _match_category(line: str) -> str | None:
    stripped = line.strip()

    if stripped.startswith("#"):
        return _clean_inline(stripped.lstrip("#"))

    m = _CATEGORY_PREFIX.match(stripped)
    if m:
        return _clean_inline(m.group(1))

    if (
        stripped.isupper()
        and 2 <= len(stripped) <= 60
        and not stripped.endswith((".", "?", ":", ","))
        and any(ch.isalpha() for ch in stripped)
    ):
        return _clean_inline(stripped.title())

    return None


def _join_answer(lines: list[str]) -> str:
    text = "\n".join(lines).strip()
    return re.sub(r"\n{3,}", "\n\n", text)


def parse_faq(text: str) -> list[FAQItem]:
    """Split raw text into FAQ items. Returns [] when nothing FAQ-like is found."""
    items: list[FAQItem] = []

    category = ""            # most recent heading seen
    question: str | None = None
    question_category = ""
    answer_lines: list[str] = []

    def flush() -> None:
        nonlocal question, answer_lines
        if question is not None:
            answer = _join_answer(answer_lines)
            if answer:  # a question with no answer is not an FAQ entry
                items.append(FAQItem(question, answer, question_category))
        question, answer_lines = None, []

    for raw_line in text.splitlines():
        line = raw_line.strip()

        if not line:
            if question is not None:
                answer_lines.append("")
            continue

        q = _match_question(line)
        if q is not None:
            flush()
            question, question_category = q, category
            continue

        cat = _match_category(line)
        if cat is not None:
            flush()
            category = cat
            continue

        if question is None:
            continue  # intro text before the first question

        m = _A_MARKER.match(line)
        answer_lines.append(_clean_inline(m.group(1)) if m else _clean_inline(line))

    flush()
    return items
