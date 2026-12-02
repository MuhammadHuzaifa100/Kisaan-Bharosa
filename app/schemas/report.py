from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field, field_serializer


class FraudReportCreate(BaseModel):
    dealer_name: str = Field(min_length=2, max_length=255)
    dealer_location: str = Field(min_length=2, max_length=255)
    product_name: str = Field(min_length=2, max_length=255)
    suspected_batch: str | None = Field(default=None, max_length=100)
    price_charged_pkr: int | None = Field(default=None, ge=0, le=10_000_000)
    evidence_notes: str = Field(min_length=10, max_length=4000)


class FraudReportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    report_ref: str
    dealer_name: str
    dealer_location: str
    product_name: str
    suspected_batch: str | None = None
    price_charged_pkr: int | None = None
    evidence_notes: str
    status: str
    created_at: datetime

    @field_serializer("created_at")
    def _serialize_created_at(self, value: datetime) -> str:
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()


class ReportStatusUpdate(BaseModel):
    status: str = Field(min_length=1, max_length=30)
