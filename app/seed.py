"""Reference data loaded once into an empty database.

The figures below are illustrative sample data compiled for the hackathon build, not the
gazette notifications. A real deployment would import the current list from the regulator;
nothing here should be quoted to a grower as an official price.
"""

import logging

from sqlalchemy.orm import Session

from app.models.product import OfficialProduct

logger = logging.getLogger(__name__)

SAMPLES = [
    {
        "brand_name": "Sona Urea (Prilled)",
        "category": "Urea Fertilizer",
        "manufacturer": "Fauji Fertilizer Company Ltd.",
        "bag_size": "50 kg bag",
        "official_mrp_pkr": 4650,
        "subsidy_amount_pkr": 500,
        "psqca_license_no": "PSQCA/CM/L-0892",
        "security_features": (
            "Reflective multi-angle hologram stitch line, micro-dot batch coding, "
            "high-density polyethylene moisture seal"
        ),
    },
    {
        "brand_name": "Engro Urea (Granular)",
        "category": "Urea Fertilizer",
        "manufacturer": "Engro Fertilizers Limited",
        "bag_size": "50 kg bag",
        "official_mrp_pkr": 4650,
        "subsidy_amount_pkr": 500,
        "psqca_license_no": "PSQCA/CM/L-0411",
        "security_features": (
            "Tamper-evident thermal colour-shift monogram, continuous inkjet date stamp, "
            "UV luminescent fibre weave"
        ),
    },
    {
        "brand_name": "Sona DAP (Di-Ammonium Phosphate)",
        "category": "Phosphate Fertilizer",
        "manufacturer": "FFC - Jordan Fertilizer JV",
        "bag_size": "50 kg bag",
        "official_mrp_pkr": 12800,
        "subsidy_amount_pkr": 1000,
        "psqca_license_no": "PSQCA/CM/L-1104",
        "security_features": (
            "Embossed batch verification QR-matrix, anti-counterfeit woven thread, "
            "registered subsidy stamp"
        ),
    },
    {
        "brand_name": "Sarsabz CAN (Calcium Ammonium Nitrate)",
        "category": "Nitrogen Fertilizer",
        "manufacturer": "Fatima Fertilizer Company",
        "bag_size": "50 kg bag",
        "official_mrp_pkr": 4100,
        "subsidy_amount_pkr": 350,
        "psqca_license_no": "PSQCA/CM/L-0789",
        "security_features": (
            "Registered green-stripe security band, laser-etched manufacturer lot sequence"
        ),
    },
    {
        "brand_name": "Akbar-2019 Certified Wheat Seed",
        "category": "Certified Seed",
        "manufacturer": "Punjab Seed Corporation",
        "bag_size": "50 kg bag",
        "official_mrp_pkr": 5200,
        "subsidy_amount_pkr": 1200,
        "psqca_license_no": "FSC&RD-PK-WHT-2019",
        "security_features": (
            "Blue certified seed tag with embossed FSC&RD seal, barcode batch tracking, "
            "heat-sealed bag mouth"
        ),
    },
    {
        "brand_name": "CKC-05 BT Cotton Certified Seed",
        "category": "Certified Seed",
        "manufacturer": "Central Cotton Research Institute",
        "bag_size": "20 kg bag",
        "official_mrp_pkr": 6800,
        "subsidy_amount_pkr": 800,
        "psqca_license_no": "NBC-GOP-COT-05",
        "security_features": (
            "Pink hybrid tag with biosafety clearance hologram and serial register"
        ),
    },
]


def seed_reference_data(db: Session) -> int:
    """Insert the sample registry if the table is empty. Returns the number added."""
    if db.query(OfficialProduct).count():
        return 0

    db.add_all([OfficialProduct(**row) for row in SAMPLES])
    db.commit()
    logger.info("Seeded %s reference products", len(SAMPLES))
    return len(SAMPLES)
