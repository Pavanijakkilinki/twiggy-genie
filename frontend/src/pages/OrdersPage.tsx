import { useCallback, useEffect, useState } from "react";
import {
  CheckCircle2,
  ChefHat,
  Clock,
  Info,
  MapPin,
  Package,
  PackageCheck,
  RefreshCw,
  Store,
  Truck,
  XCircle,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { ApiError, api } from "../services/api";
import type { Order } from "../types/api";
import { formatINR } from "../utils/cuisineTheme";

interface StageMeta {
  key: Order["status"];
  label: string;
  description: string;
  icon: typeof Package;
}

const TRACKING_STAGES: StageMeta[] = [
  {
    key: "PLACED",
    label: "Placed",
    description: "Order successfully placed",
    icon: Package,
  },
  {
    key: "ACCEPTED",
    label: "Accepted",
    description: "Restaurant accepted the order",
    icon: Store,
  },
  {
    key: "PREPARING",
    label: "Preparing",
    description: "Kitchen is preparing your food",
    icon: ChefHat,
  },
  {
    key: "OUT_FOR_DELIVERY",
    label: "Out for Delivery",
    description: "Picked up & on the way",
    icon: Truck,
  },
  {
    key: "DELIVERED",
    label: "Delivered",
    description: "Order successfully delivered",
    icon: PackageCheck,
  },
];

const POLL_INTERVAL_MS = 10_000;

function estimateRemainingMinutes(order: Order): number | null {
  if (
    order.status === "DELIVERED" ||
    order.status === "CANCELLED" ||
    order.status === "REJECTED"
  ) {
    return null;
  }
  const createdMs = new Date(order.created_at).getTime();
  if (Number.isNaN(createdMs)) return order.estimated_eta_minutes;
  const elapsedMin = Math.max(0, Math.floor((Date.now() - createdMs) / 60_000));
  return Math.max(1, order.estimated_eta_minutes - elapsedMin);
}

function OrderTrackingCard({
  order,
  busy,
  onCancel,
}: {
  order: Order;
  busy: boolean;
  onCancel: (id: string) => void;
}) {
  const currentIdx = TRACKING_STAGES.findIndex((s) => s.key === order.status);
  const isCancelled = order.status === "CANCELLED";
  const isRejected = order.status === "REJECTED";
  const isPendingConfirmation = order.status === "PLACED";
  const isDelivered = order.status === "DELIVERED";
  const isActive = !isCancelled && !isRejected && !isDelivered;
  const canCancel = order.status === "PLACED" || order.status === "ACCEPTED";
  const remainingMin = estimateRemainingMinutes(order);

  return (
    <article className="rounded-3xl border border-orange-100 bg-white p-5 sm:p-6 shadow-sm transition hover:shadow-md space-y-5">
      {/* Header Row */}
      <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3 border-b border-stone-100 pb-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-sm font-extrabold text-stone-900">
              {order.id}
            </span>
            <span
              className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${
                isCancelled || isRejected
                  ? "bg-rose-100 text-rose-700"
                  : isDelivered
                  ? "bg-emerald-100 text-emerald-700"
                  : isPendingConfirmation
                  ? "bg-amber-100 text-amber-800"
                  : "bg-orange-100 text-orange-700"
              }`}
            >
              {isPendingConfirmation
                ? "PENDING RESTAURANT CONFIRMATION"
                : order.status.replace(/_/g, " ")}
            </span>
          </div>
          <div className="text-sm font-bold text-stone-800">
            {order.restaurant_name}{" "}
            <span className="text-xs font-medium text-stone-400">({order.restaurant_id})</span>
          </div>
          <div className="text-xs text-stone-500">
            Ordered on {new Date(order.created_at).toLocaleString()}
            <span className="mx-1.5 text-stone-300">·</span>
            <span>
              Last updated:{" "}
              <strong className="text-stone-700">
                {new Date(order.updated_at).toLocaleTimeString([], {
                  hour: "2-digit",
                  minute: "2-digit",
                  second: "2-digit",
                })}
              </strong>
            </span>
          </div>
        </div>

        <div className="sm:text-right">
          <div className="text-xl font-extrabold text-orange-600">
            {formatINR(order.pricing.total_amount)}
          </div>
          {isActive && (
            <div className="mt-1 inline-flex items-center gap-1 text-xs font-semibold text-stone-600">
              <Clock className="h-3.5 w-3.5 text-orange-500" />
              ETA: {order.estimated_eta_minutes} min
              {remainingMin !== null && (
                <span className="text-emerald-700"> (~{remainingMin} min left)</span>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Pending Restaurant Confirmation Notice */}
      {isPendingConfirmation && (
        <div className="flex items-start gap-3 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-900">
          <Clock className="h-4 w-4 shrink-0 text-amber-600 mt-0.5 animate-pulse" />
          <div>
            <div className="font-bold text-amber-950">Waiting for Restaurant Confirmation</div>
            <div>
              {order.status_message ||
                "Your order has been sent to the restaurant. Waiting for confirmation."}
            </div>
          </div>
        </div>
      )}

      {/* Visual Tracking Timeline */}
      {!isCancelled && !isRejected ? (
        <div className="py-1">
          {/* Desktop horizontal stepper */}
          <div className="hidden sm:grid grid-cols-5 gap-2 relative">
            {TRACKING_STAGES.map((stage, idx) => {
              const completed = idx < currentIdx || isDelivered;
              const isCurrent = idx === currentIdx && !isDelivered;
              const Icon = stage.icon;
              return (
                <div key={stage.key} className="relative flex flex-col items-center text-center">
                  {/* Connector line to next stage */}
                  {idx < TRACKING_STAGES.length - 1 && (
                    <div
                      className={`absolute top-5 left-1/2 w-full h-0.5 transition-all duration-500 ${
                        idx < currentIdx || isDelivered ? "bg-emerald-500" : "bg-stone-200"
                      }`}
                    />
                  )}
                  <div
                    className={`relative z-10 flex h-10 w-10 items-center justify-center rounded-full border-2 transition-all duration-300 ${
                      completed
                        ? "border-emerald-500 bg-emerald-500 text-white shadow-sm"
                        : isCurrent
                        ? "border-orange-500 bg-orange-50 text-orange-600 ring-4 ring-orange-100 scale-105"
                        : "border-stone-200 bg-stone-50 text-stone-300"
                    }`}
                  >
                    {completed ? (
                      <CheckCircle2 className="h-5 w-5" />
                    ) : (
                      <Icon className="h-4 w-4" />
                    )}
                  </div>
                  <div
                    className={`mt-2.5 text-xs font-bold ${
                      completed
                        ? "text-emerald-700"
                        : isCurrent
                        ? "text-orange-600"
                        : "text-stone-400"
                    }`}
                  >
                    {stage.label}
                    {isCurrent && " ●"}
                  </div>
                  <div className="mt-0.5 text-[10.5px] leading-snug text-stone-400 px-1">
                    {stage.description}
                  </div>
                </div>
              );
            })}
          </div>

          {/* Mobile vertical stepper */}
          <div className="sm:hidden space-y-3 pl-1">
            {TRACKING_STAGES.map((stage, idx) => {
              const completed = idx < currentIdx || isDelivered;
              const isCurrent = idx === currentIdx && !isDelivered;
              const Icon = stage.icon;
              return (
                <div key={stage.key} className="flex items-start gap-3">
                  <div className="flex flex-col items-center">
                    <div
                      className={`flex h-8 w-8 items-center justify-center rounded-full border-2 transition-all duration-300 ${
                        completed
                          ? "border-emerald-500 bg-emerald-500 text-white"
                          : isCurrent
                          ? "border-orange-500 bg-orange-50 text-orange-600 ring-4 ring-orange-100"
                          : "border-stone-200 bg-stone-50 text-stone-300"
                      }`}
                    >
                      {completed ? (
                        <CheckCircle2 className="h-4 w-4" />
                      ) : (
                        <Icon className="h-3.5 w-3.5" />
                      )}
                    </div>
                    {idx < TRACKING_STAGES.length - 1 && (
                      <div
                        className={`w-0.5 h-5 mt-1 transition-all duration-500 ${
                          idx < currentIdx || isDelivered ? "bg-emerald-500" : "bg-stone-200"
                        }`}
                      />
                    )}
                  </div>
                  <div className="pt-0.5">
                    <div
                      className={`text-xs font-bold ${
                        completed
                          ? "text-emerald-700"
                          : isCurrent
                          ? "text-orange-600"
                          : "text-stone-400"
                      }`}
                    >
                      {stage.label}
                      {completed ? " ✓" : isCurrent ? " ●" : " ○"}
                    </div>
                    <div className="text-[11px] text-stone-500">{stage.description}</div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      ) : isRejected ? (
        <div className="flex items-start gap-3 rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-800">
          <XCircle className="h-5 w-5 shrink-0 text-rose-600 mt-0.5" />
          <div className="space-y-0.5">
            <div className="font-bold text-rose-900">Order Rejected by Restaurant</div>
            <div>
              <span className="font-semibold">Reason:</span>{" "}
              {order.rejection_reason || "No reason provided by the restaurant."}
            </div>
          </div>
        </div>
      ) : (
        <div className="flex items-center gap-3 rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs font-semibold text-rose-700">
          <XCircle className="h-5 w-5 shrink-0 text-rose-600" />
          <div>
            <div className="font-bold text-rose-800">Order Cancelled</div>
            <div>{order.cancellation_reason || "Cancelled by user"}</div>
          </div>
        </div>
      )}

      {/* Ordered Items Breakdown */}
      <div className="space-y-1.5">
        <div className="text-[11px] font-bold uppercase tracking-wider text-stone-400">
          Ordered Items
        </div>
        <div className="flex flex-wrap gap-2">
          {order.items.map((item) => (
            <span
              key={item.dish_id}
              className="rounded-xl bg-stone-50 border border-stone-200/90 px-3 py-1.5 text-xs font-medium text-stone-700"
            >
              <span className="font-bold text-stone-900">{item.quantity}×</span> {item.dish_name}{" "}
              <span className="text-stone-500">({formatINR(item.line_total)})</span>
            </span>
          ))}
        </div>
      </div>

      {/* Footer Metadata & Actions */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-t border-stone-100 pt-4">
        <div className="flex flex-wrap items-center gap-4 text-xs text-stone-500">
          <span className="flex items-center gap-1">
            <MapPin className="h-3.5 w-3.5 text-orange-500" />
            {order.delivery_address}, {order.delivery_city}
          </span>
          <span className="flex items-center gap-1">
            <Clock className="h-3.5 w-3.5 text-orange-500" />
            Prep {order.estimated_prep_minutes}m + Travel {order.estimated_travel_minutes}m
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {canCancel && (
            <button
              disabled={busy}
              onClick={() => onCancel(order.id)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2 text-xs font-bold text-rose-700 transition hover:bg-rose-100 disabled:opacity-50"
            >
              <XCircle className="h-3.5 w-3.5" />
              Cancel Order
            </button>
          )}
        </div>
      </div>
    </article>
  );
}

export function OrdersPage() {
  const { showToast } = useAuth();
  const [orders, setOrders] = useState<Order[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [lastSyncedAt, setLastSyncedAt] = useState<Date | null>(null);

  const loadOrders = useCallback(
    async (silent = false) => {
      if (silent) setRefreshing(true);
      else setLoading(true);
      try {
        const data = await api.listOrders();
        setOrders(data);
        setLastSyncedAt(new Date());
      } catch (err) {
        if (!silent) {
          showToast(err instanceof ApiError ? err.message : "Could not load orders.", "error");
        }
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [showToast]
  );

  useEffect(() => {
    loadOrders(false);
  }, [loadOrders]);

  const activeOrders = orders.filter(
    (o) => o.status !== "DELIVERED" && o.status !== "CANCELLED" && o.status !== "REJECTED"
  );
  const pastOrders = orders.filter(
    (o) => o.status === "DELIVERED" || o.status === "CANCELLED" || o.status === "REJECTED"
  );

  // Light periodic polling ONLY while active orders exist and browser tab is visible
  useEffect(() => {
    if (activeOrders.length === 0) return;
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        loadOrders(true);
      }
    }, POLL_INTERVAL_MS);
    return () => window.clearInterval(timer);
  }, [activeOrders.length, loadOrders]);

  async function handleCancel(orderId: string) {
    setBusyId(orderId);
    try {
      await api.cancelOrder(orderId, "Cancelled by user from web app");
      showToast(`Order ${orderId} cancelled.`, "info");
      await loadOrders(true);
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : "Cannot cancel order.", "error");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl sm:text-3xl font-extrabold text-stone-900">
            My Orders & Tracking
          </h1>
          <p className="text-sm text-stone-500">
            Track order progress, estimated delivery times, and order history
            {lastSyncedAt && (
              <span className="ml-2 text-xs text-stone-400">
                · Updated {lastSyncedAt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}
              </span>
            )}
          </p>
        </div>
        <button
          onClick={() => loadOrders(true)}
          disabled={refreshing}
          className="inline-flex items-center gap-1.5 self-start rounded-xl border border-stone-200 bg-white px-4 py-2 text-xs font-bold text-stone-700 shadow-sm transition hover:bg-stone-50 disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin text-orange-500" : ""}`} />
          {refreshing ? "Refreshing…" : "Refresh Status"}
        </button>
      </div>

      {/* Transparent Confirmation & ETA Notice */}
      <div className="flex items-start gap-2.5 rounded-2xl border border-amber-200 bg-amber-50/80 px-4 py-3 text-xs text-amber-900">
        <Info className="h-4 w-4 shrink-0 text-amber-600 mt-0.5" />
        <p>
          <strong>Live Restaurant Confirmation:</strong> Every new order waits for the restaurant
          owner to accept or reject it from the Partner Portal. ETA values use a Haversine distance
          estimate (no live GPS tracking).
        </p>
      </div>

      {loading ? (
        <div className="space-y-4">
          {[1, 2].map((n) => (
            <div key={n} className="h-52 animate-pulse rounded-3xl bg-orange-100/60" />
          ))}
        </div>
      ) : orders.length === 0 ? (
        <div className="rounded-3xl border border-dashed border-stone-300 bg-white py-16 text-center space-y-2">
          <Package className="mx-auto h-10 w-10 text-stone-300" />
          <div className="text-base font-bold text-stone-700">No orders placed yet</div>
          <p className="text-xs text-stone-500">
            Orders you place via the app or AI Genie (English, తెలుగు, or हिन्दी) appear here.
          </p>
        </div>
      ) : (
        <div className="space-y-8">
          {/* Active Orders Section */}
          {activeOrders.length > 0 && (
            <section className="space-y-4">
              <div className="flex items-center gap-2">
                <span className="h-2.5 w-2.5 rounded-full bg-orange-500 animate-pulse" />
                <h2 className="text-lg font-extrabold text-stone-900">
                  Active Orders ({activeOrders.length})
                </h2>
              </div>
              <div className="space-y-4">
                {activeOrders.map((order) => (
                  <OrderTrackingCard
                    key={order.id}
                    order={order}
                    busy={busyId === order.id}
                    onCancel={handleCancel}
                  />
                ))}
              </div>
            </section>
          )}

          {/* Past Orders Section */}
          {pastOrders.length > 0 && (
            <section className="space-y-4">
              <h2 className="text-lg font-extrabold text-stone-900">
                Past Orders ({pastOrders.length})
              </h2>
              <div className="space-y-4">
                {pastOrders.map((order) => (
                  <OrderTrackingCard
                    key={order.id}
                    order={order}
                    busy={busyId === order.id}
                    onCancel={handleCancel}
                  />
                ))}
              </div>
            </section>
          )}
        </div>
      )}
    </div>
  );
}
