"""Fraud complaint endpoints.

Filing is open, including to signed-out visitors. Reading the register and moving a case
along are not: a complaint names a dealer, so the queue is staff-only and a grower sees
only the filings they made themselves.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.fraud_report import FraudReport
from app.models.user import User
from app.schemas.report import FraudReportCreate, FraudReportOut, ReportStatusUpdate
from app.services.auth_service import get_current_user, get_optional_user, require_staff
from app.services.rate_limit import complaint_limiter

router = APIRouter(prefix="/api/reports", tags=["reports"])

PENDING_REVIEW = "PENDING_REVIEW"
VALID_STATUSES = (PENDING_REVIEW, "INVESTIGATION_OPENED", "ACTION_TAKEN", "RESOLVED")


def _new_ref() -> str:
    return f"FRD-{uuid.uuid4().hex[:10].upper()}"


@router.post("/", response_model=FraudReportOut, status_code=status.HTTP_201_CREATED)
def file_report(
    payload: FraudReportCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user),
):
    key = (
        f"user:{user.id}" if user else f"ip:{request.client.host if request.client else 'unknown'}"
    )
    wait = complaint_limiter.check(key)
    if wait is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "code": "RATE_LIMITED",
                "message": f"Too many complaints from this address. Try again in {wait} seconds.",
                "retryable": True,
                "retry_after": wait,
            },
            headers={"Retry-After": str(wait)},
        )

    report = FraudReport(
        report_ref=_new_ref(),
        user_id=user.id if user else None,
        status=PENDING_REVIEW,
        **payload.model_dump(),
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return report


@router.get("/", response_model=list[FraudReportOut])
def list_reports(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    query = db.query(FraudReport)
    if not user.is_staff:
        query = query.filter(FraudReport.user_id == user.id)
    return query.order_by(FraudReport.created_at.desc(), FraudReport.id.desc()).all()


@router.patch("/{report_id}/status", response_model=FraudReportOut)
def update_status(
    report_id: int,
    payload: ReportStatusUpdate,
    db: Session = Depends(get_db),
    staff: User = Depends(require_staff),
):
    report = db.get(FraudReport, report_id)
    if report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No complaint with that reference.",
        )

    new_status = payload.status.strip().upper()
    if new_status not in VALID_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported case status. Expected one of: {', '.join(VALID_STATUSES)}.",
        )

    report.status = new_status
    db.commit()
    db.refresh(report)
    return report
