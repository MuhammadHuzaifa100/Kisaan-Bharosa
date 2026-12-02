"""Aggregate counters for the dashboard.

Public because the headline numbers are the portal's argument to a visitor who has not
signed in yet. Nothing here identifies a grower or a dealer.
"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.fraud_report import FraudReport
from app.models.scan import ScanRecord
from app.schemas.scan import Verdict

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


def _count(db: Session, verdict: Verdict) -> int:
    return (
        db.query(ScanRecord)
        .filter(ScanRecord.analysis_status == "COMPLETED", ScanRecord.verdict == verdict.value)
        .count()
    )


@router.get("/summary")
def summary(db: Session = Depends(get_db)):
    total_scans = db.query(ScanRecord).count()
    completed = (
        db.query(ScanRecord).filter(ScanRecord.analysis_status == "COMPLETED").count()
    )
    authentic = _count(db, Verdict.AUTHENTIC)

    return {
        "total_scans": total_scans,
        "completed_scans": completed,
        "pending_scans": total_scans - completed,
        "authentic_count": authentic,
        "counterfeit_count": _count(db, Verdict.COUNTERFEIT),
        "disease_count": _count(db, Verdict.DISEASE),
        "inconclusive_count": _count(db, Verdict.INCONCLUSIVE),
        "total_reports": db.query(FraudReport).count(),
        # Share of analysed records that came back authentic. Undecided records are left
        # out of the denominator; counting them would read as a fraud rate.
        "authenticity_rate": round(authentic / completed * 100, 1) if completed else 0.0,
    }
