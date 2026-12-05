"""
API tests: upload -> ask -> delete, using a temp DB / temp Chroma, a fake
embedding model and a fake LLM (see conftest.py).
"""

import io
from pathlib import Path

import pytest

from core.config import settings

pytestmark = pytest.mark.usefixtures("clean_documents")

TRAVEL_FAQ = (
    "Q: Can I book my own flight?\nA: No, use the travel desk.\n\n"
    "Q: What is the hotel limit?\nA: Up to 6000 per night.\n"
)


def upload(client, name: str, data: bytes):
    return client.post("/upload", files={"file": (name, io.BytesIO(data), "application/octet-stream")})


def uploaded_files() -> list[str]:
    return [p.name for p in Path(settings.upload_directory).iterdir()]


# ------------------------------------------------------------------ basics

def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


# ------------------------------------------------------------------ upload

def test_upload_faq_stores_one_entry_per_qa_pair(client, faq_text):
    r = upload(client, "faq.txt", faq_text.encode())
    assert r.status_code == 200
    body = r.json()
    assert body["success"] is True
    assert body["chunks_stored"] == 9
    assert body["document"]["parse_mode"] == "faq"


def test_uploaded_document_appears_in_listing(client, faq_text):
    upload(client, "faq.txt", faq_text.encode())
    docs = client.get("/documents").json()
    assert [d["filename"] for d in docs] == ["faq.txt"]


def test_same_file_uploaded_twice_is_stored_once(client, faq_text):
    first = upload(client, "faq.txt", faq_text.encode()).json()
    second = upload(client, "copy-of-faq.txt", faq_text.encode()).json()

    assert second["already_uploaded"] is True
    assert second["document"]["id"] == first["document"]["id"]
    assert len(client.get("/documents").json()) == 1
    assert len(uploaded_files()) == 1  # no second file on disk


def test_unsupported_extension_is_rejected(client):
    r = upload(client, "malware.exe", b"data")
    assert r.status_code == 400


def test_empty_file_is_rejected(client):
    assert upload(client, "empty.txt", b"").status_code == 400


def test_oversized_file_is_rejected(client, monkeypatch):
    monkeypatch.setattr(settings, "max_upload_mb", 0)
    assert upload(client, "faq.txt", b"Q: a b c?\nA: yes\n").status_code == 413


def test_path_traversal_filename_is_sanitised(client, faq_text):
    r = upload(client, "../../evil.txt", faq_text.encode())
    assert r.status_code == 200
    assert r.json()["filename"] == "evil.txt"
    # saved under a random name, inside the upload directory only
    assert all(name != "evil.txt" for name in uploaded_files())


def test_text_without_qa_structure_falls_back_to_generic_chunks(client):
    r = upload(client, "notes.txt", ("Some long text without any faq structure. " * 80).encode())
    assert r.status_code == 200
    assert r.json()["document"]["parse_mode"] == "generic"
    assert r.json()["chunks_stored"] >= 1


def test_docx_upload(client, tmp_path):
    import docx

    document = docx.Document()
    table = document.add_table(rows=2, cols=2)
    table.rows[0].cells[0].text, table.rows[0].cells[1].text = "Can I book my own flight?", "No, use the travel desk."
    table.rows[1].cells[0].text, table.rows[1].cells[1].text = "What is the hotel limit?", "Up to 6000 per night."
    path = tmp_path / "travel.docx"
    document.save(path)

    r = upload(client, "travel.docx", path.read_bytes())
    assert r.status_code == 200
    assert r.json()["chunks_stored"] == 2
    assert r.json()["document"]["parse_mode"] == "faq"


# ------------------------------------------------------------------ ask

def test_ask_returns_answer_and_matched_question(client, faq_text, fake_llm):
    upload(client, "faq.txt", faq_text.encode())
    r = client.post("/ask", json={"question": "How many casual leaves do I get?"}).json()

    assert r["success"] is True
    assert r["answer"] == "FAKE ANSWER"
    assert r["matched_question"] == "How many casual leaves do I get per year?"
    assert r["sources"][0]["filename"] == "faq.txt"
    assert 0 < r["sources"][0]["score"] <= 1


def test_llm_receives_the_matched_faq_entry_and_rules(client, faq_text, fake_llm):
    upload(client, "faq.txt", faq_text.encode())
    client.post("/ask", json={"question": "When is salary credited?"})

    system, user = fake_llm.calls[0]
    assert system["role"] == "system" and "ONLY" in system["content"]
    assert "Q: When is salary credited?" in user["content"]
    assert "last working day" in user["content"]


def test_off_topic_question_says_not_found_and_skips_llm(client, faq_text, fake_llm):
    upload(client, "faq.txt", faq_text.encode())
    r = client.post("/ask", json={"question": "Who won the football world cup in Brazil?"}).json()

    assert r["success"] is False
    assert "couldn't find" in r["answer"]
    assert fake_llm.calls == []  # LLM never called -> no chance to hallucinate
    assert r["suggestions"] == []  # nothing is even loosely related, so no noisy hints


def test_ask_with_nothing_uploaded_says_not_found(client, fake_llm):
    r = client.post("/ask", json={"question": "How do I apply for leave?"}).json()
    assert r["success"] is False
    assert fake_llm.calls == []


def test_empty_question_is_rejected(client):
    assert client.post("/ask", json={"question": "   "}).status_code == 400


def test_search_can_be_limited_to_one_document(client, faq_text, fake_llm):
    leave_id = upload(client, "faq.txt", faq_text.encode()).json()["document"]["id"]
    travel_id = upload(client, "travel.txt", TRAVEL_FAQ.encode()).json()["document"]["id"]
    question = {"question": "What is the hotel limit?"}

    assert client.post("/ask", json={**question, "doc_ids": [travel_id]}).json()["success"] is True
    assert client.post("/ask", json={**question, "doc_ids": [leave_id]}).json()["success"] is False


def test_llm_failure_returns_503(client, faq_text, fake_llm):
    upload(client, "faq.txt", faq_text.encode())
    fake_llm.fail = True
    r = client.post("/ask", json={"question": "How do I apply for leave?"})
    assert r.status_code == 503


# ------------------------------------------------------------------ delete

def test_delete_removes_row_file_and_vectors(client, faq_text, fake_llm):
    from utils import vector_store

    doc_id = upload(client, "faq.txt", faq_text.encode()).json()["document"]["id"]
    assert client.delete(f"/documents/{doc_id}").status_code == 200

    assert client.get("/documents").json() == []
    assert uploaded_files() == []
    assert vector_store._collection.get(where={"doc_id": doc_id})["ids"] == []
    assert client.post("/ask", json={"question": "How do I apply for leave?"}).json()["success"] is False


def test_deleting_unknown_document_returns_404(client):
    assert client.delete("/documents/99999").status_code == 404