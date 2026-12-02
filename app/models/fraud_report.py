from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, utcnow


class FraudReport(Base):
    """A complaint filed against a dealer.

    Filing is open to signed-out visitors: a grower standing in a market with a suspect
    sack should not have to create an account first. Reading the register is restricted
    in the router.
    """

    __tablename__ = "fraud_reports"

    id: Mapped[int] = mapped_column(primary_key=True)
    report_ref: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), default=None)

    dealer_name: Mapped[str] = mapped_column(String(255))
    dealer_location: Mapped[str] = mapped_column(String(255))
    product_name: Mapped[str] = mapped_column(String(255))
    suspected_batch: Mapped[str | None] = mapped_column(String(100), default=None)
    price_charged_pkr: Mapped[int | None] = mapped_column(Integer, default=None)
    evidence_notes: Mapped[str] = mapped_column(Text)

    status: Mapped[str] = mapped_column(String(30), default="PENDING_REVIEW")

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow, nullable=False
    )
