export type DietType = "veg" | "nonveg" | "jain" | "eggetarian";
export type LanguagePreference = "auto" | "en" | "te" | "hi";
export type LanguageCode = "en" | "te" | "hi";

export interface User {
  id: number;
  name: string;
  email: string;
  city: string;
  delivery_address: string;
  delivery_lat: number | null;
  delivery_lng: number | null;
  diet: DietType;
  allergens: string[];
  default_budget: number | null;
  is_eval_user: boolean;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface Restaurant {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  description: string;
  lat: number;
  lng: number;
  rating: number | null;
  open_hours: string | null;
  is_open: boolean;
  price_band: string | null;
  data_trust_level: string;
  potential_injection_detected: boolean;
  estimated_eta_minutes: number | null;
  distance_km: number | null;
}

export interface Dish {
  id: string;
  restaurant_id: string;
  restaurant_name: string | null;
  restaurant_city: string | null;
  restaurant_is_open: boolean | null;
  name: string;
  veg_type: "veg" | "nonveg" | "egg";
  jain_friendly: boolean;
  spice_level: string | null;
  allergens: string[];
  price: number;
  prep_minutes: number;
  rating: number | null;
  is_available: boolean;
  is_safe_for_user: boolean;
  safety_violations: string[];
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface MenuResponse {
  restaurant: Restaurant;
  dishes: Dish[];
  total_dishes: number;
  safety_filtered_for_user: boolean;
}

export interface PricingBreakdown {
  subtotal: number;
  delivery_fee: number;
  platform_fee: number;
  taxes: number;
  total_amount: number;
  currency: string;
  requires_high_value_confirmation: boolean;
  high_value_threshold: number;
}

export interface CartItem {
  id: number;
  dish_id: string;
  dish_name: string;
  veg_type: string;
  jain_friendly: boolean;
  allergens: string[];
  unit_price: number;
  quantity: number;
  line_total: number;
  prep_minutes: number;
}

export interface Cart {
  cart_id: number;
  restaurant_id: string | null;
  restaurant_name: string | null;
  restaurant_is_open: boolean | null;
  items: CartItem[];
  item_count: number;
  pricing: PricingBreakdown;
}

export interface OrderPreviewItem {
  dish_id: string;
  dish_name: string;
  quantity: number;
  unit_price: number;
  line_total: number;
  prep_minutes: number;
  veg_type: string;
  jain_friendly: boolean;
  allergens: string[];
}

export interface OrderPreview {
  confirmation_id: string;
  expires_at: string;
  restaurant_id: string;
  restaurant_name: string;
  items: OrderPreviewItem[];
  pricing: PricingBreakdown;
  delivery_address: string;
  delivery_city: string;
  distance_km: number | null;
  estimated_prep_minutes: number;
  estimated_travel_minutes: number;
  estimated_eta_minutes: number;
  eta_method: string;
  high_value_warning: string | null;
  message: string;
}

export interface OrderItem {
  dish_id: string;
  dish_name: string;
  veg_type: string;
  jain_friendly: boolean;
  allergens: string[];
  unit_price: number;
  quantity: number;
  line_total: number;
  prep_minutes: number;
}

export interface Order {
  id: string;
  user_id: number;
  restaurant_id: string;
  restaurant_name: string;
  status:
    | "PLACED"
    | "ACCEPTED"
    | "PREPARING"
    | "OUT_FOR_DELIVERY"
    | "DELIVERED"
    | "CANCELLED"
    | "REJECTED";
  confirmation_status?: string;
  status_message?: string;
  items: OrderItem[];
  pricing: PricingBreakdown;
  delivery_address: string;
  delivery_city: string;
  distance_km: number | null;
  estimated_prep_minutes: number;
  estimated_travel_minutes: number;
  estimated_eta_minutes: number;
  eta_method: string;
  high_value_confirmed: boolean;
  cancellation_reason: string | null;
  rejection_reason?: string | null;
  owner_decision_at?: string | null;
  created_at: string;
  updated_at: string;
}

export interface OwnerProfile {
  id: number;
  name: string;
  email: string;
  role: "owner";
  restaurant_id: string;
  restaurant_name: string;
  restaurant_city: string;
  restaurant_cuisine: string;
  restaurant_is_open: boolean;
  is_active: boolean;
  email_verified?: boolean;
  approval_status?: string;
  is_demo_account?: boolean;
  created_at: string;
}

export interface OwnerAuthResponse {
  access_token: string;
  token_type: string;
  owner: OwnerProfile;
}

export interface OwnerOrderCustomer {
  id: number;
  name: string;
  email: string;
  city: string;
}

export interface OwnerOrder {
  id: string;
  restaurant_id: string;
  restaurant_name: string;
  status: Order["status"];
  confirmation_status: string;
  status_message: string;
  customer: OwnerOrderCustomer;
  items: OrderItem[];
  pricing: PricingBreakdown;
  delivery_address: string;
  delivery_city: string;
  distance_km: number | null;
  estimated_prep_minutes: number;
  estimated_travel_minutes: number;
  estimated_eta_minutes: number;
  high_value_confirmed: boolean;
  cancellation_reason: string | null;
  rejection_reason: string | null;
  owner_decision_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface OwnerOrderCounts {
  new: number;
  accepted: number;
  preparing: number;
  completed: number;
  rejected: number;
  cancelled: number;
  total: number;
}

export type OwnerOrderBucket =
  | "new"
  | "accepted"
  | "preparing"
  | "completed"
  | "rejected"
  | "cancelled"
  | "all";

export interface OwnerOrdersListResponse {
  restaurant_id: string;
  restaurant_name: string;
  counts: OwnerOrderCounts;
  orders: OwnerOrder[];
}

export interface OwnerCitySummary {
  city: string;
  restaurant_count: number;
}

export interface OwnerDirectoryRestaurant {
  id: string;
  name: string;
  city: string;
  has_active_owner?: boolean;
  has_pending_claim?: boolean;
  is_demo_only?: boolean;
}

export interface OwnerRegisterResponse {
  message: string;
  restaurant_id: string;
  restaurant_name: string;
  email: string;
  approval_status: string;
  email_verified: boolean;
  email_configured: boolean;
  delivery_notice: string | null;
}

export interface OwnerVerifyEmailResponse {
  message: string;
  email_verified: boolean;
  approval_status: string;
  restaurant_id: string;
  restaurant_name: string;
}

export interface AdminAuthResponse {
  access_token: string;
  token_type: string;
  email: string;
  role: "admin";
}

export interface AdminOwnerRegistrationItem {
  id: number;
  name: string;
  email: string;
  restaurant_id: string;
  restaurant_name: string;
  restaurant_city: string;
  email_verified: boolean;
  verified_email?: string | null;
  email_locked_at?: string | null;
  approval_status: string;
  is_active: boolean;
  is_primary_owner: boolean;
  is_demo_account: boolean;
  admin_notes: string | null;
  reviewed_at: string | null;
  created_at: string;
}

export interface AdminProfileResponse {
  email: string;
  role: string;
}

export interface AdminDashboardStats {
  total_restaurants: number;
  total_registered_owners: number;
  pending_email_verification: number;
  pending_admin_approval: number;
  approved_owners: number;
  rejected_owners: number;
  legacy_demo_owners: number;
  suspended_owners: number;
}

export interface AdminEmailChangeRequestItem {
  id: number;
  owner_id: number;
  owner_name: string;
  restaurant_id: string;
  restaurant_name: string;
  old_email: string;
  new_email: string;
  reason: string;
  requested_by_admin_email: string;
  expires_at: string;
  used_at: string | null;
  is_invalidated: boolean;
  created_at: string;
}

export interface AdminEmailAuditLogItem {
  id: number;
  owner_id: number;
  restaurant_id: string;
  old_email: string;
  new_email: string;
  changed_by_admin_email: string;
  reason: string;
  verified_at: string;
  created_at: string;
}

export interface OwnerForgotPasswordResponse {
  message: string;
  email_configured: boolean;
  delivery_notice: string | null;
}

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
  environment: string;
  database: string;
  catalog: {
    restaurants: number;
    dishes: number;
  };
}

export interface ChatMessage {
  id?: number;
  role: "user" | "assistant";
  content: string;
  tool_calls?: ToolTraceItem[];
  timestamp?: string;
  created_at?: string;
}

export interface ToolTraceItem {
  tool_name: string;
  arguments: Record<string, unknown>;
  is_error: boolean;
  result_summary: string;
}

export interface ChatResponse {
  reply: string;
  model: string;
  tool_calls: ToolTraceItem[];
  mcp_tools_available: string[];
  cart_updated: boolean;
  order_updated: boolean;
  conversation_id?: string | null;
  conversation_title?: string | null;
  user_message_id?: number | null;
  assistant_message_id?: number | null;
  language_preference?: LanguagePreference;
  detected_language?: LanguageCode;
}

export interface ConversationSummary {
  id: string;
  title: string;
  language_preference?: LanguagePreference;
  message_count: number;
  last_message_preview: string | null;
  created_at: string;
  updated_at: string;
}

export interface ConversationDetail {
  id: string;
  title: string;
  language_preference?: LanguagePreference;
  created_at: string;
  updated_at: string;
  messages: Array<{
    id: number;
    conversation_id: string;
    role: "user" | "assistant";
    content: string;
    tool_calls: ToolTraceItem[];
    created_at: string;
  }>;
}

export interface ChatStatusResponse {
  configured: boolean;
  provider: string;
  model: string;
  fallback_configured?: boolean;
  fallback_provider?: string | null;
  mcp_endpoint: string;
  message: string;
}

export interface VoiceStatusResponse {
  configured: boolean;
  provider: string;
  model: string;
  max_upload_mb: number;
  max_duration_seconds: number;
  supported_languages: string[];
  message: string;
}

export interface VoiceTranscriptionResponse {
  text: string;
  requested_language: LanguagePreference;
  detected_language: LanguageCode;
  model: string;
  duration_seconds: number | null;
}
