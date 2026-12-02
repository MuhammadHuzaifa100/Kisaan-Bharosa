from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, utcnow


class ScanRecord(Base):
    """One submitted photograph and, if an engine managed to read it, its audit.

    The verdict fields are nullable on purpose. A photograph can be accepted and stored
    while no engine is reachable, and a missing verdict has to stay missing rather than
    decay into a guess.
    """

    __tablename__ = "scan_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    scan_ref: Mapped[str] = mapped_column(String(50), unique=True, index=True)

    # Anonymous submissions are allowed, so this is nullable.
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), default=None)

    classification: Mapped[str | None] = mapped_column(String(100), default=None)
    subject_name: Mapped[str | None] = mapped_column(String(255), default=None)
    verdict: Mapped[str | None] = mapped_column(String(100), default=None)
    confidence_score: Mapped[int | None] = mapped_column(Integer, default=None)
    executive_summary: Mapped[str | None] = mapped_column(Text, default=None)
    properties_json: Mapped[str | None] = mapped_column(Text, default=None)
    regulatory_alignment: Mapped[str | None] = mapped_column(Text, default=None)
    protocol_action: Mapped[str | None] = mapped_column(Text, default=None)

    image_filename: Mapped[str | None] = mapped_column(String(255), default=None)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    analysis_status: Mapped[str] = mapped_column(
        String(30), default="PENDING_ANALYSIS", nullable=False
    )
    analysis_model: Mapped[str | None] = mapped_column(String(100), default=None)
    analysis_error: Mapped[str | None] = mapped_column(Text, default=None)
    # "server" for the configured engine, "browser" for a Puter.js verdict.
    verdict_source: Mapped[str | None] = mapped_column(String(20), default=None)
    analysis_latency_ms: Mapped[int | None] = mapped_column(Integer, default=None)
