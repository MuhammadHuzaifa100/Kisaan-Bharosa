"""The audit schema shared by both analysis paths.

The server engine and the browser model are held to the same shape, so a report written
in a browser passes through exactly the same validation as one written server-side.
"""

import json
from datetime import datetime, timezone
from enum import StrEnum

from pydantic import BaseModel, Field, field_serializer

from app.models.scan import ScanRecord


class Classification(StrEnum):
    PACKAGE = "Agricultural Input Package"
    SPECIMEN = "Crop Specimen"
    UNIDENTIFIED = "Unidentified Sample"


class Verdict(StrEnum):
    AUTHENTIC = "VERIFIED AUTHENTIC"
    COUNTERFEIT = "COUNTERFEIT SUSPECTED"
    HEALTHY = "HEALTHY SPECIMEN"
    DISEASE = "DISEASE DETECTED"
    INCONCLUSIVE = "INCONCLUSIVE"


class MarkerStatus(StrEnum):
    PASSED = "PASSED"
    FLAGGED = "FLAGGED"
    INCONCLUSIVE = "INCONCLUSIVE"


class TechnicalProperty(BaseModel):
    property_name: str = Field(min_length=1, max_length=120)
    status: MarkerStatus
    observed_value: str = Field(min_length=1, max_length=500)
    benchmark_standard: str = Field(min_length=1, max_length=500)


class DiagnosticReport(BaseModel):
    classification: Classification
    subject_name: str = Field(min_length=1, max_length=255)
    verdict: Verdict
    confidence_score: int = Field(ge=0, le=100)
    executive_summary: str = Field(min_length=1, max_length=2000)
    properties: list[TechnicalProperty]
    regulatory_alignment: str = Field(min_length=1, max_length=1000)
    protocol_action: str = Field(min_length=1, max_length=1000)


class ClientAnalysisRequest(DiagnosticReport):
    """A report produced in the visitor's browser, plus the provenance it claims."""

    provider_model: str = Field(default="unknown", max_length=100)
    latency_ms: int | None = Field(default=None, ge=0)


class ScanOut(BaseModel):
    id: int
    scan_ref: str
    classification: str | None = None
    subject_name: str | None = None
    verdict: str | None = None
    confidence_score: int | None = None
    executive_summary: str | None = None
    properties: list[TechnicalProperty] = Field(default_factory=list)
    regulatory_alignment: str | None = None
    protocol_action: str | None = None
    image_url: str | None = None
    analysis_status: str
    analysis_model: str | None = None
    analysis_error: str | None = None
    verdict_source: str | None = None
    analysis_latency_ms: int | None = None
    created_at: datetime

    @field_serializer("created_at")
    def _serialize_created_at(self, value: datetime) -> str:
        # SQLite hands back naive datetimes. Without an offset the browser reads them as
        # local time, which shifts every timestamp in the register.
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()

    @classmethod
    def from_record(cls, record: ScanRecord) -> "ScanOut":
        properties: list[TechnicalProperty] = []
        if record.properties_json:
            try:
                properties = [
                    TechnicalProperty(**item) for item in json.loads(record.properties_json)
                ]
            except (ValueError, TypeError):
                # A stored report that no longer parses is a data problem, not a reason
                # to fail the whole listing for the grower.
                properties = []

        return cls(
            id=record.id,
            scan_ref=record.scan_ref,
            classification=record.classification,
            subject_name=record.subject_name,
            verdict=record.verdict,
            confidence_score=record.confidence_score,
            executive_summary=record.executive_summary,
            properties=properties,
            regulatory_alignment=record.regulatory_alignment,
            protocol_action=record.protocol_action,
            image_url=(
                f"/static/uploads/{record.image_filename}" if record.image_filename else None
            ),
            analysis_status=record.analysis_status,
            analysis_model=record.analysis_model,
            analysis_error=record.analysis_error,
            verdict_source=record.verdict_source,
            analysis_latency_ms=record.analysis_latency_ms,
            created_at=record.created_at,
        )
