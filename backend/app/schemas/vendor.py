"""
Pydantic schemas for Vendor Management Module.
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class VendorCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=255)
    gstin: str | None = Field(default=None, max_length=20)
    pan: str | None = Field(default=None, max_length=20)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)
    address: str | None = Field(default=None, max_length=500)
    erp_vendor_code: str | None = Field(default=None, max_length=100)


class VendorUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=255)
    gstin: str | None = Field(default=None, max_length=20)
    pan: str | None = Field(default=None, max_length=20)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)
    address: str | None = Field(default=None, max_length=500)
    erp_vendor_code: str | None = Field(default=None, max_length=100)
    risk_tier: Literal["low", "medium", "high"] | None = None


class VendorResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    organization_id: int
    name: str
    normalized_name: str
    gstin: str | None = None
    pan: str | None = None
    email: str | None = None
    phone: str | None = None
    address: str | None = None
    erp_vendor_code: str | None = None
    is_verified: bool
    risk_tier: str
    created_at: datetime
    updated_at: datetime


class PaginatedVendorsResponse(BaseModel):
    items: list[VendorResponse]
    total: int
    page: int
    page_size: int
