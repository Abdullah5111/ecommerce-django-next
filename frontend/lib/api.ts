import { auth } from "./auth";

// Client bundles call the browser-facing URL (inlined at build via NEXT_PUBLIC_*).
// Server components run inside the container/instance: they use INTERNAL_API_URL
// when set (e.g. http://backend:8000/api under docker compose) so they don't hit
// the frontend's own localhost, falling back to the public URL for plain deploys.
const API_URL =
  (typeof window === "undefined"
    ? process.env.INTERNAL_API_URL || process.env.NEXT_PUBLIC_API_URL
    : process.env.NEXT_PUBLIC_API_URL) || "http://localhost:8000/api";

export type Category = {
  id: number;
  name: string;
  slug: string;
  full_slug: string;
  level: number;
  parent: number | null;
};

export type CategoryTreeNode = {
  id: number;
  name: string;
  slug: string;
  full_slug: string;
  level: number;
  children: CategoryTreeNode[];
};

export type CategoryRef = {
  id: number;
  name: string;
  slug: string;
  full_slug: string;
};

export type CategoryDetail = {
  id: number;
  name: string;
  slug: string;
  full_slug: string;
  level: number;
  ancestors: CategoryRef[];
  children: CategoryRef[];
};

export type ProductImage = {
  id: number;
  url: string;
  alt: string;
  sort_order: number;
};

export type ProductVariant = {
  id: number;
  options: Record<string, string>;
  sku: string;
  stock: number;
  price: string | null;
  effective_price: string;
  in_stock: boolean;
};

export type Product = {
  id: number;
  name: string;
  slug: string;
  description: string;
  price: string;
  stock: number;
  image_url: string;
  category: Category;
  compare_at_price: string | null;
  rating_avg: string;
  rating_count: number;
  sold_count?: number | null;
  images: ProductImage[];
  is_on_sale: boolean;
  discount_percent: number;
  is_featured: boolean;
  has_variants?: boolean;
  price_from?: string;
  // Present only on product detail (ProductDetailSerializer).
  variants?: ProductVariant[];
  created_at?: string;
  specifications?: Record<string, string>;
};

// Lean shape from /products/suggest/ — just a typeahead row, not a full Product.
export type ProductSuggestion = {
  id: number;
  name: string;
  slug: string;
  price: string;
  image_url: string;
};

export type ReviewImage = {
  id: number;
  image: string;
  sort_order: number;
};

export type Review = {
  id: number;
  rating: number;
  title: string;
  body: string;
  author_name: string;
  verified_purchase: boolean;
  helpful_count: number;
  helpful_by_me: boolean;
  is_mine: boolean;
  images: ReviewImage[];
  created_at: string;
};

export type OrderItem = {
  id: number;
  product: number;
  product_name: string;
  variant: number | null;
  variant_sku: string;
  variant_label: string;
  quantity: number;
  unit_price: string;
  subtotal: string;
};

export type OrderEvent = {
  id: number;
  message: string;
  to_status: string;
  actor_name: string | null;
  created_at: string;
};

export type ReturnReason =
  | "defective" | "wrong_item" | "not_as_described" | "no_longer_needed" | "other";

export type ReturnLine = {
  id: number;
  order_item: number;
  product_name: string;
  variant_label: string;
  quantity: number;
  reason: ReturnReason;
  note: string;
};

export type ReturnRequest = {
  id: number;
  order: number;
  status: "requested" | "approved" | "received" | "refunded" | "rejected";
  refund_amount: string;
  staff_note: string;
  created_at: string;
  decided_at: string | null;
  received_at: string | null;
  refunded_at: string | null;
  lines: ReturnLine[];
};

export type CartLine = {
  id: number;
  product: Product;
  variant: ProductVariant | null;
  quantity: number;
  unit_price: string;
};

export type Cart = { id: number; items: CartLine[]; total: string };

export type WishlistEntry = { id: number; product: Product; created_at: string };

export type Order = {
  id: number;
  username: string;
  status: "pending" | "paid" | "shipped" | "delivered" | "cancelled" | "partially_refunded" | "refunded";
  shipping_address: string;
  ship_recipient: string;
  ship_phone: string;
  ship_line1: string;
  ship_line2: string;
  ship_city: string;
  ship_state: string;
  ship_postal_code: string;
  ship_country: string;
  total: string;
  subtotal: string;
  discount_total: string;
  tax_total: string;
  shipping_total: string;
  coupon_code: string;
  items: OrderItem[];
  created_at: string;
  paid_at: string | null;
  shipped_at: string | null;
  delivered_at: string | null;
  cancelled_at: string | null;
  tracking_number: string;
  tracking_carrier: string;
  refunded_total: string;
  events: OrderEvent[];
};

export type QuoteResult = {
  subtotal: string;
  discount_total: string;
  tax_total: string;
  shipping_total: string;
  grand_total: string;
  coupon_code: string | null;
  coupon_error: string | null;
};

export type PaymentIntentResult = {
  client_secret: string;
  publishable_key: string;
  mock: boolean;
};

export type SavedCard = {
  id: string;
  brand: string;
  last4: string;
  exp_month: number;
  exp_year: number;
};

// `enabled` is false when the backend has no Stripe keys (mock payments).
export type SavedCards = { enabled: boolean; publishable_key: string; cards: SavedCard[] };

export type NotificationKind =
  | "order_paid" | "order_shipped" | "order_delivered" | "order_cancelled" | "order_refunded";

export type AppNotification = {
  id: number;
  kind: NotificationKind;
  title: string;
  body: string;
  order: number | null;
  is_read: boolean;
  created_at: string;
};

export type PushConfig = { enabled: boolean; public_key: string };

export type GoogleConfig = { enabled: boolean; client_id: string };

export type Address = {
  id: number;
  label: string;
  recipient: string;
  phone: string;
  line1: string;
  line2: string;
  city: string;
  state: string;
  postal_code: string;
  country: string;
  is_default_shipping: boolean;
  is_default_billing: boolean;
  created_at: string;
  updated_at: string;
};

export type AddressInput = {
  label: string;
  recipient: string;
  phone: string;
  line1: string;
  line2: string;
  city: string;
  state: string;
  postal_code: string;
  country: string;
  is_default_shipping?: boolean;
  is_default_billing?: boolean;
};

export type Gender = "" | "female" | "male" | "nonbinary" | "prefer_not_to_say";

export type Me = {
  id: number;
  username: string;
  email: string;
  first_name: string;
  last_name: string;
  address: string;
  phone: string;
  email_verified: boolean;
  phone_verified: boolean;
  avatar: string | null;
  display_name: string;
  bio: string;
  date_of_birth: string | null;
  gender: Gender;
  is_staff: boolean;
};

export type ChatThread = {
  id: number;
  user: number;
  username: string;
  unread: number;
  last_message_at: string | null;
  last_message_body: string | null;
  created_at: string;
};

export type ChatMessage = {
  id: number;
  thread_user_id: number;
  sender: number | null;
  sender_username: string;
  body: string;
  read_at: string | null;
  created_at: string;
};

export type Paginated<T> = { count: number; next: string | null; previous: string | null; results: T[] };

export type StaffStats = {
  revenue: number;
  paid_orders: number;
  orders_by_status: Record<string, number>;
  total_orders: number;
  low_stock: { id: number; slug: string; name: string; stock: number }[];
  open_chats: number;
};

// Endpoints that read or write the httpOnly refresh cookie. `credentials:
// "include"` lets the cookie cross from the storefront's origin to the API's;
// X-Requested-With is the API's proof the call came from our own script.
const SESSION_INIT: RequestInit = {
  method: "POST",
  credentials: "include",
  headers: { "X-Requested-With": "fetch" },
};

let restoring: Promise<string | null> | null = null;

/** Trade the refresh cookie for a fresh access token (page load, or after a
 * 401). Concurrent callers share one request — the refresh token rotates, so
 * two parallel refreshes would race each other. Resolves null when signed out. */
export function restoreSession(): Promise<string | null> {
  if (typeof window === "undefined") return Promise.resolve(null);
  restoring ??= (async () => {
    try {
      const res = await fetch(`${API_URL}/auth/token/refresh/`, { ...SESSION_INIT, cache: "no-store" });
      if (!res.ok) return null;
      const { access } = (await res.json()) as { access: string };
      auth.set(access);
      return access;
    } catch {
      return null;
    } finally {
      restoring = null;
    }
  })();
  return restoring;
}

async function request<T>(path: string, init: RequestInit = {}, _retry = false): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init.headers || {}) },
    cache: "no-store",
  });

  // Only calls that sent a bearer token can be fixed by a refresh; a 401 from
  // the login form itself is just bad credentials.
  const originalHeaders = (init.headers || {}) as Record<string, string>;
  const hadAuth = Object.keys(originalHeaders).some((k) => k.toLowerCase() === "authorization");

  if (res.status === 401 && hadAuth && !_retry && typeof window !== "undefined") {
    const originalError = new Error(`API 401: ${await res.clone().text()}`);

    const access = await restoreSession();
    if (access) {
      const newHeaders: Record<string, string> = {};
      for (const [k, v] of Object.entries(originalHeaders)) {
        if (k.toLowerCase() !== "authorization") newHeaders[k] = v;
      }
      newHeaders["Authorization"] = `Bearer ${access}`;
      return request<T>(path, { ...init, headers: newHeaders }, true);
    }

    auth.clear();
    // A full reload on purpose: this runs outside React (no router), and it
    // drops every bit of in-memory session state on the way to /login.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    window.location.href =
      "/login?next=" + encodeURIComponent(window.location.pathname + window.location.search);
    throw originalError;
  }

  if (!res.ok) {
    const body = await res.text();
    throw new Error(`API ${res.status}: ${body}`);
  }
  return res.status === 204 ? (undefined as T) : ((await res.json()) as T);
}

export const api = {
  listProducts: (
    opts: {
      search?: string;
      category?: string;
      category_path?: string;
      price_min?: string | number;
      price_max?: string | number;
      in_stock?: boolean;
      ordering?: string;
      page?: number;
    } = {}
  ) => {
    const qs = new URLSearchParams();
    if (opts.search) qs.set("search", opts.search);
    if (opts.category) qs.set("category__slug", opts.category);
    if (opts.category_path) qs.set("category_path", opts.category_path);
    if (opts.price_min !== undefined && opts.price_min !== "")
      qs.set("price__gte", String(opts.price_min));
    if (opts.price_max !== undefined && opts.price_max !== "")
      qs.set("price__lte", String(opts.price_max));
    if (opts.in_stock) qs.set("in_stock", "true");
    if (opts.ordering) qs.set("ordering", opts.ordering);
    if (opts.page && opts.page > 1) qs.set("page", String(opts.page));
    const suffix = qs.toString();
    return request<Paginated<Product>>(`/products/${suffix ? `?${suffix}` : ""}`);
  },
  getProduct: (slug: string) => request<Product>(`/products/${slug}/`),
  // Typeahead for the search box; bare array (not paginated), [] for queries under 2 chars.
  suggest: (q: string) =>
    request<ProductSuggestion[]>(`/products/suggest/?q=${encodeURIComponent(q)}`),
  // `token` is optional: the server component has none; pass it from the client to
  // resolve per-viewer fields (helpful_by_me, is_mine), which are false without auth.
  listReviews: (
    slug: string,
    page?: number,
    ordering?: "helpful",
    token?: string
  ) => {
    const qs = new URLSearchParams();
    if (page && page > 1) qs.set("page", String(page));
    if (ordering) qs.set("ordering", ordering);
    const suffix = qs.toString();
    return request<Paginated<Review>>(
      `/products/${slug}/reviews/${suffix ? `?${suffix}` : ""}`,
      token ? { headers: { Authorization: `Bearer ${token}` } } : {}
    );
  },
  postReview: async (
    token: string,
    slug: string,
    payload: { rating: number; title?: string; body?: string; images?: File[] }
  ): Promise<Review> => {
    const { images, ...fields } = payload;
    if (!images?.length) {
      return request<Review>(`/products/${slug}/reviews/`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
        body: JSON.stringify(fields),
      });
    }
    // Photos force multipart: bypass the JSON `request` helper so the browser sets the boundary.
    const fd = new FormData();
    fd.append("rating", String(fields.rating));
    if (fields.title) fd.append("title", fields.title);
    if (fields.body) fd.append("body", fields.body);
    images.forEach((f) => fd.append("images", f));
    const res = await fetch(`${API_URL}/products/${slug}/reviews/`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: fd,
      cache: "no-store",
    });
    if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
    return (await res.json()) as Review;
  },
  voteHelpful: (token: string, reviewId: number, helpful: boolean) =>
    request<{ helpful_count: number; helpful_by_me: boolean }>(
      `/reviews/${reviewId}/helpful/`,
      {
        method: helpful ? "POST" : "DELETE",
        headers: { Authorization: `Bearer ${token}` },
      }
    ),
  getRelated: (slug: string) => request<Product[]>(`/products/${slug}/related/`),
  getFeatured: () => request<Product[]>(`/products/featured/`),
  getBestsellers: () => request<Product[]>(`/products/bestsellers/`),
  getRecommended: (token?: string) =>
    request<Product[]>(
      `/products/recommended/`,
      token ? { headers: { Authorization: `Bearer ${token}` } } : {},
    ),
  listCategories: () => request<Paginated<Category>>(`/categories/`),
  getCategoryTree: () => request<CategoryTreeNode[]>(`/categories/tree/`),
  getCategoryByPath: (path: string) =>
    request<CategoryDetail>(`/categories/by-path/?path=${encodeURIComponent(path)}`),
  // Sign-in returns the access token; the refresh token arrives as an httpOnly
  // cookie, which the browser only stores for a credentialed request.
  login: (username: string, password: string) =>
    request<{ access: string }>(`/auth/token/`, {
      method: "POST",
      credentials: "include",
      body: JSON.stringify({ username, password }),
    }),
  getGoogleConfig: () => request<GoogleConfig>(`/auth/google/config/`, {}),
  googleLogin: (credential: string) =>
    request<{ access: string }>(`/auth/google/`, {
      method: "POST",
      credentials: "include",
      body: JSON.stringify({ credential }),
    }),
  register: (data: { username: string; email: string; password: string }) =>
    request<unknown>(`/auth/register/`, { method: "POST", body: JSON.stringify(data) }),
  createOrder: (
    token: string,
    payload:
      | {
          shipping_address_id: number;
          items: { product: number; variant?: number | null; quantity: number }[];
          coupon_code?: string;
        }
      | {
          shipping_address: string;
          items: { product: number; variant?: number | null; quantity: number }[];
          coupon_code?: string;
        },
    // Same key on a retry → the server returns the order it already placed.
    idempotencyKey?: string
  ) =>
    request<{ id: number; total: string }>(`/orders/`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        ...(idempotencyKey ? { "Idempotency-Key": idempotencyKey } : {}),
      },
      body: JSON.stringify(payload),
    }),
  quoteOrder: (
    token: string,
    payload: { code?: string; items: { product: number; variant?: number | null; quantity: number }[] }
  ) =>
    request<QuoteResult>(`/coupons/quote/`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify(payload),
    }),
  listAddresses: (token: string) =>
    request<Paginated<Address>>(`/auth/addresses/`, {
      headers: { Authorization: `Bearer ${token}` },
    }).then((p) => p.results),
  createAddress: (token: string, payload: AddressInput) =>
    request<Address>(`/auth/addresses/`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify(payload),
    }),
  getAddress: (token: string, id: number) =>
    request<Address>(`/auth/addresses/${id}/`, {
      headers: { Authorization: `Bearer ${token}` },
    }),
  updateAddress: (token: string, id: number, payload: AddressInput) =>
    request<Address>(`/auth/addresses/${id}/`, {
      method: "PUT",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify(payload),
    }),
  deleteAddress: (token: string, id: number) =>
    request<void>(`/auth/addresses/${id}/`, {
      method: "DELETE",
      headers: { Authorization: `Bearer ${token}` },
    }),
  setDefaultAddress: (token: string, id: number) =>
    request<Address>(`/auth/addresses/${id}/set-default/`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    }),
  listSavedCards: (token: string) =>
    request<SavedCards>(`/payments/methods/`, {
      headers: { Authorization: `Bearer ${token}` },
    }),
  createCardSetupIntent: (token: string) =>
    request<{ client_secret: string; publishable_key: string }>(
      `/payments/methods/setup-intent/`,
      { method: "POST", headers: { Authorization: `Bearer ${token}` } }
    ),
  // One-time ticket for opening the WebSocket, so the access token never sits in a
  // socket URL (and from there in access logs). Single-use, valid 30s.
  createWsTicket: (token: string) =>
    request<{ ticket: string; expires_in: number }>(`/auth/ws-ticket/`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    }),
  removeSavedCard: (token: string, paymentMethodId: string) =>
    request<void>(`/payments/methods/${encodeURIComponent(paymentMethodId)}/`, {
      method: "DELETE",
      headers: { Authorization: `Bearer ${token}` },
    }),
  createPaymentIntent: (token: string, orderId: number) =>
    request<PaymentIntentResult>(`/orders/${orderId}/create-payment-intent/`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    }),
  payOrder: (token: string, orderId: number) =>
    request<unknown>(`/orders/${orderId}/pay/`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    }),
  listOrders: (token: string, page?: number) =>
    request<Paginated<Order>>(`/orders/${page ? `?page=${page}` : ""}`, {
      headers: { Authorization: `Bearer ${token}` },
    }),
  getOrder: (token: string, id: number) =>
    request<Order>(`/orders/${id}/`, { headers: { Authorization: `Bearer ${token}` } }),
  shipOrder: (token: string, id: number, tracking: { tracking_carrier?: string; tracking_number?: string } = {}) =>
    request<Order>(`/orders/${id}/ship/`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify(tracking),
    }),
  deliverOrder: (token: string, id: number) =>
    request<Order>(`/orders/${id}/deliver/`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    }),
  getStaffStats: (token: string) =>
    request<StaffStats>("/staff/stats/", {
      headers: { Authorization: `Bearer ${token}` },
    }),
  cancelOrder: (token: string, id: number) =>
    request<Order>(`/orders/${id}/cancel/`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    }),
  listReturns: (token: string, orderId?: number) =>
    request<Paginated<ReturnRequest>>(
      `/returns/${orderId ? `?order=${orderId}` : ""}`,
      { headers: { Authorization: `Bearer ${token}` } },
    ),
  createReturn: (
    token: string,
    payload: { order: number; lines: { order_item: number; quantity: number; reason: ReturnReason; note?: string }[] }
  ) =>
    request<ReturnRequest>(`/returns/`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify(payload),
    }),
  getCart: (token: string) =>
    request<Cart>(`/cart/`, { headers: { Authorization: `Bearer ${token}` } }),
  addToCart: (
    token: string,
    payload: { product: number; quantity: number; variant?: number | null }
  ) =>
    request<Cart>(`/cart/items/`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify(payload),
    }),
  updateCartItem: (
    token: string,
    productId: number,
    quantity: number,
    variant?: number | null
  ) =>
    request<Cart>(`/cart/items/${productId}/`, {
      method: "PATCH",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify({ quantity, variant: variant ?? null }),
    }),
  removeCartItem: (token: string, productId: number, variant?: number | null) =>
    request<Cart>(
      `/cart/items/${productId}/${variant ? `?variant=${variant}` : ""}`,
      {
        method: "DELETE",
        headers: { Authorization: `Bearer ${token}` },
      }
    ),
  clearCart: (token: string) =>
    request<Cart>(`/cart/`, { method: "DELETE", headers: { Authorization: `Bearer ${token}` } }),
  mergeCart: (
    token: string,
    payload: { items: { product: number; quantity: number; variant?: number | null }[] }
  ) =>
    request<Cart>(`/cart/merge/`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify(payload),
    }),
  getWishlist: (token: string) =>
    request<WishlistEntry[]>(`/wishlist/`, { headers: { Authorization: `Bearer ${token}` } }),
  addWishlistItem: (token: string, productId: number) =>
    request<WishlistEntry[]>(`/wishlist/items/`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify({ product: productId }),
    }),
  removeWishlistItem: (token: string, productId: number) =>
    request<WishlistEntry[]>(`/wishlist/items/${productId}/`, {
      method: "DELETE",
      headers: { Authorization: `Bearer ${token}` },
    }),
  mergeWishlist: (token: string, payload: { product_ids: number[] }) =>
    request<WishlistEntry[]>(`/wishlist/merge/`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify(payload),
    }),
  listNotifications: (token: string) =>
    request<Paginated<AppNotification>>(`/notifications/`, {
      headers: { Authorization: `Bearer ${token}` },
    }),
  unreadNotificationCount: (token: string) =>
    request<{ unread: number }>(`/notifications/unread_count/`, {
      headers: { Authorization: `Bearer ${token}` },
    }),
  markNotificationRead: (token: string, id: number) =>
    request<AppNotification>(`/notifications/${id}/read/`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    }),
  markAllNotificationsRead: (token: string) =>
    request<{ marked_read: number }>(`/notifications/read-all/`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    }),
  getChatThread: (token: string) =>
    request<ChatThread>("/chat/thread/", {
      headers: { Authorization: `Bearer ${token}` },
    }),
  listChatMessages: (token: string, opts?: { thread?: number; cursor?: string }) => {
    const q = new URLSearchParams();
    if (opts?.thread) q.set("thread", String(opts.thread));
    if (opts?.cursor) q.set("cursor", opts.cursor);
    const qs = q.toString();
    return request<{ next: string | null; previous: string | null; results: ChatMessage[] }>(
      `/chat/messages/${qs ? `?${qs}` : ""}`,
      { headers: { Authorization: `Bearer ${token}` } },
    );
  },
  sendChatMessage: (token: string, body: string, thread?: number) =>
    request<ChatMessage>("/chat/messages/", {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify(thread ? { body, thread } : { body }),
    }),
  listChatThreads: (token: string) =>
    request<ChatThread[]>("/chat/threads/", {
      headers: { Authorization: `Bearer ${token}` },
    }),
  getPushConfig: () => request<PushConfig>(`/push/config/`, {}),
  subscribePush: (token: string, subscription: PushSubscriptionJSON) =>
    request<{ subscribed: boolean }>(`/push/subscribe/`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify(subscription),
    }),
  unsubscribePush: (token: string, endpoint: string) =>
    request<unknown>(`/push/subscribe/`, {
      method: "DELETE",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify({ endpoint }),
    }),
  me: (token: string) =>
    request<Me>(`/auth/me/`, {
      headers: { Authorization: `Bearer ${token}` },
    }),
  updateMe: (
    token: string,
    payload: {
      first_name?: string;
      last_name?: string;
      address?: string;
      display_name?: string;
      bio?: string;
      date_of_birth?: string | null;
      gender?: Gender;
    }
  ) =>
    request<Me>(`/auth/me/`, {
      method: "PATCH",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify(payload),
    }),
  uploadAvatar: async (token: string, file: File): Promise<Me> => {
    const fd = new FormData();
    fd.append("avatar", file);
    // Multipart: bypass the JSON `request` helper so the browser sets Content-Type + boundary.
    const res = await fetch(`${API_URL}/auth/me/avatar/`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: fd,
      cache: "no-store",
    });
    if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
    return (await res.json()) as Me;
  },
  deleteAvatar: (token: string) =>
    request<void>(`/auth/me/avatar/`, {
      method: "DELETE",
      headers: { Authorization: `Bearer ${token}` },
    }),
  sendPhoneCode: (token: string, phone: string) =>
    request<{ detail: string }>(`/auth/phone/send-code/`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify({ phone }),
    }),
  verifyPhone: (token: string, code: string) =>
    request<Me>(`/auth/phone/verify/`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify({ code }),
    }),
  // Blacklists the refresh token and clears its cookie.
  logout: () => request<unknown>(`/auth/logout/`, SESSION_INIT),
  forgotPassword: (email: string) =>
    request<{ detail: string }>(`/auth/forgot-password/`, {
      method: "POST",
      body: JSON.stringify({ email }),
    }),
  // Signs out every other session; the fresh refresh token for this browser
  // arrives as the httpOnly cookie (hence credentials), the access in the body.
  changePassword: (token: string, current_password: string, new_password: string) =>
    request<{ access: string }>(`/auth/change-password/`, {
      method: "POST",
      credentials: "include",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify({ current_password, new_password }),
    }),
  resetPassword: (uid: string, token: string, new_password: string) =>
    request<{ detail: string }>(`/auth/reset-password/`, {
      method: "POST",
      body: JSON.stringify({ uid, token, new_password }),
    }),
  resendVerification: (token: string) =>
    request<{ detail: string }>(`/auth/resend-verification/`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    }),
  verifyEmail: (uid: string, token: string) =>
    request<{ detail: string }>(`/auth/verify-email/`, {
      method: "POST",
      body: JSON.stringify({ uid, token }),
    }),
};
