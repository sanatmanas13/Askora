"""
Shared test setup.

1. Storage is redirected to a temp folder BEFORE the app is imported (settings
   and the Chroma client are created at import time), so tests never touch your
   real knowledgehub.db, uploads/ or Chroma data.
2. The real embedding model is replaced by a tiny deterministic one, so tests
   run in seconds with no model download. (Real embedding quality is measured
   separately by eval/run_eval.py.)
3. The LLM is faked, so Ollama does not need to be running.
"""

import hashlib
import math
import os
import re
import sys
import tempfile
import types
from pathlib import Path

import pytest

# ---- 1. isolated storage -------------------------------------------------
_TMP = tempfile.mkdtemp(prefix="knowledgehub_tests_")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP}/test.db"
os.environ["UPLOAD_DIRECTORY"] = f"{_TMP}/uploads"
os.environ["CHROMA_PATH"] = f"{_TMP}/chroma"
os.environ["CHROMA_COLLECTION"] = "test_faq_entries"

# ---- 2. fake embedding model ----------------------------------------------
_STOP = {
    "how", "do", "i", "the", "a", "an", "is", "what", "can", "my", "to", "of",
    "in", "for", "get", "per", "who", "if", "or", "and", "are", "there", "it", "me",
}


def _fake_embed_one(text: str) -> list[float]:
    vec = [0.0] * 8192
    for word in re.findall(r"[a-z]+", text.lower()):
        if word in _STOP:
            continue
        vec[int(hashlib.md5(word.encode()).hexdigest(), 16) % 8192] += 1.0
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


_fake_module = types.ModuleType("utils.embedding")
_fake_module.generate_embeddings = lambda texts: [_fake_embed_one(t) for t in texts]
sys.modules["utils.embedding"] = _fake_module

# ---- fixtures ----------------------------------------------------------------
SAMPLE_FAQ = Path(__file__).resolve().parent.parent / "samples" / "company_faq.txt"


@pytest.fixture(scope="session")
def faq_text() -> str:
    return SAMPLE_FAQ.read_text(encoding="utf-8")


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    import main
    from core.config import settings

    # The fake embeddings are cruder than a real model, so use a looser cutoff here.
    settings.max_distance = 0.75

    with TestClient(main.app) as c:  # `with` makes FastAPI run the lifespan startup
        yield c


@pytest.fixture
def clean_documents(client):
    """Delete every document after the test so tests stay independent."""
    yield
    for doc in client.get("/documents").json():
        client.delete(f"/documents/{doc['id']}")


class FakeLLM:
    """Stands in for services.llm_service.generate_answer."""

    def __init__(self):
        self.calls: list[list[dict]] = []
        self.fail = False

    def __call__(self, messages):
        self.calls.append(messages)
        if self.fail:
            raise RuntimeError("ollama is down")
        return "FAKE ANSWER"


@pytest.fixture
def fake_llm(monkeypatch):
    import routes.documents as documents_route

    llm = FakeLLM()
    monkeypatch.setattr(documents_route, "generate_answer", llm)
    return llm