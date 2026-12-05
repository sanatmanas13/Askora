"""
Gradio front-end for KnowledgeHub AI.

Talks to the FastAPI backend (see BASE_URL). Backend endpoints used:
    POST   /upload            upload a FAQ document
    GET    /documents         list uploaded documents
    DELETE /documents/{id}    delete a document (file + DB row + vectors)
    POST   /ask               ask a question  {question, doc_ids?}

Run the backend first:   uvicorn main:app --reload
Then run this file:      python gradio_ui.py
"""

from pathlib import Path

import gradio as gr
import requests

BASE_URL = "http://127.0.0.1:8000"
ALL_DOCUMENTS = 0  # dropdown value meaning "search every uploaded document"
ALLOWED_TYPES = [".pdf", ".docx", ".txt", ".md"]

BACKEND_DOWN = (
    f"❌ Cannot reach the backend at {BASE_URL}.\n\n"
    "Start it with `uvicorn main:app --reload` and try again."
)


# ----------------------------------------------------------------- helpers

def _error_detail(response: requests.Response) -> str:
    """Pull the readable message out of a FastAPI error response."""
    try:
        return str(response.json()["detail"])
    except Exception:
        return response.text[:200] or f"HTTP {response.status_code}"


def _fetch_documents() -> list[dict]:
    try:
        response = requests.get(f"{BASE_URL}/documents", timeout=10)
        return response.json() if response.status_code == 200 else []
    except requests.exceptions.RequestException:
        return []


def _table_rows(docs: list[dict]) -> list[list]:
    mode_label = {"faq": "FAQ (Q&A pairs)", "generic": "Plain text (no Q&A found)"}
    return [
        [d["id"], d["filename"], mode_label.get(d["parse_mode"], d["parse_mode"]),
         d["chunks_stored"], d["uploaded_at"][:16].replace("T", " ")]
        for d in docs
    ]


def _dropdown_update(docs: list[dict]):
    choices = [("All documents", ALL_DOCUMENTS)] + [
        (f"{d['filename']}  ({d['chunks_stored']} entries)", d["id"]) for d in docs
    ]
    return gr.update(choices=choices, value=ALL_DOCUMENTS)


def _refresh_outputs():
    docs = _fetch_documents()
    return _table_rows(docs), _dropdown_update(docs)


# ----------------------------------------------------------------- actions

def refresh_documents():
    """Runs when the page opens, so documents saved earlier show up again."""
    return _refresh_outputs()


def upload_faq(file):
    if file is None:
        return "Please choose a file first.", *_refresh_outputs()

    path = Path(file if isinstance(file, str) else file.name)
    if path.suffix.lower() not in ALLOWED_TYPES:
        return f"❌ Unsupported file type. Use: {', '.join(ALLOWED_TYPES)}", *_refresh_outputs()

    try:
        with open(path, "rb") as f:
            response = requests.post(f"{BASE_URL}/upload", files={"file": (path.name, f)}, timeout=300)
    except requests.exceptions.RequestException:
        return BACKEND_DOWN, *_refresh_outputs()

    if response.status_code != 200:
        return f"❌ Upload failed: {_error_detail(response)}", *_refresh_outputs()

    data = response.json()
    if data.get("already_uploaded"):
        status = f"ℹ️ **{data['filename']}** was already uploaded ({data['chunks_stored']} entries). Nothing was added."
    elif data["document"]["parse_mode"] == "generic":
        status = (
            f"⚠️ **{data['filename']}** uploaded, but no Q&A structure was found, so it was split into "
            f"{data['chunks_stored']} plain text chunks. Answers may be less precise."
        )
    else:
        status = f"✅ **{data['filename']}** uploaded: {data['chunks_stored']} FAQ entries found."
    return status, *_refresh_outputs()


def delete_document(doc_id):
    if not doc_id or doc_id == ALL_DOCUMENTS:
        return "Select a specific document in the dropdown first.", *_refresh_outputs()

    try:
        response = requests.delete(f"{BASE_URL}/documents/{int(doc_id)}", timeout=30)
    except requests.exceptions.RequestException:
        return BACKEND_DOWN, *_refresh_outputs()

    if response.status_code != 200:
        return f"❌ Delete failed: {_error_detail(response)}", *_refresh_outputs()
    return f"🗑️ {response.json()['message']}", *_refresh_outputs()


def ask_question(question, doc_id):
    if not question or not question.strip():
        return "Please enter a question."

    payload = {"question": question}
    if doc_id and doc_id != ALL_DOCUMENTS:
        payload["doc_ids"] = [int(doc_id)]

    try:
        response = requests.post(f"{BASE_URL}/ask", json=payload, timeout=180)
    except requests.exceptions.RequestException:
        return BACKEND_DOWN

    if response.status_code != 200:
        return f"❌ {_error_detail(response)}"

    data = response.json()

    # Nothing in the FAQ was close enough to the question.
    if not data["success"]:
        text = f"⚠️ {data['answer']}"
        if data.get("suggestions"):
            text += "\n\n**Closest FAQ entries (not a confident match):**\n"
            text += "\n".join(f"- {q}" for q in data["suggestions"])
        return text

    text = data["answer"]
    if data.get("matched_question"):
        top = data["sources"][0]
        category = f" · {top['category']}" if top["category"] else ""
        text += (
            "\n\n---\n"
            f"**Matched FAQ:** {data['matched_question']}\n\n"
            f"📎 {top['filename']}{category} · match {top['score']:.0%}"
        )
    if data.get("related_questions"):
        text += "\n\n**Related questions:**\n" + "\n".join(f"- {q}" for q in data["related_questions"])
    return text


# ---------------------------------------------------------------------- UI

with gr.Blocks(title="KnowledgeHub AI") as demo:
    gr.Markdown(
        "# 📚 KnowledgeHub AI\n"
        "### Onboarding FAQ Assistant\n"
        "Upload your company's FAQ (PDF, Word, TXT or Markdown) and ask questions in plain English "
        "instead of reading the whole document."
    )

    with gr.Row():
        with gr.Column(scale=1):
            file = gr.File(label="Upload FAQ document", file_types=ALLOWED_TYPES)
            upload_btn = gr.Button("Upload", variant="primary")
            upload_status = gr.Markdown()

            docs_table = gr.Dataframe(
                headers=["ID", "File", "Parsed as", "Entries", "Uploaded"],
                datatype=["number", "str", "str", "number", "str"],
                interactive=False,
                label="Uploaded documents",
            )
            scope = gr.Dropdown(
                label="Search in",
                choices=[("All documents", ALL_DOCUMENTS)],
                value=ALL_DOCUMENTS,
            )
            with gr.Accordion("Manage documents", open=False):
                gr.Markdown("Deletes the file selected in **Search in** and all its stored data.")
                delete_btn = gr.Button("Delete selected document", variant="stop")
                delete_status = gr.Markdown()

        with gr.Column(scale=2):
            question = gr.Textbox(
                label="Ask a question",
                placeholder="e.g. How many casual leaves do I get?",
            )
            ask_btn = gr.Button("Ask", variant="primary")
            answer = gr.Markdown()

    upload_btn.click(upload_faq, inputs=file, outputs=[upload_status, docs_table, scope])
    delete_btn.click(delete_document, inputs=scope, outputs=[delete_status, docs_table, scope])
    ask_btn.click(ask_question, inputs=[question, scope], outputs=answer)
    question.submit(ask_question, inputs=[question, scope], outputs=answer)
    demo.load(refresh_documents, outputs=[docs_table, scope])

if __name__ == "__main__":
    demo.launch()