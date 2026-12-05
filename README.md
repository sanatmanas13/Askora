# 📚 FAQ Onboarding Assistant

![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-green)
![Gradio](https://img.shields.io/badge/Gradio-UI-orange)
![ChromaDB](https://img.shields.io/badge/VectorDB-ChromaDB-purple)
![Ollama](https://img.shields.io/badge/LLM-Ollama%20(local)-black)
![License](https://img.shields.io/badge/License-MIT-yellow)

When someone joins a company, they are handed a long FAQ or policy document: leave rules, work-from-home policy, IT setup, payroll. Reading all of it to find one answer is slow.

**FAQ Onboarding Assistant** lets a new joiner upload that FAQ once and simply ask questions in plain English. It finds the matching FAQ entry and answers from it, and when the FAQ does not contain the answer it says so instead of guessing.

Everything runs locally (local embeddings, local LLM through Ollama), so company documents never leave your machine.

> **Origin.** This project extends the generic PDF question-answering RAG pipeline of [KnowledgeHub AI](https://github.com/sanatmanas13/knowledgehub-ai), built during my internship at Shorthills AI. The FAQ-specific parsing, relevance gate, document management, tests and evaluation described below were added afterwards.

---

## 📸 Demo

### Home screen
Upload an FAQ (PDF, Word, TXT or Markdown), see what is stored, and ask questions.

![Home Screen](assets/home.png)

### Upload
The system reports how many FAQ entries it found, or warns when a file has no Q&A structure and was split into plain chunks.

![Upload Success](assets/upload-success.png)

### Answer with the matched FAQ
Each answer shows the FAQ question it was based on, the source file, the category, a match percentage and related questions.

![Answer Demo](assets/answer-demo.png)

### "Not in the FAQ"
When nothing in the FAQ is close enough, the assistant refuses to guess and points the user to HR.

![Not Found Demo](assets/not-found-demo.png)

---

## ✨ What makes it FAQ-specific

A generic RAG pipeline cuts text into fixed-size chunks, which can separate a question from its answer. This project treats an FAQ as what it is, a list of question-answer pairs.

| Generic RAG | This project |
|---|---|
| Fixed 1000-character chunks | **One entry per Q&A pair**, with its category |
| Matches the user's question against paragraphs | Matches it against **FAQ questions** (configurable) |
| Always sends something to the LLM | **Relevance gate:** if no entry is close enough, the LLM is not called and the user gets a clear "not in the FAQ" reply |
| Free-form prompt | Prompt restricted to the matched FAQ entries: no invented policies, numbers or contacts |
| Answer only | Answer **plus** matched question, source, category, match score, related questions and "did you mean" hints |
| Uploads saved as-is | Hash-based duplicate detection, random stored filenames, size/type checks, and full deletion of a document (file, database row and vectors) |
| PDF only | PDF, Word (`.docx`, including Question \| Answer tables), `.txt`, `.md` |

If a file has no recognisable Q&A structure, it falls back to generic chunking, so it still works (just less precisely), and the UI tells you.

---

## 🧠 How it works

```mermaid
flowchart TD
    subgraph Upload
        U1[POST /upload] --> U2[Validate type, size, SHA-256 duplicate check]
        U2 --> U3[Extract text: pdf / docx / txt / md]
        U3 --> U4{Q&A pairs found?}
        U4 -- yes --> U5[One entry per Q&A pair + category]
        U4 -- no --> U6[Fallback: 1000/300 character chunks]
        U5 --> U7[Embed with all-MiniLM-L6-v2]
        U6 --> U7
        U7 --> U8[(ChromaDB vectors + doc_id)]
        U2 --> U9[(SQLite: document metadata)]
    end
    subgraph Ask
        A1[POST /ask] --> A2[Embed question]
        A2 --> A3[Search top-k in ChromaDB]
        A3 --> A4{Best match within MAX_DISTANCE?}
        A4 -- no --> A5["Not in the FAQ" + suggestions]
        A4 -- yes --> A6[FAQ-restricted prompt]
        A6 --> A7[Ollama LLM]
        A7 --> A8[Answer + matched FAQ + sources + related questions]
    end
```

Three stores are kept consistent: the original file on disk, a metadata row in SQLite, and the vectors in ChromaDB. A failed upload is rolled back in all three, and deleting a document removes all three.

---

## 🛠️ Tech Stack

- **Python**, **FastAPI** (backend), **Gradio** (UI)
- **Sentence Transformers** (`all-MiniLM-L6-v2`) for embeddings
- **ChromaDB** (vector search, cosine distance)
- **SQLite + SQLAlchemy** (document metadata)
- **Ollama** (local LLM, default `qwen2.5:7b`)
- **PyMuPDF** (PDF text), **python-docx** (Word files)
- **pytest** (tests)

---

## 📂 Project Structure

```text
.
├── main.py                  # FastAPI app, lifespan startup, router wiring
├── gradio_ui.py             # Gradio front-end
├── requirements.txt
├── requirements-dev.txt     # pytest, httpx, numpy
├── pytest.ini
├── .env.example
├── assets/                  # README screenshots
├── samples/
│   └── company_faq.txt      # demo FAQ (also used by tests and evaluation)
├── core/
│   ├── config.py            # all settings, overridable via .env
│   ├── database.py          # SQLAlchemy engine and sessions
│   └── models.py            # Document table
├── routes/
│   └── documents.py         # /upload  /documents  /ask
├── services/
│   └── llm_service.py       # Ollama call
├── utils/
│   ├── faq_parser.py        # text extraction + Q&A parsing
│   ├── faq_prompt.py        # FAQ-restricted LLM prompt
│   ├── vector_store.py      # ChromaDB wrapper (doc_id, search, delete)
│   ├── embedding.py         # embedding model
│   ├── text_chunker.py      # fallback chunking (1000 / 300)
│   ├── text_cleaner.py
│   └── pdf_parser.py
├── tests/                   # 30 automated tests
└── eval/
    ├── golden_set.csv       # labelled questions for retrieval evaluation
    └── run_eval.py
```

---

## ⚙️ Installation

### 1. Clone the repository

```bash
git clone https://github.com/sanatmanas13/<new-repo-name>.git
cd <new-repo-name>
```

### 2. Create a virtual environment

```bash
python -m venv .venv
```

**Linux / macOS**

```bash
source .venv/bin/activate
```

**Windows**

```bash
.venv\Scripts\activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

The first run downloads the embedding model, so internet access is needed once.

### 4. Install and start Ollama

Download Ollama from https://ollama.com, then:

```bash
ollama pull qwen2.5:7b
ollama serve
```

To use a different model, set `OLLAMA_MODEL` in `.env` (see [Configuration](#-configuration)).

---

## ▶️ Running the Project

**Terminal 1 — backend** (from the repository root):

```bash
uvicorn main:app --reload
```

Backend: `http://127.0.0.1:8000`  ·  Interactive API docs: `http://127.0.0.1:8000/docs`

**Terminal 2 — interface:**

```bash
python gradio_ui.py
```

Interface: `http://127.0.0.1:7860`

---

## 🚀 Usage

1. Start the backend and the interface.
2. Upload `samples/company_faq.txt` (or your own FAQ).
3. Ask, for example: *"How many casual leaves do I get?"*
4. You get an answer plus the matched FAQ question, source file and match percentage.
5. Ask something the FAQ does not cover, such as *"Who won the world cup?"*. You get "I couldn't find this in the FAQ" and the LLM is never called.
6. Reload the page: uploaded documents are still listed, because they are persisted.
7. Open **Manage documents** to delete one; its file, record and vectors are all removed.

### Supported FAQ formats

The parser recognises:

```text
Q: How do I apply for leave?          Question lines:   "Q:", "Q1.", "Question 3:",
A: Log in to the HR portal ...                          a line ending in "?", "1. ...?",
                                                        or a "## ...?" heading
LEAVE POLICY                          Categories:       "## Heading", "Category: ...",
                                                        or an ALL-CAPS line
```

Word tables with a **Question | Answer** layout are supported too. Numbered steps inside an answer (`1. Open the portal`) are correctly kept as part of the answer.

**Known limitation:** in PDFs whose questions wrap onto two lines, parsing may fail. The file then falls back to generic chunking. For best results use `.docx` or `.txt`.

---

## 🔧 Configuration

Settings live in `core/config.py` and can be overridden with environment variables or a `.env` file (copy `.env.example`).

| Setting | Default | Meaning |
|---|---|---|
| `MAX_DISTANCE` | `0.6` | "Not in the FAQ" cutoff (cosine distance). The evaluation below suggests **`0.55`** for the sample FAQ. |
| `TOP_K` | `3` | FAQ entries sent to the LLM |
| `EMBED_WITH_ANSWER` | `false` | `false`: embed the question only. `true`: embed question + answer |
| `MIN_FAQ_ITEMS` | `2` | Q&A pairs needed before a file is treated as an FAQ |
| `MAX_UPLOAD_MB` | `10` | Upload size limit |
| `ALLOWED_EXTENSIONS` | `.pdf .docx .txt .md` | Accepted file types |
| `OLLAMA_MODEL` | `qwen2.5:7b` | Model used for answers |
| `CHROMA_PATH` | `./data/chroma` | Vector store location |
| `UPLOAD_DIRECTORY` | `./uploads` | Where uploaded files are kept |
| `DATABASE_URL` | `sqlite:///./knowledgehub.db` | Document metadata database |

---

## 🌐 API

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/upload` | Upload an FAQ document (multipart field `file`) |
| `GET` | `/documents` | List uploaded documents |
| `DELETE` | `/documents/{id}` | Delete a document completely |
| `POST` | `/ask` | `{"question": "...", "doc_ids": [1]}`; `doc_ids` is optional |
| `GET` | `/health` | Liveness check |

An answered `/ask` response contains `answer`, `matched_question`, `sources` (question, category, filename, score), `related_questions`. When nothing matches it returns `success: false`, a fixed "not found" message and optional `suggestions`.

---

## 🧪 Testing

```bash
pip install -r requirements-dev.txt
pytest
```

30 tests, running in about a second with no Ollama and no model download. They use a temporary database and vector store, a fake embedding model and a fake LLM, so your real data is never touched. They cover the FAQ parser, upload validation, duplicate handling, path-traversal protection, generic fallback, `.docx` input, answers, the "not found" path (the LLM is never called), searching a single document, LLM failure (HTTP 503), and complete deletion.

---

## 📊 Retrieval Evaluation

```bash
python eval/run_eval.py
```

The script parses `samples/company_faq.txt` (9 entries), embeds it in memory with the real embedding model, and scores `eval/golden_set.csv`: 27 paraphrased in-scope questions and 10 out-of-scope questions (including related-but-missing topics such as maternity leave and travel expenses).

**Results** (`all-MiniLM-L6-v2`, question-only embedding):

| Metric | Value |
|---|---|
| Hit@1 | **88.9%** |
| Hit@3 | **100%** |
| MRR | **0.938** |

**Effect of `MAX_DISTANCE`:**

| `MAX_DISTANCE` | Answered correctly | Wrong top entry | Valid question rejected | Off-topic rejected |
|---|---|---|---|---|
| 0.45 | 55.6% | 3.7% | 40.7% | 100% |
| **0.55** | **70.4%** | **11.1%** | **18.5%** | **100%** |
| 0.65 | 77.8% | 11.1% | 11.1% | 90% |
| 0.75 | 85.2% | 11.1% | 3.7% | 80% |
| 0.85 | 88.9% | 11.1% | 0% | 30% |

**Reading the results**

- The correct entry is always among the top 3, and usually first. The three Hit@1 misses are near-duplicate FAQs ("Can I work from home?" vs "What do I need to set up for remote work?").
- The threshold is a policy choice. I chose `0.55` because it rejected every off-topic question in this set. The cost is that about 18% of valid questions get "not found", which is acceptable for onboarding, since a wrong policy answer is worse than "ask HR".
- "Wrong top entry" does not necessarily mean a wrong final answer, because the LLM sees the top 3 entries. End-to-end answer correctness is not measured automatically.

**Caveats.** This is a small, self-written evaluation (9 FAQ entries, 37 questions) and measures retrieval only. It supports statements about this sample, not general accuracy. Re-run it, and tune `MAX_DISTANCE`, on your own FAQ.

---

## ⚠️ Limitations

- Small-scale evaluation; answer faithfulness is not scored automatically.
- No authentication or roles: anyone who can reach the API can upload and delete.
- Uploaded text is untrusted: a malicious document could contain instructions aimed at the LLM (prompt injection).
- Scanned PDFs are not supported (no OCR).
- SQLite and a local ChromaDB suit a single instance, not a multi-server deployment.
- Each question is independent; there is no conversation memory.

---

## 🔮 Future Improvements

- Feedback buttons (👍 / 👎) and a log of unanswered questions, so HR can see gaps in the FAQ
- Hybrid search (keyword + semantic) and a reranker for near-duplicate entries
- Role-based access (HR uploads, employees ask)
- Larger, independently written evaluation set and answer-faithfulness scoring
- Source citations with page numbers for PDFs
- Direct-answer mode when the match is very close (no LLM call)
- Docker, CI and database migrations (Alembic)
- OCR for scanned documents

---

## 👨‍💻 Author

**Sanat Manas**

GitHub: https://github.com/sanatmanas13
