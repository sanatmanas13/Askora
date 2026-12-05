"""
Centralized application configuration.

Every module imports `settings` from here instead of hardcoding paths,
model names or thresholds. Values can be overridden from a `.env` file.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # --- General app settings ---
    app_name: str = "KnowledgeHub AI"
    debug: bool = True

    # --- CORS ---
    cors_allowed_origins: list[str] = ["http://localhost:5173", "http://localhost:3000"]

    # --- Database (document metadata: name, hash, chunk count, ...) ---
    database_url: str = "sqlite:///./knowledgehub.db"

    # --- Uploads ---
    upload_directory: str = "./uploads"
    allowed_extensions: list[str] = [".pdf", ".docx", ".txt", ".md"]
    max_upload_mb: int = 10

    # --- Embeddings + vector store (ChromaDB) ---
    embedding_model_name: str = "all-MiniLM-L6-v2"
    chroma_path: str = "./data/chroma"
    chroma_collection: str = "faq_entries"

    # --- FAQ retrieval ---
    # Number of FAQ entries sent to the LLM.
    top_k: int = 3
    # Cosine distance: 0 = identical, 2 = opposite. Entries further away than
    # this are treated as "not in the FAQ". Tune it on your own sample FAQ.
    max_distance: float = 0.6
    # False: embed only the FAQ question (best for question-like queries).
    # True: embed question + answer (better when users search by answer keywords).
    embed_with_answer: bool = False
    # Minimum number of Q&A pairs needed to treat a file as a structured FAQ.
    # Below this we fall back to generic chunking.
    min_faq_items: int = 2

    # --- LLM / Ollama ---
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")


settings = Settings()