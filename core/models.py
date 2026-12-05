"""
ORM models. Importing this module registers the tables on `Base`, which is
what lets `create_tables()` actually create them.
"""

from datetime import datetime, timezone

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from core.database import Base


class Document(Base):
    """One uploaded FAQ file. Its vectors in Chroma carry this row's id as `doc_id`."""

    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    original_name: Mapped[str] = mapped_column(String(255))
    # File is saved on disk under a random name, never the user's filename.
    stored_name: Mapped[str] = mapped_column(String(255), unique=True)
    # SHA-256 of the file bytes, used to reject duplicate uploads.
    file_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    file_type: Mapped[str] = mapped_column(String(10))
    # "faq" = parsed into Q&A pairs, "generic" = fell back to plain chunking.
    parse_mode: Mapped[str] = mapped_column(String(10))
    chunk_count: Mapped[int] = mapped_column(default=0)
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
