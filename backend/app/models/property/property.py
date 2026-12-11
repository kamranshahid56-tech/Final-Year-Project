import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Index,
    Integer,
    Numeric,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.sql import func

from app.core.database.database import Base


class Property(Base):
    __tablename__ = "properties"
    __table_args__ = (
        CheckConstraint(
            "listing_type IS NULL OR listing_type IN ('sale', 'rent')",
            name="properties_listing_type_check",
        ),
        CheckConstraint(
            "property_type IS NULL OR property_type IN ('Homes', 'Plots', 'Commercial')",
            name="properties_property_type_check",
        ),
        CheckConstraint(
            "NOT coords_valid OR (latitude IS NOT NULL AND longitude IS NOT NULL "
            "AND latitude BETWEEN 23 AND 37.5 AND longitude BETWEEN 60 AND 77.5)",
            name="properties_coords_valid_check",
        ),
        Index("ux_properties_source_portal_id", "source", "portal_id", unique=True),
        Index("idx_properties_updated_at", "updated_at", postgresql_ops={"updated_at": "DESC"}),
        Index("idx_properties_listing_type", "listing_type"),
        Index("idx_properties_source", "source"),
        Index("idx_properties_property_type", "property_type"),
        Index("idx_properties_city", "city"),
        Index("idx_properties_current_price", "current_price"),
        Index("idx_properties_beds", "beds"),
        Index("idx_properties_baths", "baths"),
        Index("idx_properties_coords", "latitude", "longitude"),
        {"schema": "public"},
    )

    our_id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=func.gen_random_uuid(),
    )
    source = Column(Text, nullable=False)
    portal_id = Column(Text, nullable=False)
    listing_type = Column(Text, nullable=True)
    property_type = Column(Text, nullable=True)
    subtype = Column(Text, nullable=True)
    title = Column(Text, nullable=True)
    current_price = Column(Numeric, nullable=True)
    price_raw = Column(Text, nullable=True)
    area_size = Column(Numeric, nullable=True)
    area_unit = Column(Text, nullable=True)
    area_sqft = Column(Numeric, nullable=True)
    beds = Column(Integer, nullable=True)
    baths = Column(Integer, nullable=True)
    city = Column(Text, nullable=True)
    area_name = Column(Text, nullable=True)
    full_location = Column(Text, nullable=True)
    latitude = Column(Numeric, nullable=True)
    longitude = Column(Numeric, nullable=True)
    coords_valid = Column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    contact_name = Column(Text, nullable=True)
    contact_phone = Column(Text, nullable=True)
    images = Column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    listing_url = Column(Text, nullable=True)
    currency = Column(Text, nullable=False, default="PKR", server_default="PKR")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
    last_price_change_at = Column(DateTime(timezone=True), nullable=True)

    def __repr__(self):
        return f"<Property(our_id={self.our_id}, title={self.title}, source={self.source})>"
