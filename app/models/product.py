from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, utcnow


class OfficialProduct(Base):
    """A reference entry for an input that is allowed to be sold.

    This is what a photographed sack is compared against: the notified price, the
    subsidy it carries and the security marks the genuine article is supposed to show.
    """

    __tablename__ = "official_products"

    id: Mapped[int] = mapped_column(primary_key=True)
    brand_name: Mapped[str] = mapped_column(String(255), index=True)
    category: Mapped[str] = mapped_column(String(100), index=True)
    manufacturer: Mapped[str] = mapped_column(String(255))
    bag_size: Mapped[str] = mapped_column(String(50))

    official_mrp_pkr: Mapped[int] = mapped_column(Integer)
    subsidy_amount_pkr: Mapped[int] = mapped_column(Integer, default=0)

    psqca_license_no: Mapped[str] = mapped_column(String(100))
    security_features: Mapped[str] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
