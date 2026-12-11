/**
 * API Property Types
 * Match backend PropertyResponse schema
 */

export interface ApiProperty {
  our_id: string;
  source: string;
  portal_id: string;
  listing_type: "rent" | "sale" | null;
  property_type: "Homes" | "Plots" | "Commercial" | null;
  subtype: string | null;
  title: string | null;
  current_price: number | null;
  price_raw: string | null;
  area_size: number | null;
  area_unit: string | null;
  area_sqft: number | null;
  beds: number | null;
  baths: number | null;
  city: string | null;
  area_name: string | null;
  full_location: string | null;
  latitude: number | null;
  longitude: number | null;
  coords_valid: boolean;
  contact_name: string | null;
  contact_phone: string | null;
  images: string[] | Array<Record<string, unknown>> | null;
  listing_url: string | null;
  currency: string | null;
  created_at: string;
  updated_at: string;
  last_price_change_at: string | null;
}

export interface PropertyListParams {
  source?: string;
  property_type?: string;
  subtype?: string;
  listing_type?: "rent" | "sale";
  min_price?: number;
  max_price?: number;
  currency?: string;
  beds?: number;
  baths?: number;
  city?: string;
  area_name?: string;
  min_area_size?: number;
  max_area_size?: number;
  page?: number;
  page_size?: number;
}

export interface PropertyListResponse {
  items: ApiProperty[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}
