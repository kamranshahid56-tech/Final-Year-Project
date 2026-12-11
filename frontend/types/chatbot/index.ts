export interface WebhookFilters {
  city?: string;
  area_name?: string;
  beds?: number | null;
  baths?: number | null;
  min_price?: number | null;
  max_price?: number | null;
  min_area?: number | null;
  max_area?: number | null;
  area_unit?: string;
  listing_type?: string;
  property_type?: string;
  subtype?: string;
}

export interface WebhookProperty {
  our_id?: string;
  source?: string;
  portal_id?: string;
  title?: string;
  property_type?: string;
  subtype?: string;
  area_size?: number;
  area_unit?: string;
  area_sqft?: number;
  beds?: number;
  baths?: number;
  city?: string;
  area_name?: string;
  full_location?: string;
  listing_url?: string;
  images?: string[];
  contact_name?: string;
  contact_phone?: string;
  latitude?: number;
  longitude?: number;
  coords_valid?: boolean;
  current_price?: number;
  currency?: string;
  created_at?: string;
  updated_at?: string;
  last_price_change_at?: string;
  listing_type?: string;
}

export interface ChatResponseItem {
  type: "properties" | "text";
  text?: string;
  filters?: WebhookFilters;
  properties?: WebhookProperty[];
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  properties?: WebhookProperty[];
  filters?: WebhookFilters;
  timestamp: string;
}

export interface ChatSession {
  id: string;
  title: string;
  messages: ChatMessage[];
  createdAt: string;
  lastFilters?: WebhookFilters;
  lastPage?: number;
}
