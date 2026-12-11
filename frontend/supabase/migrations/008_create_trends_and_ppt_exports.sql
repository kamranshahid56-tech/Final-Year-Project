-- Consolidated application schema. Run after migrations 001-007.
-- Profiles, meetings, avatar/video buckets, and property_embeddings are owned
-- by migrations 001-007 and are intentionally not recreated here.

create extension if not exists pgcrypto;
create extension if not exists pg_trgm;

create table if not exists public.properties (
  our_id uuid primary key default gen_random_uuid(),
  source text not null,
  portal_id text not null,
  listing_type text,
  property_type text,
  subtype text,
  title text,
  current_price numeric,
  price_raw text,
  area_size numeric,
  area_unit text,
  area_sqft numeric,
  beds integer,
  baths integer,
  city text,
  area_name text,
  full_location text,
  latitude numeric null,
  longitude numeric null,
  coords_valid boolean not null default false,
  contact_name text,
  contact_phone text,
  images jsonb not null default '[]'::jsonb,
  listing_url text,
  currency text default 'PKR',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  last_price_change_at timestamptz,
  constraint properties_listing_type_check
    check (listing_type is null or listing_type in ('sale', 'rent')),
  constraint properties_property_type_check
    check (property_type is null or property_type in ('Homes', 'Plots', 'Commercial')),
  constraint properties_coords_valid_check
    check (
      not coords_valid or (
        latitude is not null and longitude is not null
        and latitude between 23 and 37.5 and longitude between 60 and 77.5
      )
    )
);

do $$
declare
  old_name text;
  new_name text;
begin
  for old_name, new_name in
    select * from (values
      ('source_id', 'portal_id'),
      ('prop_type', 'property_type'),
      ('prop_subtype', 'subtype'),
      ('link', 'listing_url'),
      ('poc_name', 'contact_name'),
      ('poc_number', 'contact_phone')
    ) as aliases(old_name, new_name)
  loop
    if exists (
      select 1 from information_schema.columns
      where table_schema = 'public' and table_name = 'properties'
        and column_name = old_name
    ) and not exists (
      select 1 from information_schema.columns
      where table_schema = 'public' and table_name = 'properties'
        and column_name = new_name
    ) then
      execute format(
        'alter table public.properties rename column %I to %I',
        old_name, new_name
      );
    elsif exists (
      select 1 from information_schema.columns
      where table_schema = 'public' and table_name = 'properties'
        and column_name = old_name
    ) and exists (
      select 1 from information_schema.columns
      where table_schema = 'public' and table_name = 'properties'
        and column_name = new_name
    ) then
      execute format(
        'update public.properties set %I = coalesce(%I, %I)',
        new_name, new_name, old_name
      );
    end if;
  end loop;
end $$;

alter table public.properties
  add column if not exists portal_id text,
  add column if not exists listing_type text,
  add column if not exists property_type text,
  add column if not exists subtype text,
  add column if not exists price_raw text,
  add column if not exists area_sqft numeric,
  add column if not exists city text,
  add column if not exists full_location text,
  add column if not exists coords_valid boolean not null default false,
  add column if not exists contact_name text,
  add column if not exists contact_phone text,
  add column if not exists listing_url text,
  add column if not exists currency text default 'PKR',
  add column if not exists last_price_change_at timestamptz;

update public.properties
set full_location = area_name,
    city = coalesce(city, nullif(btrim(split_part(area_name, ',', 1)), '')),
    area_name = case
      when position(',' in area_name) > 0
        then nullif(btrim(substr(area_name, position(',' in area_name) + 1)), '')
      else area_name
    end
where full_location is null and area_name is not null;

update public.properties
set property_type = case lower(btrim(property_type))
  when 'home' then 'Homes'
  when 'homes' then 'Homes'
  when 'house' then 'Homes'
  when 'houses' then 'Homes'
  when 'apartment' then 'Homes'
  when 'apartments' then 'Homes'
  when 'residential' then 'Homes'
  when 'plot' then 'Plots'
  when 'plots' then 'Plots'
  when 'commercial' then 'Commercial'
  else null
end
where property_type is not null
  and property_type not in ('Homes', 'Plots', 'Commercial');

update public.properties
set coords_valid = coalesce(
  latitude between 23 and 37.5 and longitude between 60 and 77.5,
  false
);
update public.properties set currency = 'PKR' where currency is null;
update public.properties set images = '[]'::jsonb where images is null;

drop index if exists public.ux_properties_source_sourceid;
alter table public.properties
  alter column portal_id set not null,
  alter column currency set default 'PKR',
  alter column currency set not null,
  alter column images set default '[]'::jsonb,
  alter column images set not null,
  alter column latitude drop not null,
  alter column longitude drop not null,
  drop constraint if exists properties_source_check,
  drop constraint if exists properties_listing_type_check,
  drop constraint if exists properties_property_type_check,
  drop constraint if exists properties_coords_valid_check,
  drop column if exists source_human_id,
  drop column if exists source_id,
  drop column if exists prop_type,
  drop column if exists prop_subtype,
  drop column if exists poc_name,
  drop column if exists poc_number,
  drop column if exists link;

alter table public.properties
  add constraint properties_listing_type_check
    check (listing_type is null or listing_type in ('sale', 'rent')),
  add constraint properties_property_type_check
    check (property_type is null or property_type in ('Homes', 'Plots', 'Commercial')),
  add constraint properties_coords_valid_check
    check (
      not coords_valid or (
        latitude is not null and longitude is not null
        and latitude between 23 and 37.5 and longitude between 60 and 77.5
      )
    );

create unique index if not exists ux_properties_source_portal_id
  on public.properties (source, portal_id);
create index if not exists idx_properties_updated_at
  on public.properties (updated_at desc);
create index if not exists idx_properties_listing_type
  on public.properties (listing_type);
create index if not exists idx_properties_source
  on public.properties (source);
create index if not exists idx_properties_property_type
  on public.properties (property_type);
create index if not exists idx_properties_city
  on public.properties (city);
create index if not exists idx_properties_beds
  on public.properties (beds);
create index if not exists idx_properties_baths
  on public.properties (baths);
create index if not exists idx_properties_current_price
  on public.properties (current_price);
create index if not exists idx_properties_coords
  on public.properties (latitude, longitude);
do $$
declare
  trigram_schema text;
begin
  select namespace.nspname
    into trigram_schema
  from pg_opclass operator_class
  join pg_namespace namespace on namespace.oid = operator_class.opcnamespace
  join pg_am access_method on access_method.oid = operator_class.opcmethod
  where operator_class.opcname = 'gin_trgm_ops'
    and operator_class.opcintype = 'text'::regtype
    and access_method.amname = 'gin'
  order by (namespace.nspname = 'public') desc
  limit 1;

  if trigram_schema is null then
    raise exception 'pg_trgm gin_trgm_ops operator class is unavailable';
  end if;

  execute format(
    'create index if not exists idx_properties_area_name_trgm '
    'on public.properties using gin (area_name %I.gin_trgm_ops)',
    trigram_schema
  );
end $$;
comment on column public.properties.full_location is
  'Original City, Area source value; no street-address field exists in the source data.';

alter table public.properties enable row level security;
drop policy if exists "properties are publicly readable" on public.properties;
create policy "properties are publicly readable"
  on public.properties for select
  using (true);

create table if not exists public.property_price_history (
  id uuid primary key default gen_random_uuid(),
  our_id uuid not null references public.properties(our_id) on delete cascade,
  price numeric not null,
  currency text,
  changed_at timestamptz not null default now()
);
create index if not exists idx_price_history_our_id_changed_at
  on public.property_price_history (our_id, changed_at desc);
alter table public.property_price_history enable row level security;

create table if not exists public.property_last_updates (
  our_id uuid primary key references public.properties(our_id) on delete cascade,
  last_updated_at timestamptz not null default now()
);
alter table public.property_last_updates enable row level security;

create table if not exists public.saved_properties (
  email text not null,
  our_id uuid not null references public.properties(our_id) on delete cascade,
  saved_at timestamptz not null default now(),
  primary key (email, our_id)
);
alter table public.saved_properties enable row level security;
drop policy if exists "users manage their saved properties" on public.saved_properties;
create policy "users manage their saved properties"
  on public.saved_properties for all
  using (lower(email) = lower((select auth.jwt() ->> 'email')))
  with check (lower(email) = lower((select auth.jwt() ->> 'email')));

grant select on public.properties to anon, authenticated;
grant all on public.properties to service_role;
grant all on public.property_price_history to service_role;
grant all on public.property_last_updates to service_role;
grant all on public.saved_properties to service_role;
grant select, insert, update, delete on public.saved_properties to authenticated;

do $$
begin
  if not exists (
    select 1
    from pg_constraint
    where conrelid = 'public.property_embeddings'::regclass
      and confrelid = 'public.properties'::regclass
  ) then
    alter table public.property_embeddings
      add constraint fk_property_embeddings_property
      foreign key (our_id) references public.properties(our_id) on delete cascade;
  end if;
end $$;

create table if not exists public.trends_regions (
  id integer primary key,
  name text not null unique,
  name_urdu text,
  level integer default 2,
  created_at timestamptz default now(),
  updated_at timestamptz default now()
);
create index if not exists idx_trends_regions_name
  on public.trends_regions (name);

create table if not exists public.trends_cities (
  id integer primary key,
  name text not null,
  name_urdu text,
  region_id integer references public.trends_regions(id) on delete cascade,
  latitude numeric(10, 8),
  longitude numeric(11, 8),
  level integer default 3,
  created_at timestamptz default now(),
  updated_at timestamptz default now(),
  constraint uq_trends_cities_name_region unique (name, region_id)
);
create index if not exists idx_trends_cities_region
  on public.trends_cities (region_id);
create index if not exists idx_trends_cities_name
  on public.trends_cities (name);

create table if not exists public.trends_locations (
  id integer primary key,
  title text not null,
  title_urdu text,
  city_id integer references public.trends_cities(id) on delete cascade,
  latitude numeric(10, 8),
  longitude numeric(11, 8),
  created_at timestamptz default now(),
  updated_at timestamptz default now()
);
create index if not exists idx_trends_locations_city
  on public.trends_locations (city_id);
create index if not exists idx_trends_locations_title
  on public.trends_locations (title);

create table if not exists public.trends_monthly_stats (
  id bigserial primary key,
  location_id integer references public.trends_locations(id) on delete cascade,
  category text not null check (category in ('buying', 'renting')),
  stats_date date not null,
  month_year text,
  view_count integer default 0,
  search_percentage numeric(6, 2) default 0,
  created_at timestamptz default now(),
  constraint uq_monthly_stats_loc_cat_date unique (location_id, category, stats_date)
);
create index if not exists idx_trends_monthly_stats_location
  on public.trends_monthly_stats (location_id);
create index if not exists idx_trends_monthly_stats_category
  on public.trends_monthly_stats (category);
create index if not exists idx_trends_monthly_stats_date
  on public.trends_monthly_stats (stats_date);
create index if not exists idx_trends_monthly_stats_loc_cat_date
  on public.trends_monthly_stats (location_id, category, stats_date);

create table if not exists public.trends_position_rankings (
  id bigserial primary key,
  location_id integer references public.trends_locations(id) on delete cascade,
  city_id integer references public.trends_cities(id) on delete cascade,
  category text not null check (category in ('buying', 'renting')),
  stats_date date not null,
  current_position integer,
  previous_position integer,
  position_change integer,
  current_search_percentage numeric(6, 2),
  previous_search_percentage numeric(6, 2),
  search_percentage_change numeric(6, 2),
  current_view_count integer,
  created_at timestamptz default now(),
  constraint uq_rankings_loc_city_cat_date_pos
    unique (location_id, city_id, category, stats_date, current_position)
);
create index if not exists idx_trends_rankings_location
  on public.trends_position_rankings (location_id);
create index if not exists idx_trends_rankings_city
  on public.trends_position_rankings (city_id);
create index if not exists idx_trends_rankings_category
  on public.trends_position_rankings (category);
create index if not exists idx_trends_rankings_date
  on public.trends_position_rankings (stats_date);
create index if not exists idx_trends_rankings_city_cat_date
  on public.trends_position_rankings (city_id, category, stats_date);

create table if not exists public.trends_metadata (
  id integer generated by default as identity primary key,
  key text not null unique,
  value text,
  updated_at timestamptz default now()
);

alter table public.trends_regions enable row level security;
alter table public.trends_cities enable row level security;
alter table public.trends_locations enable row level security;
alter table public.trends_monthly_stats enable row level security;
alter table public.trends_position_rankings enable row level security;
alter table public.trends_metadata enable row level security;

do $$
declare
  table_name text;
begin
  foreach table_name in array array[
    'trends_regions',
    'trends_cities',
    'trends_locations',
    'trends_monthly_stats',
    'trends_position_rankings',
    'trends_metadata'
  ]
  loop
    execute format('drop policy if exists "trends are publicly readable" on public.%I', table_name);
    execute format(
      'create policy "trends are publicly readable" on public.%I for select using (true)',
      table_name
    );
    execute format('grant select on public.%I to anon, authenticated', table_name);
    execute format('grant all on public.%I to service_role', table_name);
  end loop;
end $$;

grant usage, select on all sequences in schema public to service_role;

create table if not exists public.ppt_exports (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  property_id uuid not null references public.properties(our_id) on delete cascade,
  status varchar(20) not null default 'queued'
    check (status in ('queued', 'processing', 'completed', 'failed')),
  file_url text,
  file_name varchar(255),
  file_size integer,
  duration_ms integer,
  error_message text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  completed_at timestamptz
);
create index if not exists idx_ppt_exports_user_id on public.ppt_exports (user_id);
create index if not exists idx_ppt_exports_property_id on public.ppt_exports (property_id);
create index if not exists idx_ppt_exports_status on public.ppt_exports (status);

alter table public.ppt_exports enable row level security;
drop policy if exists "users read their ppt exports" on public.ppt_exports;
create policy "users read their ppt exports"
  on public.ppt_exports for select
  using ((select auth.uid()) = user_id);
drop policy if exists "users delete their ppt exports" on public.ppt_exports;
create policy "users delete their ppt exports"
  on public.ppt_exports for delete
  using ((select auth.uid()) = user_id);

grant all on public.ppt_exports to service_role;
