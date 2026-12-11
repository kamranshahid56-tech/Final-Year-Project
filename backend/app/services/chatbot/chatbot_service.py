import httpx
import logging
import re
from typing import Any

from app.core.configs.config import settings
from app.schemas.chatbot import ChatQueryResponse

logger = logging.getLogger(__name__)

WEBHOOK_TIMEOUT = 30.0


def _clean_text_response(value: Any) -> str:
    """Remove webhook labels/debug text from plain text responses."""
    if not isinstance(value, str):
        return ""

    text = value.strip()
    text = re.sub(r"^\s*Response:\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^\s*Query:\s*.*$", "", text, flags=re.IGNORECASE | re.MULTILINE)
    text = re.sub(
        r"^\s*NON_PROPERTY_QUERY\s*$",
        "",
        text,
        flags=re.IGNORECASE | re.MULTILINE,
    )
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _normalize_filters(value: Any) -> dict[str, Any]:
    filters = dict(value) if isinstance(value, dict) else {}
    if "property_type" not in filters and "prop_type" in filters:
        filters["property_type"] = filters.pop("prop_type")
    if "subtype" not in filters and "prop_subtype" in filters:
        filters["subtype"] = filters.pop("prop_subtype")
    return filters


def _normalize_property(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    property_data = dict(value)
    aliases = {
        "portal_id": "source_id",
        "property_type": "prop_type",
        "subtype": "prop_subtype",
        "listing_url": "link",
        "contact_name": "poc_name",
        "contact_phone": "poc_number",
    }
    for current, legacy in aliases.items():
        if current not in property_data and legacy in property_data:
            property_data[current] = property_data.pop(legacy)

    raw_type = str(property_data.get("property_type") or "").strip().lower()
    property_data["property_type"] = {
        "home": "Homes",
        "homes": "Homes",
        "house": "Homes",
        "houses": "Homes",
        "apartment": "Homes",
        "residential": "Homes",
        "plot": "Plots",
        "plots": "Plots",
        "commercial": "Commercial",
    }.get(raw_type, property_data.get("property_type"))

    if not property_data.get("full_location"):
        full_location = property_data.get("area_name")
        if isinstance(full_location, str) and "," in full_location:
            city, area_name = full_location.split(",", 1)
            property_data["city"] = property_data.get("city") or city.strip()
            property_data["area_name"] = area_name.strip()
            property_data["full_location"] = full_location.strip()
    if property_data.get("coords_valid") is None:
        try:
            latitude = float(property_data["latitude"])
            longitude = float(property_data["longitude"])
        except (KeyError, TypeError, ValueError):
            property_data["coords_valid"] = False
        else:
            property_data["coords_valid"] = (
                23 <= latitude <= 37.5 and 60 <= longitude <= 77.5
            )
    return property_data


async def forward_query(query: str) -> list[ChatQueryResponse]:
    """Forward user query to n8n webhook and normalize the response."""
    if not settings.CHATBOT_WEBHOOK_URL:
        raise ValueError("CHATBOT_WEBHOOK_URL is not configured")

    async with httpx.AsyncClient() as client:
        resp = await client.post(
            settings.CHATBOT_WEBHOOK_URL,
            json={"Query": query},
            timeout=WEBHOOK_TIMEOUT,
        )
        resp.raise_for_status()
        raw: list[dict[str, Any]] = resp.json()

    return _normalize_response(raw)


def _normalize_response(raw: list[dict[str, Any]]) -> list[ChatQueryResponse]:
    """Convert raw webhook array into typed response items."""
    results: list[ChatQueryResponse] = []

    for item in raw:
        if "properties" in item and "filters" in item:
            results.append(
                ChatQueryResponse(
                    type="properties",
                    filters=_normalize_filters(item["filters"]),
                    properties=[
                        _normalize_property(prop)
                        for prop in item["properties"]
                    ],
                )
            )
        elif "Response" in item:
            cleaned_text = _clean_text_response(item["Response"])
            if not cleaned_text:
                continue
            results.append(
                ChatQueryResponse(
                    type="text",
                    text=cleaned_text,
                )
            )
        else:
            logger.warning("Unknown webhook response item: %s", item)

    return results
