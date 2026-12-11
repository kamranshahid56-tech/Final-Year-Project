from datetime import datetime
from typing import Any, Optional, Union
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class PropertyBase(BaseModel):
    source: str = Field(..., description="Listing source platform, currently zameen")
    portal_id: str = Field(..., description="Unique ID from the source platform")
    listing_type: Optional[str] = Field(None, pattern="^(sale|rent)$")
    property_type: Optional[str] = Field(None, pattern="^(Homes|Plots|Commercial)$")
    subtype: Optional[str] = None
    title: Optional[str] = None
    current_price: Optional[float] = None
    price_raw: Optional[str] = None
    area_size: Optional[float] = None
    area_unit: Optional[str] = None
    area_sqft: Optional[float] = None
    beds: Optional[int] = None
    baths: Optional[int] = None
    city: Optional[str] = None
    area_name: Optional[str] = None
    full_location: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    coords_valid: bool = False
    contact_name: Optional[str] = None
    contact_phone: Optional[str] = None
    images: Optional[Union[list[str], list[dict[str, Any]]]] = None
    listing_url: Optional[str] = None
    currency: Optional[str] = "PKR"


class PropertyCreate(PropertyBase):
    """Schema for creating a property."""


class PropertyUpdate(BaseModel):
    """Schema for updating a property (all fields optional)."""

    listing_type: Optional[str] = Field(None, pattern="^(sale|rent)$")
    property_type: Optional[str] = Field(None, pattern="^(Homes|Plots|Commercial)$")
    subtype: Optional[str] = None
    title: Optional[str] = None
    current_price: Optional[float] = None
    price_raw: Optional[str] = None
    area_size: Optional[float] = None
    area_unit: Optional[str] = None
    area_sqft: Optional[float] = None
    beds: Optional[int] = None
    baths: Optional[int] = None
    city: Optional[str] = None
    area_name: Optional[str] = None
    full_location: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    coords_valid: Optional[bool] = None
    contact_name: Optional[str] = None
    contact_phone: Optional[str] = None
    images: Optional[Union[list[str], list[dict[str, Any]]]] = None
    listing_url: Optional[str] = None
    currency: Optional[str] = None


class PropertyResponse(PropertyBase):
    """Schema for property responses."""

    our_id: UUID
    created_at: datetime
    updated_at: datetime
    last_price_change_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class PropertyListResponse(BaseModel):
    """Schema for paginated property results."""

    items: list[PropertyResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class PropertyFilterParams(BaseModel):
    """Schema for property filter parameters."""

    source: Optional[str] = None
    property_type: Optional[str] = None
    subtype: Optional[str] = None
    listing_type: Optional[str] = None
    min_price: Optional[float] = None
    max_price: Optional[float] = None
    currency: Optional[str] = None
    beds: Optional[int] = None
    baths: Optional[int] = None
    city: Optional[str] = None
    area_name: Optional[str] = None
    min_area_size: Optional[float] = None
    max_area_size: Optional[float] = None
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
