"""Scan endpoints.

The rule this file exists to enforce: a record may exist without a verdict, but a verdict
may never exist without something that actually produced it. Every failure path therefore
leaves the verdict columns empty and says so in the response.
"""

import json
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from pydantic import ValidationError
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.scan import ScanRecord
from app.models.user import User
from app.schemas.scan import ClientAnalysisRequest, ScanOut
from app.services.analysis import analyze_specimen_image
from app.services.analysis.errors import AnalysisError, AnalysisNotConfigured
from app.services.analysis.provider import AnalysisOutcome
from app.services.auth_service import get_current_user, get_optional_user
from app.services.rate_limit import analysis_limiter
from app.services.uploads import (
    UploadRejected,
    media_type_for,
    persist,
    read_limited,
    validate_image,
)

router = APIRouter(prefix="/api/scans", tags=["scans"])

PENDING = "PENDING_ANALYSIS"
COMPLETED = "COMPLETED"
FAILED = "FAILED"


def _new_ref(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10].upper()}"


def _client_key(request: Request, user: User | None) -> str:
    """Budget per account where there is one, per address otherwise."""
    if user is not None:
        return f"user:{user.id}"
    host = request.client.host if request.client else "unknown"
    return f"ip:{host}"


def _rate_limited(retry_after: int) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail={
            "code": "RATE_LIMITED",
            "message": f"Too many analyses from this account. Try again in {retry_after} seconds.",
            "retryable": True,
            "retry_after": retry_after,
        },
        headers={"Retry-After": str(retry_after)},
    )


def _record_for(db: Session, scan_id: int, user: User) -> ScanRecord:
    """Fetch a record the caller is allowed to see.

    A record belonging to someone else reads as missing rather than forbidden, so ids
    cannot be probed for existence.
    """
    record = db.get(ScanRecord, scan_id)
    if record is None or (record.user_id != user.id and not user.is_staff):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No inspection record with that reference.",
        )
    return record


def _analysis_unavailable(record: ScanRecord, exc: AnalysisNotConfigured) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail={
            "code": exc.code,
            "analysis_status": PENDING,
            "message": exc.message,
            "scan_id": record.id,
            "scan_ref": record.scan_ref,
        },
    )


def _analysis_failed(record: ScanRecord, exc: AnalysisError) -> HTTPException:
    return HTTPException(
        status_code=exc.status_code,
        detail={
            "code": exc.code,
            "analysis_status": FAILED,
            "message": exc.message,
            "scan_id": record.id,
            "scan_ref": record.scan_ref,
        },
    )


def _store_outcome(record: ScanRecord, outcome: AnalysisOutcome) -> None:
    report = outcome.report
    record.classification = report.classification.value
    record.subject_name = report.subject_name
    record.verdict = report.verdict.value
    record.confidence_score = report.confidence_score
    record.executive_summary = report.executive_summary
    record.properties_json = json.dumps(
        [property_.model_dump(mode="json") for property_ in report.properties]
    )
    record.regulatory_alignment = report.regulatory_alignment
    record.protocol_action = report.protocol_action

    record.analysis_status = COMPLETED
    record.analysis_model = outcome.model_used
    record.analysis_latency_ms = outcome.latency_ms
    record.verdict_source = "server"
    record.analysis_error = None


def _run_analysis(db: Session, record: ScanRecord, payload: bytes, media_type: str) -> None:
    """Analyse the stored bytes and commit whatever came back.

    Raises an HTTPException carrying a machine-readable code; the record is committed
    first so the client still learns the reference it can quote later.
    """
    try:
        outcome = analyze_specimen_image(payload, media_type)
    except AnalysisNotConfigured as exc:
        db.commit()
        raise _analysis_unavailable(record, exc) from exc
    except AnalysisError as exc:
        record.analysis_status = FAILED
        record.analysis_error = exc.message
        db.commit()
        raise _analysis_failed(record, exc) from exc

    _store_outcome(record, outcome)
    db.commit()
    db.refresh(record)


@router.post("/analyze", response_model=ScanOut, status_code=status.HTTP_201_CREATED)
def analyze_upload(
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user),
):
    """Accept a photograph, store it, and hand it to the engine if one is configured."""
    # Bounded while streaming: a body over the cap is refused before it sits in memory.
    try:
        payload = read_limited(file.file)
    except UploadRejected as exc:
        raise HTTPException(exc.status_code, exc.detail) from exc

    try:
        validated = validate_image(payload)
    except UploadRejected as exc:
        raise HTTPException(exc.status_code, exc.detail) from exc

    # Checked after validation so a rejected file does not spend the budget, and before
    # the write so a throttled request leaves nothing on disk.
    wait = analysis_limiter.check(_client_key(request, user))
    if wait is not None:
        raise _rate_limited(wait)

    record = ScanRecord(
        scan_ref=_new_ref("REF"),
        user_id=user.id if user else None,
        image_filename=persist(validated),
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    # The stored and analysed bytes are the sanitised re-encode, not the upload.
    _run_analysis(db, record, validated.payload, validated.media_type)
    return ScanOut.from_record(record)


@router.get("/", response_model=list[ScanOut])
def list_scans(
    q: str | None = None,
    verdict: str | None = None,
    classification: str | None = None,
    analysis_status: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """The inspection register: a grower's own records, or the whole set for staff."""
    query = db.query(ScanRecord)
    if not user.is_staff:
        query = query.filter(ScanRecord.user_id == user.id)

    if q and q.strip():
        term = f"%{q.strip()}%"
        query = query.filter(
            or_(
                ScanRecord.scan_ref.ilike(term),
                ScanRecord.subject_name.ilike(term),
                ScanRecord.classification.ilike(term),
            )
        )
    if verdict:
        query = query.filter(ScanRecord.verdict == verdict)
    if classification:
        query = query.filter(ScanRecord.classification == classification)
    if analysis_status:
        query = query.filter(ScanRecord.analysis_status == analysis_status)

    records = query.order_by(ScanRecord.created_at.desc(), ScanRecord.id.desc()).all()
    return [ScanOut.from_record(record) for record in records]


@router.get("/engine/status")
def engine_status(db: Session = Depends(get_db)):
    """What the portal needs to know before it offers an analysis.

    Public on purpose: the uploader decides whether to show the browser fallback based on
    this, and a visitor should be able to see that the server engine is unconfigured
    before uploading.
    """
    awaiting = db.query(ScanRecord).filter(ScanRecord.analysis_status == PENDING).count()
    return {
        "configured": settings.ai_configured,
        "engine": settings.GEMINI_MODEL if settings.ai_configured else None,
        "records_awaiting_analysis": awaiting,
        "browser_fallback": {
            "enabled": settings.PUTER_AI_ENABLED,
            "model": settings.PUTER_AI_MODEL,
        },
    }


@router.get("/{scan_id}", response_model=ScanOut)
def get_scan(
    scan_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return ScanOut.from_record(_record_for(db, scan_id, user))


@router.post("/{scan_id}/reanalyze", response_model=ScanOut)
def reanalyze(
    scan_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Retry a record that was stored while no engine was available."""
    record = _record_for(db, scan_id, user)
    if record.analysis_status == COMPLETED or record.verdict:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This record already carries a verdict; re-analysis would overwrite evidence.",
        )
    if not record.image_filename:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This record has no stored photograph to analyse.",
        )

    path = settings.UPLOAD_DIR / record.image_filename
    if not path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="The stored photograph for this record is missing.",
        )

    wait = analysis_limiter.check(_client_key(request, user))
    if wait is not None:
        raise _rate_limited(wait)

    _run_analysis(db, record, Path(path).read_bytes(), media_type_for(record.image_filename))
    return ScanOut.from_record(record)


@router.post("/{scan_id}/client-analysis", response_model=ScanOut)
def store_client_analysis(
    scan_id: int,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Store a report a browser produced on the visitor's own model session.

    The report is validated against the same schema as a server verdict, and stamped as
    browser-supplied so the portal can never present it as laboratory evidence. The
    endpoint cannot verify the claim itself; it can only refuse malformed ones.
    """
    record = _record_for(db, scan_id, user)

    if not settings.PUTER_AI_ENABLED:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Browser analysis is disabled on this deployment.",
        )
    if record.analysis_status == COMPLETED or record.verdict:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This record already carries a verdict.",
        )

    try:
        report = ClientAnalysisRequest.model_validate(payload)
    except ValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail=_describe_validation_error(exc),
        ) from exc

    if not report.properties:
        raise HTTPException(
            status_code=422,
            detail="The report lists no inspected markers, so it cannot be accepted as an audit.",
        )

    record.classification = report.classification.value
    record.subject_name = report.subject_name
    record.verdict = report.verdict.value
    record.confidence_score = report.confidence_score
    record.executive_summary = report.executive_summary
    record.properties_json = json.dumps(
        [property_.model_dump(mode="json") for property_ in report.properties]
    )
    record.regulatory_alignment = report.regulatory_alignment
    record.protocol_action = report.protocol_action

    record.analysis_status = COMPLETED
    record.analysis_model = f"puter.js:{report.provider_model}"[:100]
    record.analysis_latency_ms = report.latency_ms
    record.verdict_source = "browser"
    record.analysis_error = None

    db.commit()
    db.refresh(record)
    return ScanOut.from_record(record)


@router.delete("/{scan_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_scan(
    scan_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    record = _record_for(db, scan_id, user)
    if record.image_filename:
        (settings.UPLOAD_DIR / record.image_filename).unlink(missing_ok=True)
    db.delete(record)
    db.commit()


def _describe_validation_error(exc: ValidationError) -> str:
    """FastAPI would answer with a list of objects; the portal shows one sentence."""
    parts = []
    for error in exc.errors()[:4]:
        field = ".".join(str(part) for part in error["loc"] if part != "body")
        parts.append(f"{field}: {error['msg']}" if field else error["msg"])
    return "; ".join(parts) or "The report does not match the audit schema."
