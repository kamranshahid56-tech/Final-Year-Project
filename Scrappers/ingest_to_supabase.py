"""Dry-run or upsert the approved Zameen listing files into Supabase Postgres."""

import argparse
import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterator, Optional
from urllib.parse import parse_qs, unquote, urlparse

import psycopg2
from dotenv import dotenv_values
from psycopg2.extras import Json, execute_values


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = REPO_ROOT / "FYP Scrappers" / "Zameen" / "Data"
BACKEND_ENV = REPO_ROOT / "backend" / ".env"
BATCH_SIZE = 1000
ALLOWED_FILES = (
    "house_sale.json",
    "house_rent.json",
    "plot_sale.json",
    "commercial_sale.json",
)
# Deliberately exclude: this file is a mislabeled copy of commercial_sale.json.
EXCLUDED_FILES = {"commercial_rent.json"}
ZAMEEN_DOMAIN = "zameen.com"
PAKISTAN_BOUNDS = (
    Decimal("23"),
    Decimal("37.5"),
    Decimal("60"),
    Decimal("77.5"),
)
PRICE_PATTERN = re.compile(
    r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*"
    r"(thousands?|lakhs?|lacs?|crores?|cr|arabs?)?\s*$",
    re.IGNORECASE,
)
PRICE_MULTIPLIERS = {
    "thousand": Decimal("1000"),
    "thousands": Decimal("1000"),
    "lakh": Decimal("100000"),
    "lakhs": Decimal("100000"),
    "lac": Decimal("100000"),
    "lacs": Decimal("100000"),
    "crore": Decimal("10000000"),
    "crores": Decimal("10000000"),
    "cr": Decimal("10000000"),
    "arab": Decimal("1000000000"),
    "arabs": Decimal("1000000000"),
}
PROPERTY_TYPES = {
    "house": "Homes",
    "plot": "Plots",
    "commercial": "Commercial",
}
PROPERTY_COLUMNS = (
    "our_id",
    "source",
    "portal_id",
    "listing_type",
    "property_type",
    "subtype",
    "title",
    "current_price",
    "price_raw",
    "area_size",
    "area_unit",
    "area_sqft",
    "beds",
    "baths",
    "city",
    "area_name",
    "full_location",
    "latitude",
    "longitude",
    "coords_valid",
    "contact_name",
    "contact_phone",
    "images",
    "listing_url",
    "currency",
    "last_price_change_at",
)


@dataclass
class FileStats:
    read: int = 0
    unique: int = 0
    would_insert: int = 0
    inserted: int = 0
    updated: int = 0
    null_prices: int = 0
    invalid_coordinates: int = 0
    out_of_pakistan_coordinates: int = 0
    rows_with_valid_coords: int = 0
    rows_with_name_area_valid_coords: int = 0
    rows_with_beds: int = 0
    rows_with_baths: int = 0
    rows_with_beds_and_baths: int = 0
    facebook_links_repaired: int = 0
    invalid_links: int = 0
    price_units_seen: Counter = field(default_factory=Counter)
    unparseable_prices: Counter = field(default_factory=Counter)
    skipped: Counter = field(default_factory=Counter)

    @property
    def skipped_count(self) -> int:
        return sum(self.skipped.values())


def stream_json_array(path: Path, chunk_size: int = 1024 * 1024) -> Iterator[Any]:
    """Yield elements from a top-level JSON array without loading it all."""
    decoder = json.JSONDecoder()
    with path.open("r", encoding="utf-8-sig") as source:
        buffer = ""
        position = 0
        eof = False

        def fill_buffer() -> None:
            nonlocal buffer, eof
            chunk = source.read(chunk_size)
            if chunk:
                buffer += chunk
            else:
                eof = True

        def skip_whitespace() -> None:
            nonlocal position
            while True:
                while position < len(buffer) and buffer[position].isspace():
                    position += 1
                if position < len(buffer) or eof:
                    return
                fill_buffer()

        skip_whitespace()
        while position >= len(buffer) and not eof:
            fill_buffer()
            skip_whitespace()
        if position >= len(buffer) or buffer[position] != "[":
            raise ValueError(f"{path} must contain a top-level JSON array")
        position += 1

        first_item = True
        expecting_value = True
        while True:
            skip_whitespace()
            if position >= len(buffer):
                if eof:
                    raise ValueError(f"Unexpected end of JSON array in {path}")
                fill_buffer()
                continue

            current = buffer[position]
            if expecting_value:
                if current == "]":
                    if not first_item:
                        raise ValueError(f"Trailing comma in JSON array in {path}")
                    position += 1
                    break
                try:
                    value, end = decoder.raw_decode(buffer, position)
                except json.JSONDecodeError:
                    if eof:
                        raise
                    fill_buffer()
                    continue
                yield value
                position = end
                first_item = False
                expecting_value = False
            elif current == ",":
                position += 1
                expecting_value = True
            elif current == "]":
                position += 1
                break
            else:
                raise ValueError(
                    f"Expected ',' or ']' after JSON value in {path} "
                    f"at character {position}"
                )

            if position >= chunk_size:
                buffer = buffer[position:]
                position = 0

        while True:
            skip_whitespace()
            if position < len(buffer):
                raise ValueError(f"Unexpected content after JSON array in {path}")
            if eof:
                return
            fill_buffer()


def parse_decimal(value: Any) -> Optional[Decimal]:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = Decimal(str(value).strip().replace(",", ""))
    except (InvalidOperation, ValueError):
        return None
    return parsed if parsed.is_finite() else None


def parse_price(value: Any) -> Optional[Decimal]:
    """Parse PKR values, including Thousand, Lakh, Crore, and Arab."""
    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        return parse_decimal(value)
    if not isinstance(value, str):
        return None

    cleaned = value.strip().lower().replace(",", "").replace("₨", "")
    cleaned = re.sub(r"\b(?:pkr|rupees?|rs)\.?", "", cleaned)
    match = PRICE_PATTERN.fullmatch(cleaned)
    if not match:
        return None
    amount = parse_decimal(match.group(1))
    if amount is None:
        return None
    unit = (match.group(2) or "").lower()
    return amount * PRICE_MULTIPLIERS.get(unit, Decimal("1"))


def price_unit(value: Any) -> str:
    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        return "plain number"
    if not isinstance(value, str):
        return "missing/unsupported"
    cleaned = value.strip().lower().replace(",", "").replace("₨", "")
    cleaned = re.sub(r"\b(?:pkr|rupees?|rs)\.?", "", cleaned)
    match = PRICE_PATTERN.fullmatch(cleaned)
    if not match:
        return "unparseable"
    return match.group(2).lower() if match.group(2) else "plain number"


def parse_integer(value: Any) -> Optional[int]:
    parsed = parse_decimal(value)
    if parsed is None or parsed != parsed.to_integral_value():
        return None
    return int(parsed)


def text_value(value: Any) -> Optional[str]:
    if value is None:
        return None
    result = str(value).strip()
    return result or None


def property_uuid(source: str, portal_id: str) -> str:
    digest = hashlib.sha1(f"{source}:{portal_id}".encode("utf-8")).hexdigest()
    return (
        f"{digest[:8]}-{digest[8:12]}-{digest[12:16]}-"
        f"{digest[16:20]}-{digest[20:32]}"
    )


def listing_type_from_filename(path: Path) -> Optional[str]:
    stem = path.stem.lower()
    if stem.endswith("_sale"):
        return "sale"
    if stem.endswith("_rent"):
        return "rent"
    return None


def property_type_from_filename(path: Path) -> Optional[str]:
    return PROPERTY_TYPES.get(path.stem.lower().split("_", 1)[0])


def area_sqft(area_size: Optional[Decimal], unit: Any) -> Optional[Decimal]:
    if area_size is None or not isinstance(unit, str):
        return None
    normalized = re.sub(r"[^a-z0-9]", "", unit.lower())
    if normalized in {"marla", "marlas"}:
        return area_size * Decimal("272.25")
    if normalized in {"kanal", "kanals"}:
        return area_size * Decimal("20") * Decimal("272.25")
    if normalized in {
        "sqyd",
        "sqyds",
        "sqyard",
        "sqyards",
        "squareyard",
        "squareyards",
    }:
        return area_size * Decimal("9")
    if normalized in {
        "sqft",
        "sqfts",
        "squarefoot",
        "squarefeet",
    }:
        return area_size
    return None


def coordinates_are_valid(
    latitude: Optional[Decimal], longitude: Optional[Decimal]
) -> bool:
    if latitude is None or longitude is None:
        return False
    min_lat, max_lat, min_lon, max_lon = PAKISTAN_BOUNDS
    return min_lat <= latitude <= max_lat and min_lon <= longitude <= max_lon


def _host(url: str) -> Optional[str]:
    candidate = url if url.startswith(("http://", "https://", "//")) else f"https://{url}"
    return (urlparse(candidate).hostname or "").lower().rstrip(".") or None


def _is_zameen_url(url: str) -> bool:
    host = _host(url)
    return bool(host and (host == ZAMEEN_DOMAIN or host.endswith(f".{ZAMEEN_DOMAIN}")))


def normalize_listing_url(value: Any) -> tuple[Optional[str], bool, bool]:
    """Return a Zameen share target when present, plus repaired/valid flags."""
    original = text_value(value)
    if not original:
        return None, False, False

    parsed = urlparse(
        original if original.startswith(("http://", "https://", "//"))
        else f"https://{original}"
    )
    repaired = False
    host = (parsed.hostname or "").lower()
    if host == "facebook.com" or host.endswith(".facebook.com"):
        target = parse_qs(parsed.query).get("u", [])
        if target:
            extracted = unquote(target[0]).strip()
            if _is_zameen_url(extracted):
                original = extracted
                repaired = True
    return original, repaired, _is_zameen_url(original)


def _normalize_images(value: Any) -> list[Any]:
    if not isinstance(value, list):
        return []
    images: list[Any] = []
    for image in value:
        if isinstance(image, str):
            images.append(image.lstrip("@"))
        elif isinstance(image, dict):
            normalized = dict(image)
            for key in ("url", "src", "image", "original"):
                image_url = normalized.get(key)
                if isinstance(image_url, str):
                    normalized[key] = image_url.lstrip("@")
            images.append(normalized)
        else:
            images.append(image)
    return images


def _split_location(value: Any) -> tuple[Optional[str], Optional[str], Optional[str]]:
    full_location = text_value(value)
    if not full_location:
        return None, None, None
    if "," not in full_location:
        return full_location, None, full_location
    city, area = full_location.split(",", 1)
    return text_value(city), text_value(area), full_location


def make_property(
    raw: dict[str, Any],
    path: Path,
    price: Optional[Decimal],
    source: str,
) -> Optional[dict[str, Any]]:
    portal_id = text_value(raw.get("ID"))
    listing_type = listing_type_from_filename(path)
    property_type = property_type_from_filename(path)
    if not portal_id or not listing_type or not property_type:
        return None

    latitude = parse_decimal(raw.get("Latitude"))
    longitude = parse_decimal(raw.get("Longitude"))
    valid_coords = coordinates_are_valid(latitude, longitude)
    city, area_name, full_location = _split_location(raw.get("Area Name"))
    listing_url, _, _ = normalize_listing_url(raw.get("Link"))
    size = parse_decimal(raw.get("Area Size"))
    raw_price = raw.get("Price")
    return {
        "our_id": property_uuid(source, portal_id),
        "source": source,
        "portal_id": portal_id,
        "listing_type": listing_type,
        "property_type": property_type,
        "subtype": text_value(raw.get("Subtype")),
        "title": text_value(raw.get("Custom Title")),
        "current_price": price,
        "price_raw": text_value(raw_price),
        "area_size": size,
        "area_unit": text_value(raw.get("Area Unit")),
        "area_sqft": area_sqft(size, raw.get("Area Unit")),
        "beds": parse_integer(raw.get("Beds")),
        "baths": parse_integer(raw.get("Baths")),
        "city": city,
        "area_name": area_name,
        "full_location": full_location,
        "latitude": latitude,
        "longitude": longitude,
        "coords_valid": valid_coords,
        "contact_name": text_value(raw.get("Name of POC")),
        "contact_phone": text_value(raw.get("Number of POC")),
        "images": _normalize_images(raw.get("Images")),
        "listing_url": listing_url,
        "currency": "PKR",
        "last_price_change_at": datetime.now(timezone.utc) if price is not None else None,
    }


def property_values(property_data: dict[str, Any]) -> tuple[Any, ...]:
    return tuple(
        Json(property_data[column])
        if column == "images"
        else property_data[column]
        for column in PROPERTY_COLUMNS
    )


def flush_batch(connection: Any, batch: list[dict[str, Any]], stats: FileStats) -> None:
    if not batch:
        return
    columns = ", ".join(PROPERTY_COLUMNS)
    updates = ", ".join(
        f"{column} = EXCLUDED.{column}"
        for column in PROPERTY_COLUMNS
        if column not in {"our_id", "last_price_change_at"}
    )
    query = f"""
        INSERT INTO public.properties ({columns})
        VALUES %s
        ON CONFLICT (our_id) DO UPDATE SET
            {updates},
            updated_at = NOW(),
            last_price_change_at = CASE
                WHEN public.properties.current_price
                     IS DISTINCT FROM EXCLUDED.current_price
                THEN NOW()
                ELSE public.properties.last_price_change_at
            END
        RETURNING our_id, (xmax = 0) AS was_inserted
    """
    try:
        with connection.cursor() as cursor:
            ids = [row["our_id"] for row in batch]
            cursor.execute(
                """
                SELECT our_id, current_price
                FROM public.properties
                WHERE our_id = ANY(%s::uuid[])
                """,
                (ids,),
            )
            previous_prices = {
                str(our_id): price for our_id, price in cursor.fetchall()
            }
            results = execute_values(
                cursor,
                query,
                [property_values(row) for row in batch],
                page_size=BATCH_SIZE,
                fetch=True,
            )

            history = []
            for row in batch:
                new_price = row["current_price"]
                old_price = previous_prices.get(row["our_id"])
                if new_price is not None and (
                    row["our_id"] not in previous_prices or old_price != new_price
                ):
                    history.append((row["our_id"], new_price, "PKR"))
            if history:
                execute_values(
                    cursor,
                    """
                    INSERT INTO public.property_price_history
                        (our_id, price, currency)
                    VALUES %s
                    """,
                    history,
                    page_size=BATCH_SIZE,
                )

            execute_values(
                cursor,
                """
                INSERT INTO public.property_last_updates (our_id, last_updated_at)
                VALUES %s
                ON CONFLICT (our_id) DO UPDATE
                  SET last_updated_at = EXCLUDED.last_updated_at
                """,
                [(row["our_id"], datetime.now(timezone.utc)) for row in batch],
                page_size=BATCH_SIZE,
            )
        connection.commit()
    except Exception:
        connection.rollback()
        raise

    for _, was_inserted in results:
        if was_inserted:
            stats.inserted += 1
        else:
            stats.updated += 1


def read_backend_env() -> dict[str, Optional[str]]:
    values = dotenv_values(BACKEND_ENV)
    return {
        name: values.get(name)
        for name in ("SUPABASE_URL", "SUPABASE_SECRET_KEY", "DATABASE_URL")
    }


def check_database_target(env: dict[str, Optional[str]]) -> str:
    missing = [key for key, value in env.items() if not value]
    if missing:
        raise RuntimeError(
            "Missing required settings in backend/.env: " + ", ".join(missing)
        )

    supabase_url = env["SUPABASE_URL"]
    database_url = env["DATABASE_URL"]
    if not supabase_url or not database_url:
        raise RuntimeError("SUPABASE_URL and DATABASE_URL must be non-empty.")

    project_ref = (urlparse(supabase_url).hostname or "").split(".", 1)[0]
    database = urlparse(database_url)
    database_user = unquote(database.username or "")
    database_host = database.hostname or ""
    database_ref = None
    if database_user.startswith("postgres."):
        database_ref = database_user.split(".", 1)[1]
    elif database_host.startswith("db.") and database_host.endswith(".supabase.co"):
        database_ref = database_host.split(".")[1]
    if database_ref and project_ref and database_ref != project_ref:
        raise RuntimeError(
            "SUPABASE_URL and DATABASE_URL point to different project references."
        )
    return database_url


def discover_files(data_dir: Path) -> list[Path]:
    if not data_dir.is_dir():
        raise FileNotFoundError(f"Zameen data directory not found: {data_dir}")
    if data_dir.name.lower() != "data" or data_dir.parent.name.lower() != "zameen":
        raise ValueError("The data directory must be FYP Scrappers/Zameen/Data.")
    missing = [name for name in ALLOWED_FILES if not (data_dir / name).is_file()]
    if missing:
        raise FileNotFoundError(
            f"Missing required Zameen JSON file(s): {', '.join(missing)}"
        )
    return [data_dir / name for name in ALLOWED_FILES]


def _format_stats(label: str, stats: FileStats, dry_run: bool) -> None:
    units = dict(sorted(stats.price_units_seen.items()))
    unparseable = dict(sorted(stats.unparseable_prices.most_common(5)))
    print(
        f"{label}: read={stats.read}, unique={stats.unique}, "
        f"would_insert={stats.would_insert}, inserted={stats.inserted}, "
        f"updated={stats.updated}, skipped={stats.skipped_count} "
        f"{dict(sorted(stats.skipped.items()))}, "
        f"null_prices={stats.null_prices}, price_units_seen={units}, "
        f"unparseable_price_examples={unparseable}, "
        f"name+area+valid_coords={stats.rows_with_name_area_valid_coords}, "
        f"rows_with_valid_coords={stats.rows_with_valid_coords}, "
        f"rows_with_beds={stats.rows_with_beds}, "
        f"rows_with_baths={stats.rows_with_baths}, "
        f"rows_with_beds_and_baths={stats.rows_with_beds_and_baths}, "
        f"facebook_links_repaired={stats.facebook_links_repaired}, "
        f"invalid_links_retained={stats.invalid_links}, "
        f"invalid_coordinates={stats.invalid_coordinates}, "
        f"out_of_pakistan_coordinates={stats.out_of_pakistan_coordinates}"
    )


def _add_stats(total: FileStats, stats: FileStats) -> None:
    for name in (
        "read",
        "unique",
        "would_insert",
        "inserted",
        "updated",
        "null_prices",
        "invalid_coordinates",
        "out_of_pakistan_coordinates",
        "rows_with_valid_coords",
        "rows_with_name_area_valid_coords",
        "rows_with_beds",
        "rows_with_baths",
        "rows_with_beds_and_baths",
        "facebook_links_repaired",
        "invalid_links",
    ):
        setattr(total, name, getattr(total, name) + getattr(stats, name))
    total.price_units_seen.update(stats.price_units_seen)
    total.unparseable_prices.update(stats.unparseable_prices)
    total.skipped.update(stats.skipped)


def ingest_all(data_dir: Path, dry_run: bool) -> None:
    files = discover_files(data_dir.resolve())
    connection = None
    if dry_run:
        print("Dry run: reading local Zameen JSON only; no database connection opened.")
    else:
        database_url = check_database_target(read_backend_env())
        connection = psycopg2.connect(database_url, connect_timeout=15)
        print("Apply mode: connected using backend/.env.")

    print(
        "Scope: Zameen house_sale, house_rent, plot_sale, and commercial_sale only."
    )
    print(
        f"Excluded file: {', '.join(sorted(EXCLUDED_FILES))} "
        "(mislabeled duplicate of commercial_sale.json); Graana and Lamudi "
        "are not read."
    )

    seen_ids: set[str] = set()
    total = FileStats()
    try:
        for path in files:
            stats = FileStats()
            seen_in_file: set[str] = set()
            batch: list[dict[str, Any]] = []
            for raw in stream_json_array(path):
                stats.read += 1
                if not isinstance(raw, dict):
                    stats.skipped["not_an_object"] += 1
                    continue

                raw_price = raw.get("Price")
                price = parse_price(raw_price)
                stats.price_units_seen[price_unit(raw_price)] += 1
                if price is None:
                    stats.null_prices += 1
                    stats.unparseable_prices[text_value(raw_price) or "(empty)"] += 1

                latitude = parse_decimal(raw.get("Latitude"))
                longitude = parse_decimal(raw.get("Longitude"))
                coords_valid = coordinates_are_valid(latitude, longitude)
                if not coords_valid:
                    stats.invalid_coordinates += 1
                    if latitude is not None and longitude is not None:
                        stats.out_of_pakistan_coordinates += 1
                else:
                    stats.rows_with_valid_coords += 1

                beds = parse_integer(raw.get("Beds"))
                baths = parse_integer(raw.get("Baths"))
                stats.rows_with_beds += beds is not None
                stats.rows_with_baths += baths is not None
                stats.rows_with_beds_and_baths += beds is not None and baths is not None

                listing_url, repaired, valid_url = normalize_listing_url(raw.get("Link"))
                stats.facebook_links_repaired += repaired
                if listing_url and not valid_url:
                    stats.invalid_links += 1

                source = path.parent.parent.name.lower()
                property_data = make_property(raw, path, price, source)
                if property_data is None:
                    stats.skipped["missing_id_or_unsupported_filename"] += 1
                    continue
                portal_id = property_data["portal_id"]
                if portal_id in seen_in_file:
                    stats.skipped["duplicate_id_in_file"] += 1
                    continue
                seen_in_file.add(portal_id)
                stats.unique += 1
                if property_data["our_id"] in seen_ids:
                    stats.skipped["duplicate_id_across_files"] += 1
                    continue
                seen_ids.add(property_data["our_id"])
                stats.would_insert += 1
                if (
                    property_data["contact_name"]
                    and property_data["area_name"]
                    and coords_valid
                ):
                    stats.rows_with_name_area_valid_coords += 1
                batch.append(property_data)

                if len(batch) >= BATCH_SIZE:
                    if connection is not None:
                        flush_batch(connection, batch, stats)
                    batch.clear()

            if batch and connection is not None:
                flush_batch(connection, batch, stats)
            _format_stats(path.name, stats, dry_run)
            _add_stats(total, stats)
    finally:
        if connection is not None:
            connection.close()

    _format_stats("TOTAL", total, dry_run)
    if dry_run:
        print(
            "Dry-run would_insert counts unique input rows; existing database rows "
            "are intentionally not queried."
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Dry-run or upsert the approved Zameen property JSON files."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help="Read and summarize local JSON without connecting to any database",
    )
    mode.add_argument(
        "--apply",
        action="store_true",
        help="Connect and upsert; run only after explicitly approving the live import",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help="Directory containing the four approved Zameen JSON files",
    )
    args = parser.parse_args()
    try:
        ingest_all(data_dir=args.data_dir, dry_run=args.dry_run)
    except (FileNotFoundError, RuntimeError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
