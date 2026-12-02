"""ORM models.

Imported as a group so that Base.metadata knows about every table before create_all runs.
"""

from app.models.fraud_report import FraudReport
from app.models.product import OfficialProduct
from app.models.scan import ScanRecord
from app.models.user import User

__all__ = ["FraudReport", "OfficialProduct", "ScanRecord", "User"]
