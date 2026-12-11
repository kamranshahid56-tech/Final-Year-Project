# Zameen property catalog

The importer reads only these four already-scraped files from
`FYP Scrappers\Zameen\Data`:

| File | Listing type | Expected rows |
| --- | --- | ---: |
| `house_sale.json` | sale | 2,540 |
| `house_rent.json` | rent | 2,214 |
| `plot_sale.json` | sale | 4,987 |
| `commercial_sale.json` | sale | 1,338 |
| **Total** |  | **11,079** |

`commercial_rent.json` is deliberately excluded: it is a mislabeled copy of
commercial sale data. Graana and Lamudi files are not read.

The catalog has `city`, `area_name`, and `full_location`. There is no
street-address column because the source only provides an `Area Name` in
`City, Area` form.

## 1. Install and run the local dry run

From the repository root in Windows PowerShell:

```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
cd ..
python .\Scrappers\ingest_to_supabase.py --dry-run
```

The dry run streams the four local JSON files, prints per-file and total
counts, and does not read `backend\.env` or connect to a database. It reports
duplicate/missing-ID skips, unparseable prices, price units, missing/out-of-
Pakistan coordinates, retained invalid URLs, and repaired Facebook share
links. In dry-run mode, `would_insert` is the count of unique input rows; the
existing database is intentionally not queried.

Expected baseline is 11,079 unique IDs, 1,637 prices with the `Thousand` unit
parsed, and 150 Facebook share links repaired. Price values are stored as PKR;
rent values are kept as monthly amounts and `Rent Frequency` is ignored.
Unknown area units such as `Sq` are preserved as submitted but produce a
NULL `area_sqft`, rather than an assumed conversion. Recognized conversions
are Marla (272.25 sq ft), Kanal (20 Marla), Sq. Yd. (9 sq ft), and Sq. Ft.
Coordinates outside Pakistan bounds (latitude 23–37.5, longitude 60–77.5),
or missing coordinates, are retained with `coords_valid = false`.
The local dry run found 51 out-of-bounds coordinate pairs and no missing or
malformed coordinate pairs; the input-data count is lower than the earlier
approximate estimate of 57.

**Stop here until the dry-run results have been reviewed and the live work is
explicitly approved.** Do not apply SQL or run `--apply` before that approval.

## 2. Apply the schema after approval

Run the existing migrations in order in the Supabase SQL Editor:

1. `frontend\supabase\migrations\001_create_profiles_table.sql`
2. `frontend\supabase\migrations\002_add_role_and_avatar_to_profiles.sql`
3. `frontend\supabase\migrations\003_add_phone_calendly_to_profiles.sql`
4. `frontend\supabase\migrations\004_create_avatar_bucket.sql`
5. `frontend\supabase\migrations\005_create_meetings_table.sql`
6. `frontend\supabase\migrations\006_create_property_embeddings.sql`
7. `frontend\supabase\migrations\007_create_videos_bucket.sql`
8. `frontend\supabase\migrations\008_create_trends_and_ppt_exports.sql`

Migrations 001–007 are unchanged and must not be recreated by migration 008.
Migration 008 preserves the trends, PPT export, price-history, last-update,
saved-property, and embedding relations. It migrates the former property
column names to the Zameen contract and removes the old portal check so future
sources can be added. If an earlier 008 was already applied, review the
current 008 and run it once in the SQL Editor; it is written to be rerunnable
against the old 008 schema.

Migration 001 has an unguarded profile trigger, and migrations 004, 005, and
007 contain policies that are not safe to apply repeatedly. Do not rerun
001–007. Migration 005 does not define a foreign key from
`meetings.property_id` to `properties`; 008 does not change it.

Properties have public read access. Existing migrations 001 and 005 scope
profile and meeting access to their authenticated owner; migration 008 keeps
saved properties scoped to the authenticated JWT email.

## 3. Import after schema approval

Apply mode reads `SUPABASE_URL`, `SUPABASE_SECRET_KEY`, and `DATABASE_URL`
from the ignored `backend\.env`; it never prints or embeds them. Ensure the
URL and database credentials target the intended project.

```powershell
python .\Scrappers\ingest_to_supabase.py --apply
```

Listings are streamed in batches of 1,000 and upserted by deterministic
`our_id`. `property_price_history` receives a row for each new listing with a
price and whenever an existing listing's price changes.
`property_last_updates` is updated on every upsert.

## 4. Verify after an approved import

Counts by listing type and property type:

```sql
SELECT listing_type, property_type, COUNT(*) AS listings
FROM public.properties
WHERE source = 'zameen'
GROUP BY listing_type, property_type
ORDER BY listing_type, property_type;
```

Null-price count and percentage:

```sql
SELECT
  COUNT(*) FILTER (WHERE current_price IS NULL) AS null_price_rows,
  COUNT(*) AS total_rows,
  ROUND(
    100.0 * COUNT(*) FILTER (WHERE current_price IS NULL)
      / NULLIF(COUNT(*), 0),
    2
  ) AS null_price_percentage
FROM public.properties
WHERE source = 'zameen';
```

Coordinate validity counts:

```sql
SELECT coords_valid, COUNT(*) AS listings
FROM public.properties
WHERE source = 'zameen'
GROUP BY coords_valid
ORDER BY coords_valid;
```

Five sample rows per listing type:

```sql
SELECT listing_type, our_id, portal_id, property_type, title, full_location,
       current_price, coords_valid
FROM (
  SELECT p.*,
         ROW_NUMBER() OVER (
           PARTITION BY listing_type
           ORDER BY created_at DESC, our_id
         ) AS sample_number
  FROM public.properties AS p
  WHERE source = 'zameen'
) AS samples
WHERE sample_number <= 5
ORDER BY listing_type, sample_number;
```

Price outliers below PKR 5,000 or above PKR 10 billion:

```sql
SELECT our_id, portal_id, listing_type, property_type, price_raw, current_price
FROM public.properties
WHERE source = 'zameen'
  AND current_price IS NOT NULL
  AND (current_price < 5000 OR current_price > 10000000000)
ORDER BY current_price;
```

## Not included in this import

- Trends tables remain empty; no trends source files are available.
- Embeddings remain empty until the model is trained and a loader is added.
- Videos are not ingested; upload them manually to
  `videos\vid\{our_id}.mp4`.
