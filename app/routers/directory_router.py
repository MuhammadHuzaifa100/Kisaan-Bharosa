"""The public price and certification directory.

Read-only and unauthenticated: this is the part a grower checks while standing in front of
a dealer, so it has to work before signing in.
"""

from fastapi import APIRouter, Depends
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.product import OfficialProduct
from app.schemas.product import OfficialProductOut

router = APIRouter(prefix="/api/directory", tags=["directory"])


@router.get("/products", response_model=list[OfficialProductOut])
def list_products(
    category: str | None = None,
    q: str | None = None,
    db: Session = Depends(get_db),
):
    query = db.query(OfficialProduct)

    if category and category.strip():
        query = query.filter(OfficialProduct.category.ilike(f"%{category.strip()}%"))
    if q and q.strip():
        term = f"%{q.strip()}%"
        query = query.filter(
            or_(
                OfficialProduct.brand_name.ilike(term),
                OfficialProduct.manufacturer.ilike(term),
                OfficialProduct.category.ilike(term),
            )
        )

    return query.order_by(OfficialProduct.category, OfficialProduct.brand_name).all()


@router.get("/categories", response_model=list[str])
def list_categories(db: Session = Depends(get_db)):
    """Driven by the registry itself, so a new category needs no template change."""
    rows = (
        db.query(OfficialProduct.category)
        .distinct()
        .order_by(OfficialProduct.category)
        .all()
    )
    return [row[0] for row in rows]
