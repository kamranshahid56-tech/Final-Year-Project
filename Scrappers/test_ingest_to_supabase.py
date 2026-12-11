import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from Scrappers.ingest_to_supabase import (
    PROPERTY_COLUMNS,
    area_sqft,
    listing_type_from_filename,
    make_property,
    normalize_listing_url,
    parse_price,
    property_uuid,
    stream_json_array,
)


class IngestionContractTests(unittest.TestCase):
    def test_price_parser_handles_pakistani_units_and_unparseable_values(self):
        examples = (
            ("8.8 Crore", "88000000.0"),
            ("75 Lakh", "7500000"),
            ("1.2 Arab", "1200000000.0"),
            ("85 Thousand", "85000"),
            ("PKR 1,250,000", "1250000"),
            ("Rs. 1,250,000", "1250000"),
            ("Call for price", None),
        )
        for raw, expected in examples:
            with self.subTest(raw=raw):
                price = parse_price(raw)
                self.assertEqual(str(price) if price is not None else None, expected)

    def test_filename_suffix_selects_listing_type_without_part_count(self):
        self.assertEqual(listing_type_from_filename(Path("house_sale.json")), "sale")
        self.assertEqual(
            listing_type_from_filename(Path("commercial_rent.json")), "rent"
        )
        self.assertIsNone(listing_type_from_filename(Path("all_listings.json")))

    def test_portal_id_hash_is_stable(self):
        self.assertEqual(
            property_uuid("zameen", "123"), property_uuid("zameen", "123")
        )

    def test_facebook_share_link_is_repaired_and_domain_validated(self):
        facebook_link = (
            "https://www.facebook.com/sharer/sharer.php?"
            "u=https%3A%2F%2Fwww.zameen.com%2FProperty%2Flahore%2F123.html"
        )
        self.assertEqual(
            normalize_listing_url(facebook_link),
            ("https://www.zameen.com/Property/lahore/123.html", True, True),
        )
        self.assertEqual(
            normalize_listing_url("https://www.example.com/listing"),
            ("https://www.example.com/listing", False, False),
        )

    def test_area_conversion_only_uses_known_units(self):
        self.assertEqual(area_sqft(Decimal("1"), "Kanal"), Decimal("5445"))
        self.assertEqual(area_sqft(Decimal("2"), "Sq. Yd."), Decimal("18"))
        self.assertEqual(area_sqft(Decimal("2"), "Sq. Ft."), Decimal("2"))
        self.assertIsNone(area_sqft(Decimal("500"), "Sq"))

    def test_mapped_listing_matches_contract_and_keeps_invalid_coordinates(self):
        row = make_property(
            {
                "ID": 123,
                "Price": "85 Thousand",
                "Type": "Homes",
                "Subtype": "Flats",
                "Area Size": "500",
                "Area Unit": "Sq",
                "Custom Title": "Test flat",
                "Beds": "",
                "Baths": "",
                "Area Name": "Karachi, Clifton",
                "Images": ["@https://images.example/image.jpg"],
                "Name of POC": "Agent",
                "Number of POC": "+92 300 0000000",
                "Link": (
                    "https://www.facebook.com/sharer/sharer.php?"
                    "u=https%3A%2F%2Fwww.zameen.com%2FProperty%2F123.html"
                ),
                "Latitude": "40.7",
                "Longitude": "-74",
            },
            Path("house_sale.json"),
            parse_price("85 Thousand"),
            "zameen",
        )

        self.assertIsNotNone(row)
        assert row is not None
        self.assertEqual(set(row), set(PROPERTY_COLUMNS))
        self.assertEqual(row["source"], "zameen")
        self.assertEqual(row["listing_type"], "sale")
        self.assertEqual(row["property_type"], "Homes")
        self.assertEqual(row["current_price"], Decimal("85000"))
        self.assertEqual(row["city"], "Karachi")
        self.assertEqual(row["area_name"], "Clifton")
        self.assertEqual(row["full_location"], "Karachi, Clifton")
        self.assertIsNone(row["area_sqft"])
        self.assertFalse(row["coords_valid"])
        self.assertEqual(row["images"], ["https://images.example/image.jpg"])

    def test_json_array_reader_handles_values_across_small_chunks(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "listings.json"
            path.write_text('[{"id":1},{"id":2},3]', encoding="utf-8")
            self.assertEqual(
                list(stream_json_array(path, chunk_size=4)),
                [{"id": 1}, {"id": 2}, 3],
            )


if __name__ == "__main__":
    unittest.main()
