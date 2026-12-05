"""
ChromaDB wrapper.

Every vector carries `doc_id` (the row id in the `documents` table) so that
documents can be searched selectively and deleted completely.

Uses cosine distance, so 0 = identical and larger = less similar.
"""

import chromadb

from core.config import settings

_client = chromadb.PersistentClient(path=settings.chroma_path)
_collection = _client.get_or_create_collection(
    name=settings.chroma_collection,
    metadata={"hnsw:space": "cosine"},
)


def _to_floats(vector) -> list[float]:
    return [float(x) for x in vector]


def add_entries(doc_id: int, filename: str, entries: list[dict], embeddings) -> int:
    """Store entries (dicts with question/answer/category/mode) and their embeddings."""
    if not entries:
        return 0

    _collection.add(
        ids=[f"{doc_id}-{i}" for i in range(len(entries))],
        embeddings=[_to_floats(e) for e in embeddings],
        documents=[
            f"Q: {e['question']}\nA: {e['answer']}" if e["question"] else e["answer"]
            for e in entries
        ],
        metadatas=[
            {
                "doc_id": doc_id,
                "filename": filename,
                "question": e["question"],
                "answer": e["answer"],
                "category": e["category"],
                "mode": e["mode"],
            }
            for e in entries
        ],
    )
    return len(entries)


def search(query_embedding, top_k: int, doc_ids: list[int] | None = None) -> list[dict]:
    """Return the closest entries, nearest first, each with its cosine distance."""
    if _collection.count() == 0:
        return []

    result = _collection.query(
        query_embeddings=[_to_floats(query_embedding)],
        n_results=top_k,
        where={"doc_id": {"$in": doc_ids}} if doc_ids else None,
        include=["metadatas", "distances"],
    )

    hits = []
    for meta, distance in zip(result["metadatas"][0], result["distances"][0]):
        hits.append({**meta, "distance": float(distance)})
    return hits


def delete_document(doc_id: int) -> None:
    """Remove every vector belonging to one document."""
    _collection.delete(where={"doc_id": doc_id})