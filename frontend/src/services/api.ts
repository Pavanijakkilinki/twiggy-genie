import type {
  AdminAuthResponse,
  AdminDashboardStats,
  AdminEmailAuditLogItem,
  AdminEmailChangeRequestItem,
  AdminOwnerRegistrationItem,
  AdminProfileResponse,
  AuthResponse,
  Cart,
  ChatResponse,
  ChatStatusResponse,
  ConversationDetail,
  ConversationSummary,
  DietType,
  HealthResponse,
  MenuResponse,
  Order,
  OrderPreview,
  OwnerAuthResponse,
  OwnerCitySummary,
  OwnerDirectoryRestaurant,
  OwnerForgotPasswordResponse,
  OwnerOrder,
  OwnerOrderBucket,
  OwnerOrdersListResponse,
  OwnerProfile,
  OwnerRegisterResponse,
  OwnerVerifyEmailResponse,
  PaginatedResponse,
  Restaurant,
  User,
  VoiceStatusResponse,
  VoiceTranscriptionResponse,
} from "../types/api";

const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");
const TOKEN_STORAGE_KEY = "twiggy_genie_token";
const OWNER_TOKEN_STORAGE_KEY = "twiggy_genie_owner_token";
const ADMIN_TOKEN_STORAGE_KEY = "twiggy_genie_admin_token";

export class ApiError extends Error {
  status: number;
  code: string;
  details?: Record<string, unknown>;

  constructor(message: string, status: number, code = "API_ERROR", details?: Record<string, unknown>) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) {
    localStorage.setItem(TOKEN_STORAGE_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
  }
}

export function getStoredOwnerToken(): string | null {
  return localStorage.getItem(OWNER_TOKEN_STORAGE_KEY);
}

export function setStoredOwnerToken(token: string | null): void {
  if (token) {
    localStorage.setItem(OWNER_TOKEN_STORAGE_KEY, token);
  } else {
    localStorage.removeItem(OWNER_TOKEN_STORAGE_KEY);
  }
}

export function getStoredAdminToken(): string | null {
  return localStorage.getItem(ADMIN_TOKEN_STORAGE_KEY);
}

export function setStoredAdminToken(token: string | null): void {
  if (token) {
    localStorage.setItem(ADMIN_TOKEN_STORAGE_KEY, token);
  } else {
    localStorage.removeItem(ADMIN_TOKEN_STORAGE_KEY);
  }
}

async function requestWithToken<T>(
  path: string,
  token: string | null,
  options: RequestInit = {}
): Promise<T> {
  const isFormData = typeof FormData !== "undefined" && options.body instanceof FormData;
  const headers: Record<string, string> = {
    ...(isFormData ? {} : { "Content-Type": "application/json" }),
    ...((options.headers as Record<string, string>) || {}),
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  const contentType = res.headers.get("content-type") || "";
  let data: Record<string, unknown> | null = null;
  let rawText = "";
  if (contentType.includes("application/json")) {
    try {
      data = await res.json();
    } catch {
      data = null;
    }
  } else {
    rawText = (await res.text()).trim();
  }

  if (!res.ok) {
    const message =
      (typeof data?.error === "string" && data.error) ||
      (typeof data?.detail === "string" && data.detail) ||
      (rawText && !rawText.startsWith("<") ? rawText.slice(0, 240) : "") ||
      `Request failed (${res.status}). Verify the backend server is running at http://127.0.0.1:8000.`;
    const code = (typeof data?.code === "string" && data.code) || `HTTP_${res.status}`;
    const details: Record<string, unknown> = {
      ...((data?.details as Record<string, unknown> | undefined) ?? {}),
    };
    const retryAfterHeader = res.headers.get("retry-after");
    if (res.status === 429 && details.retry_after_seconds === undefined && retryAfterHeader) {
      const parsed = Number(retryAfterHeader);
      if (Number.isFinite(parsed) && parsed > 0) {
        details.retry_after_seconds = Math.ceil(parsed);
      }
    }
    throw new ApiError(message, res.status, code, details);
  }
  return data as T;
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  return requestWithToken<T>(path, getStoredToken(), options);
}

async function ownerRequest<T>(path: string, options: RequestInit = {}): Promise<T> {
  return requestWithToken<T>(path, getStoredOwnerToken(), options);
}

async function adminRequest<T>(path: string, options: RequestInit = {}): Promise<T> {
  return requestWithToken<T>(path, getStoredAdminToken(), options);
}

export const api = {
  health: () => request<HealthResponse>("/health"),

  register: (payload: {
    name: string;
    email: string;
    password: string;
    city: string;
    delivery_address: string;
    diet: DietType;
    allergens: string[];
    default_budget?: number;
  }) =>
    request<AuthResponse>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  login: (payload: { email: string; password: string }) =>
    request<AuthResponse>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getProfile: () => request<User>("/api/users/me"),

  updateProfile: (payload: Partial<Pick<User, "name" | "city" | "delivery_address" | "diet" | "allergens" | "default_budget">>) =>
    request<User>("/api/users/me", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  updateAddress: (payload: {
    delivery_address: string;
    city?: string;
    delivery_lat?: number;
    delivery_lng?: number;
  }) =>
    request<User>("/api/users/me/address", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  listRestaurants: (params?: {
    city?: string;
    cuisine?: string;
    name?: string;
    min_rating?: number;
    price_band?: string;
    is_open?: boolean;
    limit?: number;
    offset?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params?.city) qs.set("city", params.city);
    if (params?.cuisine) qs.set("cuisine", params.cuisine);
    if (params?.name) qs.set("name", params.name);
    if (params?.min_rating !== undefined) qs.set("min_rating", String(params.min_rating));
    if (params?.price_band) qs.set("price_band", params.price_band);
    if (params?.is_open !== undefined) qs.set("is_open", String(params.is_open));
    qs.set("limit", String(params?.limit ?? 120));
    if (params?.offset) qs.set("offset", String(params.offset));
    return request<PaginatedResponse<Restaurant>>(`/api/restaurants?${qs.toString()}`);
  },

  getMenu: (
    restaurantId: string,
    params?: {
      veg_type?: string;
      jain_friendly?: boolean;
      max_price?: number;
      spice_level?: string;
    }
  ) => {
    const qs = new URLSearchParams();
    if (params?.veg_type) qs.set("veg_type", params.veg_type);
    if (params?.jain_friendly !== undefined) qs.set("jain_friendly", String(params.jain_friendly));
    if (params?.max_price !== undefined) qs.set("max_price", String(params.max_price));
    if (params?.spice_level) qs.set("spice_level", params.spice_level);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<MenuResponse>(`/api/restaurants/${encodeURIComponent(restaurantId)}/menu${suffix}`);
  },

  getCart: () => request<Cart>("/api/cart"),

  addToCart: (dish_id: string, quantity = 1) =>
    request<Cart>("/api/cart/items", {
      method: "POST",
      body: JSON.stringify({ dish_id, quantity }),
    }),

  updateCartItem: (itemId: number, quantity: number) =>
    request<Cart>(`/api/cart/items/${itemId}`, {
      method: "PATCH",
      body: JSON.stringify({ quantity }),
    }),

  removeCartItem: (itemId: number) =>
    request<Cart>(`/api/cart/items/${itemId}`, {
      method: "DELETE",
    }),

  clearCart: () =>
    request<Cart>("/api/cart", {
      method: "DELETE",
    }),

  previewOrder: (payload?: {
    delivery_address?: string;
    delivery_city?: string;
    delivery_lat?: number;
    delivery_lng?: number;
  }) =>
    request<OrderPreview>("/api/orders/preview", {
      method: "POST",
      body: JSON.stringify(payload || {}),
    }),

  placeOrder: (confirmation_id: string, confirm_high_value = false) =>
    request<Order>("/api/orders", {
      method: "POST",
      body: JSON.stringify({ confirmation_id, confirm_high_value }),
    }),

  listOrders: () => request<Order[]>("/api/orders"),

  getOrder: (orderId: string) => request<Order>(`/api/orders/${encodeURIComponent(orderId)}`),

  cancelOrder: (orderId: string, reason?: string) =>
    request<Order>(`/api/orders/${encodeURIComponent(orderId)}/cancel`, {
      method: "POST",
      body: JSON.stringify({ reason: reason || "Cancelled by user" }),
    }),

  advanceOrderStatus: (orderId: string) =>
    request<Order>(`/api/orders/${encodeURIComponent(orderId)}/advance-status`, {
      method: "POST",
      body: JSON.stringify({}),
    }),

  getChatStatus: () => request<ChatStatusResponse>("/api/chat/status"),

  listConversations: () => request<ConversationSummary[]>("/api/chat/conversations"),

  createConversation: (title?: string, language_preference?: string) =>
    request<ConversationSummary>("/api/chat/conversations", {
      method: "POST",
      body: JSON.stringify({
        ...(title ? { title } : {}),
        ...(language_preference ? { language_preference } : {}),
      }),
    }),

  updateConversationLanguage: (conversationId: string, language_preference: string) =>
    request<ConversationSummary>(
      `/api/chat/conversations/${encodeURIComponent(conversationId)}/language`,
      {
        method: "PATCH",
        body: JSON.stringify({ language_preference }),
      }
    ),

  getConversation: (conversationId: string) =>
    request<ConversationDetail>(`/api/chat/conversations/${encodeURIComponent(conversationId)}`),

  deleteConversation: (conversationId: string) =>
    request<{ message: string }>(`/api/chat/conversations/${encodeURIComponent(conversationId)}`, {
      method: "DELETE",
    }),

  sendChatMessage: (payload: {
    message: string;
    history: Array<{ role: "user" | "assistant"; content: string }>;
    conversation_id?: string | null;
    language?: string;
  }) =>
    request<ChatResponse>("/api/chat", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getVoiceStatus: () => request<VoiceStatusResponse>("/api/voice/status"),

  transcribeAudio: (
    audioBlob: Blob,
    language: string,
    durationSeconds: number,
    extension = "webm",
    signal?: AbortSignal
  ) => {
    const formData = new FormData();
    formData.append("file", audioBlob, `recording.${extension}`);
    formData.append("language", language);
    formData.append("duration_seconds", String(Math.max(0, durationSeconds)));
    return request<VoiceTranscriptionResponse>("/api/voice/transcribe", {
      method: "POST",
      body: formData,
      signal,
    });
  },
};

export const ownerApi = {
  listCities: () => ownerRequest<OwnerCitySummary[]>("/api/owner/directory/cities"),

  listRestaurantsByCity: (city: string) =>
    ownerRequest<OwnerDirectoryRestaurant[]>(
      `/api/owner/directory/restaurants?city=${encodeURIComponent(city)}`
    ),

  login: (payload: { email: string; password: string; restaurant_id?: string }) =>
    ownerRequest<OwnerAuthResponse>("/api/owner/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  register: (payload: {
    restaurant_id: string;
    full_name: string;
    email: string;
    password: string;
    confirm_password: string;
  }) =>
    ownerRequest<OwnerRegisterResponse>("/api/owner/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  verifyEmail: (payload: { email?: string; otp?: string; token?: string }) =>
    ownerRequest<OwnerVerifyEmailResponse>("/api/owner/auth/verify-email", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  resendVerification: (email: string) =>
    ownerRequest<OwnerForgotPasswordResponse>("/api/owner/auth/resend-verification", {
      method: "POST",
      body: JSON.stringify({ email }),
    }),

  forgotPassword: (email: string) =>
    ownerRequest<OwnerForgotPasswordResponse>("/api/owner/auth/forgot-password", {
      method: "POST",
      body: JSON.stringify({ email }),
    }),

  resetPassword: (payload: { token: string; new_password: string; confirm_password: string }) =>
    ownerRequest<{ message: string }>("/api/owner/auth/reset-password", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  me: () => ownerRequest<OwnerProfile>("/api/owner/auth/me"),

  listOrders: (bucket: OwnerOrderBucket = "all") =>
    ownerRequest<OwnerOrdersListResponse>(`/api/owner/orders?bucket=${encodeURIComponent(bucket)}`),

  getOrder: (orderId: string) =>
    ownerRequest<OwnerOrder>(`/api/owner/orders/${encodeURIComponent(orderId)}`),

  acceptOrder: (orderId: string) =>
    ownerRequest<OwnerOrder>(`/api/owner/orders/${encodeURIComponent(orderId)}/accept`, {
      method: "POST",
    }),

  rejectOrder: (orderId: string, reason: string) =>
    ownerRequest<OwnerOrder>(`/api/owner/orders/${encodeURIComponent(orderId)}/reject`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),

  advanceOrderStatus: (orderId: string, next_status?: string) =>
    ownerRequest<OwnerOrder>(`/api/owner/orders/${encodeURIComponent(orderId)}/advance-status`, {
      method: "POST",
      body: JSON.stringify(next_status ? { next_status } : {}),
    }),
};

export const adminApi = {
  login: (payload: { email: string; password: string }) =>
    adminRequest<AdminAuthResponse>("/api/admin/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  me: () => adminRequest<AdminProfileResponse>("/api/admin/auth/me"),

  getStats: () => adminRequest<AdminDashboardStats>("/api/admin/stats"),

  listRegistrations: (status = "pending") =>
    adminRequest<AdminOwnerRegistrationItem[]>(
      `/api/admin/owner-registrations?status=${encodeURIComponent(status)}`
    ),

  listOwners: (params?: { status?: string; search?: string; include_demo?: boolean }) => {
    const q = new URLSearchParams();
    if (params?.status) q.set("status", params.status);
    if (params?.search) q.set("search", params.search);
    if (params?.include_demo !== undefined) q.set("include_demo", String(params.include_demo));
    const qs = q.toString();
    return adminRequest<AdminOwnerRegistrationItem[]>(`/api/admin/owners${qs ? `?${qs}` : ""}`);
  },

  getOwner: (ownerId: number) =>
    adminRequest<AdminOwnerRegistrationItem>(`/api/admin/owners/${ownerId}`),

  suspendOwner: (ownerId: number, reason?: string) =>
    adminRequest<AdminOwnerRegistrationItem>(`/api/admin/owners/${ownerId}/suspend`, {
      method: "POST",
      body: JSON.stringify(reason ? { reason } : {}),
    }),

  reactivateOwner: (ownerId: number, reason?: string) =>
    adminRequest<AdminOwnerRegistrationItem>(`/api/admin/owners/${ownerId}/reactivate`, {
      method: "POST",
      body: JSON.stringify(reason ? { reason } : {}),
    }),

  approveRegistration: (ownerId: number, reason?: string) =>
    adminRequest<AdminOwnerRegistrationItem>(
      `/api/admin/owner-registrations/${ownerId}/approve`,
      {
        method: "POST",
        body: JSON.stringify(reason ? { reason } : {}),
      }
    ),

  rejectRegistration: (ownerId: number, reason: string) =>
    adminRequest<AdminOwnerRegistrationItem>(
      `/api/admin/owner-registrations/${ownerId}/reject`,
      {
        method: "POST",
        body: JSON.stringify({ reason }),
      }
    ),

  invitePasswordSetup: (ownerId: number) =>
    adminRequest<{ message: string }>(`/api/admin/owners/${ownerId}/invite-password-setup`, {
      method: "POST",
    }),

  listEmailChangeRequests: (pendingOnly = true) =>
    adminRequest<AdminEmailChangeRequestItem[]>(
      `/api/admin/email-change-requests?pending_only=${String(pendingOnly)}`
    ),

  requestEmailChange: (ownerId: number, new_email: string, reason: string) =>
    adminRequest<{
      message: string;
      owner_id: number;
      old_email: string;
      new_email: string;
      email_configured: boolean;
      delivery_notice: string | null;
    }>(`/api/admin/owners/${ownerId}/email-change/request`, {
      method: "POST",
      body: JSON.stringify({ new_email, reason }),
    }),

  confirmEmailChange: (ownerId: number, otp: string) =>
    adminRequest<AdminEmailAuditLogItem>(`/api/admin/owners/${ownerId}/email-change/confirm`, {
      method: "POST",
      body: JSON.stringify({ otp }),
    }),

  getEmailAuditLogs: (ownerId: number) =>
    adminRequest<AdminEmailAuditLogItem[]>(`/api/admin/owners/${ownerId}/email-audit-logs`),
};
