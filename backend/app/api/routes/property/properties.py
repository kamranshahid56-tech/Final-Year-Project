from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from sqlalchemy import and_, func, or_
from typing import Optional
from decimal import Decimal
from uuid import UUID

from app.api.deps import AuthenticatedUser, get_admin_user, get_database
from app.models.property.property import Property
from app.schemas.property import (
    PropertyCreate,
    PropertyUpdate,
    PropertyResponse,
    PropertyListResponse,
    PropertyFilterParams,
)
from app.core.cache.cache import (
    get_cache_key,
    get_from_cache,
    set_cache,
    delete_cache_pattern,
)
from app.services.recommendation import recommendation_service

router = APIRouter(prefix="/properties", tags=["properties"])


def _coordinates_are_valid(
    latitude: Optional[float | Decimal],
    longitude: Optional[float | Decimal],
) -> bool:
    try:
        latitude_value = float(latitude)
        longitude_value = float(longitude)
    except (TypeError, ValueError):
        return False
    return (
        23 <= latitude_value <= 37.5
        and 60 <= longitude_value <= 77.5
    )


@router.get("", response_model=PropertyListResponse)
def list_properties(
    source: Optional[str] = Query(None, description="Filter by source: graana, lamudi, zameen"),
    property_type: Optional[str] = Query(None, description="Filter by property type"),
    subtype: Optional[str] = Query(None, description="Filter by property subtype"),
    city: Optional[str] = Query(None),
    prop_type: Optional[str] = Query(None, deprecated=True),
    prop_subtype: Optional[str] = Query(None, deprecated=True),
    listing_type: Optional[str] = Query(None, description="Filter by listing type: rent or sale"),
    min_price: Optional[float] = Query(None, ge=0),
    max_price: Optional[float] = Query(None, ge=0),
    currency: Optional[str] = Query(None),
    beds: Optional[int] = Query(None, ge=0),
    baths: Optional[int] = Query(None, ge=0),
    area_name: Optional[str] = Query(None),
    min_area_size: Optional[float] = Query(None, ge=0),
    max_area_size: Optional[float] = Query(None, ge=0),
    page: int = Query(1, ge=1
                      ),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_database),
):
    """
    List properties with optional filters and pagination.
    Cached for 5 minutes.
    """
    property_type = property_type or prop_type
    subtype = subtype or prop_subtype

    cache_key = get_cache_key(
        "properties:list",
        source=source,
        property_type=property_type,
        subtype=subtype,
        city=city,
        listing_type=listing_type,
        min_price=min_price,
        max_price=max_price,
        currency=currency,
        beds=beds,
        baths=baths,
        area_name=area_name,
        min_area_size=min_area_size,
        max_area_size=max_area_size,
        page=page,
        page_size=page_size,
    )
    
    # Try to get from cache
    cached_result = get_from_cache(cache_key)
    if cached_result:
        return PropertyListResponse(**cached_result)
    
    query = db.query(Property)
    
    # Apply filters
    if source:
        query = query.filter(Property.source == source)
    if property_type:
        normalized_property_type = property_type.strip().lower()
        equivalents = {
            "commercial": ["commercial"],
            "homes": ["homes", "residential"],
            "residential": ["residential", "homes"],
            "plot": ["plot", "plots"],
            "plots": ["plot", "plots"],
        }
        match_values = equivalents.get(
            normalized_property_type, [normalized_property_type]
        )
        query = query.filter(func.lower(Property.property_type).in_(match_values))
    if subtype:
        query = query.filter(Property.subtype == subtype)
    if city:
        query = query.filter(Property.city.ilike(f"%{city}%"))
    if listing_type:
        query = query.filter(func.lower(Property.listing_type) == listing_type.strip().lower())
    if min_price is not None:
        query = query.filter(Property.current_price >= min_price)
    if max_price is not None:
        query = query.filter(Property.current_price <= max_price)
    if currency:
        query = query.filter(Property.currency == currency)
    if beds is not None:
        query = query.filter(Property.beds == beds)
    if baths is not None:
        query = query.filter(Property.baths == baths)
    if area_name:
        location_pattern = f"%{area_name}%"
        query = query.filter(
            or_(
                Property.area_name.ilike(location_pattern),
                Property.full_location.ilike(location_pattern),
                Property.city.ilike(location_pattern),
            )
        )
    if min_area_size is not None:
        query = query.filter(Property.area_size >= min_area_size)
    if max_area_size is not None:
        query = query.filter(Property.area_size <= max_area_size)
    
    # Get total count
    total = query.count()
    
    # Apply pagination
    offset = (page - 1) * page_size
    properties = (
        query.order_by(Property.updated_at.desc())
        .offset(offset)
        .limit(page_size)
        .all()
    )
    
    # Calculate total pages
    total_pages = (total + page_size - 1) // page_size
    
    result = PropertyListResponse(
        items=properties,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )
    
    # Cache the result
    set_cache(cache_key, result.model_dump(), ttl=300)  # 5 minutes
    
    return result


@router.get("/{property_id}", response_model=PropertyResponse)
def get_property(
    property_id: UUID,
    db: Session = Depends(get_database),
):
    """
    Get a single property by ID.
    """
    property_obj = db.query(Property).filter(Property.our_id == property_id).first()
    
    if not property_obj:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Property with ID {property_id} not found"
        )
    
    return property_obj


@router.post("", response_model=PropertyResponse, status_code=status.HTTP_201_CREATED)
def create_property(
    property_data: PropertyCreate,
    current_user: AuthenticatedUser = Depends(get_admin_user),
    db: Session = Depends(get_database),
):
    """
    Create a new property.
    """
    # Check if property with the same source and portal ID already exists.
    existing = db.query(Property).filter(
        and_(
            Property.source == property_data.source,
            Property.portal_id == property_data.portal_id
        )
    ).first()
    
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Property with source '{property_data.source}' and portal_id '{property_data.portal_id}' already exists"
        )
    
    # Create new property
    create_data = property_data.model_dump(exclude_unset=True)
    if create_data.get("images") is None:
        create_data["images"] = []
    if create_data.get("currency") is None:
        create_data["currency"] = "PKR"
    create_data["coords_valid"] = _coordinates_are_valid(
        create_data.get("latitude"), create_data.get("longitude")
    )
    property_obj = Property(**create_data)
    db.add(property_obj)
    db.commit()
    db.refresh(property_obj)
    
    # Invalidate cache
    delete_cache_pattern("properties:*")
    
    return property_obj


@router.put("/{property_id}", response_model=PropertyResponse)
def update_property(
    property_id: UUID,
    property_data: PropertyUpdate,
    current_user: AuthenticatedUser = Depends(get_admin_user),
    db: Session = Depends(get_database),
):
    """
    Update a property.
    """
    property_obj = db.query(Property).filter(Property.our_id == property_id).first()
    
    if not property_obj:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Property with ID {property_id} not found"
        )
    
    # Update only provided fields
    update_data = property_data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        if field == "images" and value is None:
            value = []
        elif field == "currency" and value is None:
            value = "PKR"
        setattr(property_obj, field, value)
    property_obj.coords_valid = _coordinates_are_valid(
        property_obj.latitude, property_obj.longitude
    )
    
    # Track price changes
    if "current_price" in update_data and property_obj.current_price != update_data["current_price"]:
        from datetime import datetime, timezone
        property_obj.last_price_change_at = datetime.now(timezone.utc)
    
    db.commit()
    db.refresh(property_obj)
    
    # Invalidate cache
    delete_cache_pattern("properties:*")
    
    return property_obj


@router.delete("/{property_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_property(
    property_id: UUID,
    current_user: AuthenticatedUser = Depends(get_admin_user),
    db: Session = Depends(get_database),
):
    """
    Delete a property.
    """
    property_obj = db.query(Property).filter(Property.our_id == property_id).first()
    
    if not property_obj:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Property with ID {property_id} not found"
        )
    
    db.delete(property_obj)
    db.commit()
    
    # Invalidate cache
    delete_cache_pattern("properties:*")
    
    return None


def _fetch_properties_ordered(
    db: Session, ordered_ids: list[str]
) -> list[Property]:
    """Fetch properties by UUID list and preserve the ranking order."""
    if not ordered_ids:
        return []
    rows = (
        db.query(Property)
        .filter(Property.our_id.in_(ordered_ids))
        .all()
    )
    order = {pid: i for i, pid in enumerate(ordered_ids)}
    rows.sort(key=lambda p: order.get(str(p.our_id), 10**9))
    return rows


@router.get("/search/recommended", response_model=list[PropertyResponse])
def get_recommended_properties(
    limit: int = Query(10, ge=1, le=50),
    viewed_ids: list[UUID] = Query(
        default_factory=list,
        description=(
            "UUIDs of properties the user has recently viewed. "
            "When present, recommendations are content-based; otherwise we "
            "fall back to the most recently updated listings."
        ),
    ),
    db: Session = Depends(get_database),
):
    """
    Content-based recommendations powered by the trained PyTorch embedding
    model (`property_embeddings` table, cosine similarity over mean-pooled
    viewed-item vectors).  Falls back to most-recently-updated when the
    caller has no viewing history.
    Cached for 2 minutes.
    """
    viewed_key = tuple(sorted(str(v) for v in viewed_ids))
    cache_key = get_cache_key(
        "properties:recommended",
        limit=limit,
        viewed=viewed_key,
    )

    cached_result = get_from_cache(cache_key)
    if cached_result:
        return [PropertyResponse(**item) for item in cached_result]

    properties: list[Property] = []
    if viewed_ids:
        top_ids = recommendation_service.recommend_from_viewed(
            db,
            [str(v) for v in viewed_ids],
            k=limit,
        )
        properties = _fetch_properties_ordered(db, top_ids)

    if not properties:
        properties = (
            db.query(Property)
            .order_by(Property.updated_at.desc())
            .limit(limit)
            .all()
        )

    result = [PropertyResponse.model_validate(p) for p in properties]
    set_cache(cache_key, [p.model_dump() for p in result], ttl=120)
    return result


@router.get("/{property_id}/similar", response_model=list[PropertyResponse])
def get_similar_properties(
    property_id: UUID,
    limit: int = Query(10, ge=1, le=50),
    db: Session = Depends(get_database),
):
    """
    Return the most similar properties to the given property using
    content-based cosine similarity on the trained embedding index.
    """
    cache_key = get_cache_key(
        "properties:similar",
        property_id=str(property_id),
        limit=limit,
    )

    cached_result = get_from_cache(cache_key)
    if cached_result:
        return [PropertyResponse(**item) for item in cached_result]

    top_ids = recommendation_service.recommend_similar(
        db, str(property_id), k=limit
    )
    properties = _fetch_properties_ordered(db, top_ids)
    result = [PropertyResponse.model_validate(p) for p in properties]
    set_cache(cache_key, [p.model_dump() for p in result], ttl=300)
    return result

