"""Aggregate counters for the dashboard.

Public because the headline numbers are the portal's argument to a visitor who has not
signed in yet. Nothing here identifies a grower or a dealer.

Only verdicts the server engine produced are counted. A verdict a browser posted is a
claim by the visitor's own model session, so counting it would let anyone drive the
public numbers up or down by uploading and posting a report. Those records are counted
separately, under a name that says what they are.
"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Query, Session

from app.database import get_db
from app.models.fraud_report import FraudReport
from app.models.scan import ScanRecord
from app.schemas.scan import Verdict

router = APIRouter(prefix="/api/analytics", tags=["analytics"])

SERVER_VERDICT = "server"


def _server_verdicts(db: Session) -> Query:
    return db.query(ScanRecord).filter(
        ScanRecord.analysis_status == "COMPLETED",
        ScanRecord.verdict_source == SERVER_VERDICT,
    )


def _count(db: Session, verdict: Verdict) -> int:
    return _server_verdicts(db).filter(ScanRecord.verdict == verdict.value).count()


@router.get("/summary")
def summary(db: Session = Depends(get_db)):
    total_scans = db.query(ScanRecord).count()
    completed = _server_verdicts(db).count()
    authentic = _count(db, Verdict.AUTHENTIC)
    browser_supplied = (
        db.query(ScanRecord)
        .filter(
            ScanRecord.analysis_status == "COMPLETED",
            ScanRecord.verdict_source != SERVER_VERDICT,
        )
        .count()
    )

    return {
        "total_scans": total_scans,
        "completed_scans": completed,
        # A record with a verdict from either path is not pending; counting only server
        # verdicts here would read every browser-analyzed record as still waiting.
        "pending_scans": db.query(ScanRecord).filter(ScanRecord.verdict.is_(None)).count(),
        "authentic_count": authentic,
        "counterfeit_count": _count(db, Verdict.COUNTERFEIT),
        "disease_count": _count(db, Verdict.DISEASE),
        "inconclusive_count": _count(db, Verdict.INCONCLUSIVE),
        "browser_supplied_scans": browser_supplied,
        "total_reports": db.query(FraudReport).count(),
        # Share of server-analysed records that came back without a red flag. Undecided
        # records are left out of the denominator; counting them would read as a fraud
        # rate, and browser-posted records are excluded for the reason above.
        "authenticity_rate": round(authentic / completed * 100, 1) if completed else 0.0,
    }
