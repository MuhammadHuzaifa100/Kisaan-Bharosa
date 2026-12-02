from datetime import datetime

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, utcnow


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(255))

    # "farmer" for everyone who signs up; "inspector" and "admin" are provisioned.
    role: Mapped[str] = mapped_column(String(50), default="farmer")
    organization: Mapped[str | None] = mapped_column(String(255), default=None)
    district: Mapped[str | None] = mapped_column(String(100), default=None)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    @property
    def is_staff(self) -> bool:
        return self.role in {"inspector", "admin"}
