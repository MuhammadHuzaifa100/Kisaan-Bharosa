from pydantic import BaseModel, ConfigDict


class OfficialProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    brand_name: str
    category: str
    manufacturer: str
    bag_size: str
    official_mrp_pkr: int
    subsidy_amount_pkr: int
    psqca_license_no: str
    security_features: str
