import hashlib
import logging
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.config import settings
from core.database import get_db
from core.models import Document
from services.llm_service import generate_answer
from utils import vector_store
from utils.embedding import generate_embeddings
from utils.faq_parser import extract_text, parse_faq
from utils.faq_prompt import build_faq_messages
from utils.text_chunker import chunk_text
from utils.text_cleaner import clean_text

router = APIRouter()

logger = logging.getLogger(__name__)

UPLOAD_DIR = Path(settings.upload_directory)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

NOT_FOUND_MESSAGE = (
    "I couldn't find this in the FAQ. Please check with HR or your manager."
)

# Entries slightly outside the match cutoff are still offered as "did you mean...?"
# hints. Anything further away is unrelated, so we show nothing rather than noise.
SUGGESTION_MARGIN = 0.15


class QuestionRequest(BaseModel):
    question: str
    # Optional: restrict the search to specific uploaded documents.
    doc_ids: list[int] | None = None


def _doc_to_dict(doc: Document) -> dict:
    return {
        "id": doc.id,
        "filename": doc.original_name,
        "file_type": doc.file_type,
        "parse_mode": doc.parse_mode,
        "chunks_stored": doc.chunk_count,
        "uploaded_at": doc.uploaded_at.isoformat(),
    }


def _build_entries(raw_text: str) -> tuple[list[dict], str]:
    """Turn raw text into retrievable entries. FAQ pairs first, plain chunks as fallback."""
    faq_items = parse_faq(raw_text)

    if len(faq_items) >= settings.min_faq_items:
        entries = [
            {
                "question": item.question,
                "answer": item.answer,
                "category": item.category,
                "mode": "faq",
                "embed_text": (
                    f"{item.question}\n{item.answer}"
                    if settings.embed_with_answer
                    else item.question
                ),
            }
            for item in faq_items
        ]
        return entries, "faq"

    chunks = chunk_text(clean_text(raw_text))
    entries = [
        {"question": "", "answer": chunk, "category": "", "mode": "generic", "embed_text": chunk}
        for chunk in chunks
    ]
    return entries, "generic"


# NOTE: these are plain `def` (not `async def`) on purpose. Embedding and Ollama
# calls are blocking; FastAPI runs plain `def` endpoints in a threadpool, so one
# slow request no longer freezes the whole server.

@router.post("/upload")
def upload_document(file: UploadFile = File(...), db: Session = Depends(get_db)):
    # Path(...).name drops any directory parts ("../../x.pdf" -> "x.pdf").
    original_name = Path(file.filename or "").name
    ext = Path(original_name).suffix.lower()
    logger.info("Uploading document: %s", original_name)

    if ext not in settings.allowed_extensions:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Allowed: {', '.join(settings.allowed_extensions)}",
        )

    content = file.file.read()
    if not content:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(
            status_code=413, detail=f"File is larger than {settings.max_upload_mb} MB."
        )

    # Same file uploaded again -> reuse the existing document, don't duplicate vectors.
    file_hash = hashlib.sha256(content).hexdigest()
    existing = db.scalar(select(Document).where(Document.file_hash == file_hash))
    if existing:
        logger.info("Duplicate upload of document id=%s", existing.id)
        return {
            "success": True,
            "already_uploaded": True,
            "message": "This document was already uploaded.",
            "filename": existing.original_name,
            "chunks_stored": existing.chunk_count,
            "document": _doc_to_dict(existing),
        }

    stored_name = f"{uuid.uuid4().hex}{ext}"
    file_path = UPLOAD_DIR / stored_name
    file_path.write_bytes(content)

    doc_id: int | None = None
    try:
        raw_text = extract_text(file_path)
        entries, mode = _build_entries(raw_text)
        if not entries:
            raise HTTPException(
                status_code=422, detail="No readable text could be extracted from this file."
            )
        logger.info("Parsed %d entries (mode=%s)", len(entries), mode)

        doc = Document(
            original_name=original_name,
            stored_name=stored_name,
            file_hash=file_hash,
            file_type=ext,
            parse_mode=mode,
            chunk_count=0,
        )
        db.add(doc)
        db.flush()  # assigns doc.id without committing yet
        doc_id = doc.id

        embeddings = generate_embeddings([e["embed_text"] for e in entries])
        stored = vector_store.add_entries(doc_id, original_name, entries, embeddings)

        doc.chunk_count = stored
        db.commit()
    except Exception:
        # Undo everything so the file, the DB row and the vectors never get out of sync.
        db.rollback()
        file_path.unlink(missing_ok=True)
        if doc_id is not None:
            vector_store.delete_document(doc_id)
        raise

    logger.info("Stored %d entries for %s (id=%s)", stored, original_name, doc_id)
    return {
        "success": True,
        "already_uploaded": False,
        "message": "Document uploaded successfully.",
        "filename": original_name,
        "chunks_stored": stored,
        "document": _doc_to_dict(doc),
    }


@router.get("/documents")
def list_documents(db: Session = Depends(get_db)):
    docs = db.scalars(select(Document).order_by(Document.uploaded_at.desc())).all()
    return [_doc_to_dict(d) for d in docs]


@router.delete("/documents/{doc_id}")
def delete_document(doc_id: int, db: Session = Depends(get_db)):
    doc = db.get(Document, doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found.")

    vector_store.delete_document(doc_id)
    (UPLOAD_DIR / doc.stored_name).unlink(missing_ok=True)
    db.delete(doc)
    db.commit()

    logger.info("Deleted document id=%s (%s)", doc_id, doc.original_name)
    return {"success": True, "message": f"Deleted '{doc.original_name}'."}


@router.post("/ask")
def ask_question(request: QuestionRequest):
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    logger.info("Question received: %s", question)

    query_embedding = generate_embeddings([question])[0]
    hits = vector_store.search(query_embedding, settings.top_k, request.doc_ids)

    # Only entries close enough to the question count as a match.
    relevant = [h for h in hits if h["distance"] <= settings.max_distance]

    if not relevant:
        logger.warning("No FAQ entry within distance %.2f", settings.max_distance)
        return {
            "success": False,
            "question": question,
            "answer": NOT_FOUND_MESSAGE,
            "matched_question": None,
            "sources": [],
            "related_questions": [],
            "suggestions": [
                h["question"]
                for h in hits
                if h["question"] and h["distance"] <= settings.max_distance + SUGGESTION_MARGIN
            ],
        }

    try:
        answer = generate_answer(build_faq_messages(question, relevant))
    except RuntimeError as exc:
        logger.error("LLM call failed: %s", exc)
        raise HTTPException(
            status_code=503, detail="The language model is unavailable. Is Ollama running?"
        ) from exc

    sources = [
        {
            "question": h["question"],
            "category": h["category"],
            "filename": h["filename"],
            "score": round(1 - h["distance"], 3),  # cosine similarity
        }
        for h in relevant
    ]

    return {
        "success": True,
        "question": question,
        "answer": answer,
        "matched_question": relevant[0]["question"] or None,
        "sources": sources,
        "related_questions": [h["question"] for h in relevant[1:] if h["question"]],
        "suggestions": [],
    }