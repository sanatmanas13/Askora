"""Unit tests for utils/faq_parser.py (pure Python, no server needed)."""

from pathlib import Path

from utils.faq_parser import extract_text, parse_faq


def test_sample_faq_yields_nine_entries(faq_text):
    items = parse_faq(faq_text)
    assert len(items) == 9
    assert items[0].question == "How many casual leaves do I get per year?"


def test_categories_are_attached_to_entries(faq_text):
    items = parse_faq(faq_text)
    assert items[0].category == "Leave Policy"
    assert items[3].category == "Work From Home"
    assert items[-1].category == "Payroll"


def test_multiline_answer_stays_in_one_entry(faq_text):
    apply_leave = parse_faq(faq_text)[1]
    assert apply_leave.question == "How do I apply for leave?"
    assert "HR portal" in apply_leave.answer
    assert "3 days off" in apply_leave.answer


def test_answer_prefix_is_removed(faq_text):
    for item in parse_faq(faq_text):
        assert not item.answer.startswith("A:")


def test_intro_text_before_first_question_is_ignored(faq_text):
    assert all("New Joiner FAQ" not in item.answer for item in parse_faq(faq_text))


def test_plain_prose_is_not_an_faq():
    assert parse_faq("Just a paragraph.\nNothing question-like here at all.") == []


def test_numbered_steps_inside_an_answer_are_not_questions():
    text = (
        "How do I claim expenses?\n"
        "1. Open the portal\n"
        "2. Upload receipts\n"
        "3. Submit\n"
        "What is the notice period?\n"
        "It is 60 days.\n"
    )
    items = parse_faq(text)
    assert [i.question for i in items] == ["How do I claim expenses?", "What is the notice period?"]
    assert "Upload receipts" in items[0].answer


def test_question_without_answer_is_dropped():
    text = "Q: Orphan question?\nQ: Real question?\nA: Real answer.\n"
    items = parse_faq(text)
    assert [i.question for i in items] == ["Real question?"]


def test_answer_line_with_inner_question_mark_is_not_a_new_question():
    text = "Q: Where is HR?\nA: Second floor. Why not visit today?\n"
    items = parse_faq(text)
    assert len(items) == 1
    assert "Why not visit today?" in items[0].answer


def test_markdown_headings_as_questions_and_categories():
    text = (
        "# Benefits\n"
        "## What insurance is covered?\nHealth cover for you and family.\n"
        "## Is there a gym allowance?\nYes, 500 per month.\n"
    )
    items = parse_faq(text)
    assert len(items) == 2
    assert [i.category for i in items] == ["Benefits", "Benefits"]


def test_docx_table_and_headings(tmp_path: Path):
    import docx

    document = docx.Document()
    document.add_heading("Travel", 1)
    table = document.add_table(rows=3, cols=2)
    table.rows[0].cells[0].text, table.rows[0].cells[1].text = "Question", "Answer"
    table.rows[1].cells[0].text, table.rows[1].cells[1].text = "Can I book my own flight?", "No, use the travel desk."
    table.rows[2].cells[0].text, table.rows[2].cells[1].text = "What is the hotel limit?", "Up to 6000 per night."
    path = tmp_path / "travel.docx"
    document.save(path)

    items = parse_faq(extract_text(path))
    assert [i.question for i in items] == ["Can I book my own flight?", "What is the hotel limit?"]
    assert items[0].answer == "No, use the travel desk."