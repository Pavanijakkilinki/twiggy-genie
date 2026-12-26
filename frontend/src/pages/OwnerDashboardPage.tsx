import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  CheckCircle2,
  ChefHat,
  Clock,
  Loader2,
  LogOut,
  MapPin,
  Package,
  RefreshCw,
  Store,
  Truck,
  User,
  X,
  XCircle,
} from "lucide-react";
import {
  ApiError,
  getStoredOwnerToken,
  ownerApi,
  setStoredOwnerToken,
} from "../services/api";
import type {
  OwnerOrder,
  OwnerOrderBucket,
  OwnerOrderCounts,
  OwnerProfile,
} from "../types/api";
import { formatINR } from "../utils/cuisineTheme";

const POLL_INTERVAL_MS = 5_000;

const REJECT_PRESETS = [
  "One or more items are currently out of stock",
  "Kitchen is temporarily at full capacity",
  "Unable to deliver to this address right now",
  "Closing soon and cannot prepare this order in time",
];

const TABS: Array<{ key: OwnerOrderBucket; label: string; countKey: keyof OwnerOrderCounts }> = [
  { key: "new", label: "New Orders", countKey: "new" },
  { key: "accepted", label: "Accepted", countKey: "accepted" },
  { key: "preparing", label: "Preparing / Dispatch", countKey: "preparing" },
  { key: "completed", label: "Completed", countKey: "completed" },
  { key: "rejected", label: "Rejected", countKey: "rejected" },
];

const LIFECYCLE_STEPS: Array<{ key: OwnerOrder["status"]; label: string }> = [
  { key: "PLACED", label: "Placed" },
  { key: "ACCEPTED", label: "Accepted" },
  { key: "PREPARING", label: "Preparing" },
  { key: "OUT_FOR_DELIVERY", label: "Out for Delivery" },
  { key: "DELIVERED", label: "Delivered" },
];

interface ConfirmStatusAction {
  order: OwnerOrder;
  targetStatus: "ACCEPTED" | "PREPARING" | "OUT_FOR_DELIVERY" | "DELIVERED";
  title: string;
  description: string;
  confirmLabel: string;
  buttonClass: string;
}

function getNextStatusAction(order: OwnerOrder): ConfirmStatusAction | null {
  switch (order.status) {
    case "PLACED":
      return {
        order,
        targetStatus: "ACCEPTED",
        title: "Accept Order?",
        description: `Accept order ${order.id} for ${order.customer.name}? The customer will see that your restaurant accepted it.`,
        confirmLabel: "Yes, Accept Order",
        buttonClass: "bg-emerald-600 hover:bg-emerald-700",
      };
    case "ACCEPTED":
      return {
        order,
        targetStatus: "PREPARING",
        title: "Start Preparing?",
        description: `Move order ${order.id} to Preparing? The customer will be notified that your kitchen is preparing their food.`,
        confirmLabel: "Yes, Start Preparing",
        buttonClass: "bg-orange-600 hover:bg-orange-700",
      };
    case "PREPARING":
      return {
        order,
        targetStatus: "OUT_FOR_DELIVERY",
        title: "Mark as Out for Delivery?",
        description: `Mark order ${order.id} as Out for Delivery? Confirm the order has been picked up and is on its way.`,
        confirmLabel: "Yes, Out for Delivery",
        buttonClass: "bg-amber-600 hover:bg-amber-700",
      };
    case "OUT_FOR_DELIVERY":
      return {
        order,
        targetStatus: "DELIVERED",
        title: "Mark as Delivered?",
        description: `Confirm order ${order.id} has been delivered to ${order.delivery_address}? This completes the order and cannot be undone.`,
        confirmLabel: "Yes, Mark as Delivered",
        buttonClass: "bg-emerald-600 hover:bg-emerald-700",
      };
    default:
      return null;
  }
}

export function OwnerDashboardPage() {
  const navigate = useNavigate();
  const [owner, setOwner] = useState<OwnerProfile | null>(null);
  const [orders, setOrders] = useState<OwnerOrder[]>([]);
  const [counts, setCounts] = useState<OwnerOrderCounts>({
    new: 0,
    accepted: 0,
    preparing: 0,
    completed: 0,
    rejected: 0,
    cancelled: 0,
    total: 0,
  });
  const [activeTab, setActiveTab] = useState<OwnerOrderBucket>("new");
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [lastSyncedAt, setLastSyncedAt] = useState<Date | null>(null);
  const [banner, setBanner] = useState<{ text: string; type: "success" | "error" | "info" } | null>(
    null
  );

  // Reject Modal state
  const [rejectTarget, setRejectTarget] = useState<OwnerOrder | null>(null);
  const [rejectReason, setRejectReason] = useState("");
  const [rejectError, setRejectError] = useState<string | null>(null);

  // Confirm status-change dialog state
  const [confirmAction, setConfirmAction] = useState<ConfirmStatusAction | null>(null);

  // Prevent stale responses from an earlier tab/poll from overwriting the active tab
  const fetchSeqRef = useRef(0);
  const activeTabRef = useRef<OwnerOrderBucket>(activeTab);
  activeTabRef.current = activeTab;

  const showBanner = useCallback((text: string, type: "success" | "error" | "info" = "info") => {
    setBanner({ text, type });
    window.setTimeout(() => {
      setBanner((prev) => (prev?.text === text ? null : prev));
    }, 4500);
  }, []);

  const loadOrders = useCallback(
    async (bucket: OwnerOrderBucket, silent = false) => {
      const seq = ++fetchSeqRef.current;
      if (silent) setRefreshing(true);
      try {
        const data = await ownerApi.listOrders(bucket);
        if (seq !== fetchSeqRef.current || bucket !== activeTabRef.current) {
          return;
        }
        setOrders(data.orders);
        setCounts(data.counts);
        setLastSyncedAt(new Date());
      } catch (err) {
        if (seq !== fetchSeqRef.current) return;
        if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
          setStoredOwnerToken(null);
          navigate("/owner/login", { replace: true });
          return;
        }
        if (!silent) {
          showBanner(
            err instanceof ApiError ? err.message : "Could not load restaurant orders.",
            "error"
          );
        }
      } finally {
        if (seq === fetchSeqRef.current) {
          setRefreshing(false);
        }
      }
    },
    [navigate, showBanner]
  );

  useEffect(() => {
    if (!getStoredOwnerToken()) {
      navigate("/owner/login", { replace: true });
      return;
    }
    let cancelled = false;
    async function bootstrap() {
      setLoading(true);
      try {
        const profile = await ownerApi.me();
        if (cancelled) return;
        setOwner(profile);
        const data = await ownerApi.listOrders("new");
        if (cancelled) return;
        setOrders(data.orders);
        setCounts(data.counts);
        setLastSyncedAt(new Date());
      } catch {
        setStoredOwnerToken(null);
        if (!cancelled) navigate("/owner/login", { replace: true });
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    bootstrap();
    return () => {
      cancelled = true;
    };
  }, [navigate]);

  // Reload whenever owner switches tabs
  useEffect(() => {
    if (!owner) return;
    loadOrders(activeTab, true);
  }, [activeTab, owner, loadOrders]);

  // Live auto-refresh every 5s + instant refresh when switching back to this tab/window
  useEffect(() => {
    if (!owner) return;
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        loadOrders(activeTab, true);
      }
    }, POLL_INTERVAL_MS);
    const onFocusOrVisible = () => {
      if (document.visibilityState === "visible") {
        loadOrders(activeTab, true);
      }
    };
    window.addEventListener("focus", onFocusOrVisible);
    document.addEventListener("visibilitychange", onFocusOrVisible);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("focus", onFocusOrVisible);
      document.removeEventListener("visibilitychange", onFocusOrVisible);
    };
  }, [owner, activeTab, loadOrders]);

  async function handleConfirmedStatusUpdate() {
    if (!confirmAction) return;
    const { order, targetStatus } = confirmAction;
    setBusyId(order.id);
    try {
      if (targetStatus === "ACCEPTED") {
        await ownerApi.acceptOrder(order.id);
        showBanner(`Order ${order.id} accepted! Customer has been notified.`, "success");
      } else {
        // Send explicit next_status so duplicate/stale clicks never double-advance an order
        const updated = await ownerApi.advanceOrderStatus(order.id, targetStatus);
        showBanner(
          `Order ${order.id} updated to ${updated.status.replace(/_/g, " ")}.`,
          "success"
        );
      }
      setConfirmAction(null);
      await loadOrders(activeTab, true);
    } catch (err) {
      showBanner(
        err instanceof ApiError ? err.message : "Could not update order status.",
        "error"
      );
      setConfirmAction(null);
      await loadOrders(activeTab, true);
    } finally {
      setBusyId(null);
    }
  }

  async function handleRejectConfirm() {
    if (!rejectTarget) return;
    const trimmed = rejectReason.trim();
    if (trimmed.length < 3) {
      setRejectError("Please provide a rejection reason (at least 3 characters).");
      return;
    }
    setRejectError(null);
    setBusyId(rejectTarget.id);
    try {
      const targetId = rejectTarget.id;
      await ownerApi.rejectOrder(targetId, trimmed);
      setRejectTarget(null);
      setRejectReason("");
      showBanner(`Order ${targetId} rejected. Reason shared with customer.`, "info");
      await loadOrders(activeTab, true);
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "Could not reject order.";
      setRejectError(msg);
    } finally {
      setBusyId(null);
    }
  }

  function handleSignOut() {
    setStoredOwnerToken(null);
    navigate("/owner/login", { replace: true });
  }

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-stone-950">
        <div className="h-10 w-10 animate-spin rounded-full border-4 border-stone-700 border-t-orange-500" />
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[#F7F5F2] text-stone-900">
      {/* Top Partner Header */}
      <header className="sticky top-0 z-30 border-b border-stone-200 bg-stone-950 text-white shadow-sm">
        <div className="mx-auto max-w-7xl flex flex-wrap items-center justify-between gap-3 px-4 sm:px-6 py-4">
          <div className="flex items-center gap-3 min-w-0">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-gradient-to-br from-orange-500 to-amber-500 shadow-md">
              <Store className="h-5 w-5 text-white" />
            </div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="truncate text-base sm:text-lg font-extrabold text-white">
                  {owner?.restaurant_name}
                </h1>
                <span className="rounded-md bg-orange-500/20 border border-orange-500/30 px-2 py-0.5 font-mono text-[10px] font-bold text-orange-300">
                  {owner?.restaurant_id}
                </span>
              </div>
              <p className="truncate text-xs text-stone-400">
                {owner?.name} · {owner?.restaurant_city} · {owner?.restaurant_cuisine}
                {lastSyncedAt && (
                  <span className="ml-2 text-stone-500">
                    · Synced {lastSyncedAt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}
                  </span>
                )}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => loadOrders(activeTab, true)}
              disabled={refreshing}
              className="inline-flex items-center gap-1.5 rounded-xl border border-stone-700 bg-stone-900 px-3 py-2 text-xs font-bold text-stone-200 transition hover:bg-stone-800 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin text-orange-400" : ""}`} />
              Refresh
            </button>
            <button
              type="button"
              onClick={handleSignOut}
              className="inline-flex items-center gap-1.5 rounded-xl border border-stone-700 bg-stone-900 px-3 py-2 text-xs font-bold text-stone-200 transition hover:border-rose-500/40 hover:bg-rose-500/15 hover:text-rose-300"
            >
              <LogOut className="h-3.5 w-3.5" />
              Sign Out
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-4 sm:px-6 py-6 space-y-6">
        {/* Feedback Banner */}
        {banner && (
          <div
            className={`flex items-center justify-between rounded-2xl border px-4 py-3 text-xs font-bold ${
              banner.type === "success"
                ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                : banner.type === "error"
                ? "border-rose-200 bg-rose-50 text-rose-800"
                : "border-orange-200 bg-orange-50 text-orange-800"
            }`}
          >
            <span>{banner.text}</span>
            <button onClick={() => setBanner(null)} className="ml-3 opacity-70 hover:opacity-100">
              <X className="h-4 w-4" />
            </button>
          </div>
        )}

        {/* Dashboard Summary Tabs */}
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
          {TABS.map((tab) => {
            const count = counts[tab.countKey];
            const active = activeTab === tab.key;
            const highlightNew = tab.key === "new" && count > 0;
            return (
              <button
                key={tab.key}
                type="button"
                onClick={() => setActiveTab(tab.key)}
                className={`rounded-2xl border p-4 text-left transition ${
                  active
                    ? "border-orange-500 bg-white shadow-md ring-2 ring-orange-100"
                    : "border-stone-200 bg-white hover:border-orange-300 hover:shadow-sm"
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold text-stone-500">{tab.label}</span>
                  {highlightNew && (
                    <span className="h-2.5 w-2.5 rounded-full bg-orange-500 animate-ping" />
                  )}
                </div>
                <div
                  className={`mt-1.5 text-2xl font-extrabold ${
                    tab.key === "new" && count > 0
                      ? "text-orange-600"
                      : tab.key === "rejected" && count > 0
                      ? "text-rose-600"
                      : tab.key === "completed"
                      ? "text-emerald-600"
                      : "text-stone-900"
                  }`}
                >
                  {count}
                </div>
              </button>
            );
          })}
        </div>

        {/* Quick filter bar for All / Cancelled orders */}
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <button
            type="button"
            onClick={() => setActiveTab("all")}
            className={`rounded-full border px-3 py-1 font-bold transition ${
              activeTab === "all"
                ? "border-stone-900 bg-stone-900 text-white"
                : "border-stone-200 bg-white text-stone-600 hover:border-stone-400"
            }`}
          >
            All Orders ({counts.total})
          </button>
          {counts.cancelled > 0 && (
            <button
              type="button"
              onClick={() => setActiveTab("cancelled")}
              className={`rounded-full border px-3 py-1 font-bold transition ${
                activeTab === "cancelled"
                  ? "border-rose-600 bg-rose-600 text-white"
                  : "border-rose-200 bg-white text-rose-700 hover:bg-rose-50"
              }`}
            >
              Cancelled by Customer ({counts.cancelled})
            </button>
          )}
        </div>

        {/* Orders List */}
        {orders.length === 0 ? (
          <div className="rounded-3xl border border-dashed border-stone-300 bg-white py-16 text-center space-y-2">
            <Package className="mx-auto h-10 w-10 text-stone-300" />
            <div className="text-base font-bold text-stone-700">
              No{" "}
              {activeTab === "all"
                ? "orders"
                : activeTab === "cancelled"
                ? "cancelled orders"
                : TABS.find((t) => t.key === activeTab)?.label.toLowerCase()}{" "}
              yet
            </div>
            <p className="text-xs text-stone-500">
              Orders sent to <strong>{owner?.restaurant_name}</strong> ({owner?.restaurant_id})
              appear here automatically.
            </p>
          </div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {orders.map((order) => {
              const busy = busyId === order.id;
              return (
                <article
                  key={order.id}
                  className="flex flex-col justify-between rounded-3xl border border-stone-200 bg-white p-5 shadow-sm space-y-4"
                >
                  <div className="space-y-4">
                    {/* Card Header */}
                    <div className="flex items-start justify-between gap-3 border-b border-stone-100 pb-3">
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono text-sm font-extrabold text-stone-900">
                            {order.id}
                          </span>
                          <span
                            className={`rounded-full px-2.5 py-0.5 text-[10.5px] font-bold ${
                              order.status === "PLACED"
                                ? "bg-amber-100 text-amber-800"
                                : order.status === "REJECTED" || order.status === "CANCELLED"
                                ? "bg-rose-100 text-rose-700"
                                : order.status === "DELIVERED"
                                ? "bg-emerald-100 text-emerald-700"
                                : "bg-orange-100 text-orange-700"
                            }`}
                          >
                            {order.status === "PLACED"
                              ? "PENDING CONFIRMATION"
                              : order.status.replace(/_/g, " ")}
                          </span>
                        </div>
                        <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-stone-500">
                          <span className="inline-flex items-center gap-1">
                            <Clock className="h-3.5 w-3.5 text-stone-400" />
                            {new Date(order.created_at).toLocaleString()}
                          </span>
                          <span>· ETA ~{order.estimated_eta_minutes}m</span>
                          <span className="text-stone-400">
                            · Updated {new Date(order.updated_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}
                          </span>
                        </div>
                      </div>
                      <div className="text-right">
                        <div className="text-xl font-extrabold text-orange-600">
                          {formatINR(order.pricing.total_amount)}
                        </div>
                        {order.high_value_confirmed && (
                          <div className="text-[10px] font-bold text-amber-700">
                            High-value verified
                          </div>
                        )}
                      </div>
                    </div>

                    {/* Customer & Address */}
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 rounded-2xl bg-stone-50 p-3 text-xs">
                      <div className="flex items-start gap-2">
                        <User className="h-4 w-4 shrink-0 text-stone-500 mt-0.5" />
                        <div className="min-w-0">
                          <div className="font-bold text-stone-800 truncate">
                            {order.customer.name}
                          </div>
                          <div className="text-stone-500 truncate">{order.customer.email}</div>
                        </div>
                      </div>
                      <div className="flex items-start gap-2">
                        <MapPin className="h-4 w-4 shrink-0 text-orange-500 mt-0.5" />
                        <div className="min-w-0">
                          <div className="font-bold text-stone-800">Delivery Address</div>
                          <div className="text-stone-600">
                            {order.delivery_address}, {order.delivery_city}
                          </div>
                        </div>
                      </div>
                    </div>

                    {/* Ordered Dishes */}
                    <div className="space-y-1.5">
                      <div className="text-[11px] font-bold uppercase tracking-wider text-stone-400">
                        Dishes ({order.items.reduce((s, i) => s + i.quantity, 0)} items)
                      </div>
                      <div className="divide-y divide-stone-100 rounded-2xl border border-stone-100 px-3">
                        {order.items.map((item) => (
                          <div
                            key={item.dish_id}
                            className="flex items-center justify-between py-2 text-xs"
                          >
                            <div className="flex items-center gap-2 min-w-0">
                              <span className="rounded bg-stone-900 px-1.5 py-0.5 font-mono text-[10px] font-bold text-white">
                                {item.quantity}×
                              </span>
                              <span className="font-semibold text-stone-800 truncate">
                                {item.dish_name}
                              </span>
                            </div>
                            <span className="font-bold text-stone-700 shrink-0 ml-2">
                              {formatINR(item.line_total)}
                            </span>
                          </div>
                        ))}
                      </div>
                    </div>

                    {/* Compact 5-Step Lifecycle Progress Bar */}
                    {order.status !== "REJECTED" && order.status !== "CANCELLED" && (
                      <div className="flex items-center gap-1 pt-0.5">
                        {LIFECYCLE_STEPS.map((step, idx) => {
                          const currentIdx = LIFECYCLE_STEPS.findIndex(
                            (s) => s.key === order.status
                          );
                          const isDelivered = order.status === "DELIVERED";
                          const done = idx < currentIdx || isDelivered;
                          const active = idx === currentIdx && !isDelivered;
                          return (
                            <div key={step.key} className="flex-1 min-w-0">
                              <div
                                className={`h-1.5 rounded-full transition-all duration-300 ${
                                  done
                                    ? "bg-emerald-500"
                                    : active
                                    ? "bg-orange-500"
                                    : "bg-stone-200"
                                }`}
                              />
                              <div
                                className={`mt-1 truncate text-[9.5px] font-bold text-center ${
                                  done
                                    ? "text-emerald-700"
                                    : active
                                    ? "text-orange-600"
                                    : "text-stone-400"
                                }`}
                              >
                                {step.label}
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    )}

                    {/* Rejection / Cancellation Reason */}
                    {order.status === "REJECTED" && order.rejection_reason && (
                      <div className="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-800">
                        <span className="font-bold">Rejection reason:</span>{" "}
                        {order.rejection_reason}
                      </div>
                    )}
                  </div>

                  {/* Owner Action Footer (every transition requires confirmation) */}
                  {order.status === "PLACED" && (
                    <div className="flex gap-2.5 pt-2 border-t border-stone-100">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => {
                          const act = getNextStatusAction(order);
                          if (act) setConfirmAction(act);
                        }}
                        className="flex flex-1 items-center justify-center gap-1.5 rounded-xl bg-emerald-600 py-2.5 text-xs font-extrabold text-white shadow-sm transition hover:bg-emerald-700 disabled:opacity-50"
                      >
                        {busy ? (
                          <Loader2 className="h-4 w-4 animate-spin" />
                        ) : (
                          <CheckCircle2 className="h-4 w-4" />
                        )}
                        {busy ? "Updating…" : "Accept Order"}
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => {
                          setRejectTarget(order);
                          setRejectReason("");
                          setRejectError(null);
                        }}
                        className="flex flex-1 items-center justify-center gap-1.5 rounded-xl border border-rose-300 bg-rose-50 py-2.5 text-xs font-extrabold text-rose-700 transition hover:bg-rose-100 disabled:opacity-50"
                      >
                        <XCircle className="h-4 w-4" />
                        Reject Order
                      </button>
                    </div>
                  )}

                  {order.status === "ACCEPTED" && (
                    <div className="pt-2 border-t border-stone-100">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => {
                          const act = getNextStatusAction(order);
                          if (act) setConfirmAction(act);
                        }}
                        className="flex w-full items-center justify-center gap-1.5 rounded-xl bg-orange-600 py-2.5 text-xs font-extrabold text-white transition hover:bg-orange-700 disabled:opacity-50"
                      >
                        {busy ? (
                          <Loader2 className="h-4 w-4 animate-spin" />
                        ) : (
                          <ChefHat className="h-4 w-4" />
                        )}
                        {busy ? "Updating…" : "Start Preparing"}
                      </button>
                    </div>
                  )}

                  {order.status === "PREPARING" && (
                    <div className="pt-2 border-t border-stone-100">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => {
                          const act = getNextStatusAction(order);
                          if (act) setConfirmAction(act);
                        }}
                        className="flex w-full items-center justify-center gap-1.5 rounded-xl bg-amber-600 py-2.5 text-xs font-extrabold text-white transition hover:bg-amber-700 disabled:opacity-50"
                      >
                        {busy ? (
                          <Loader2 className="h-4 w-4 animate-spin" />
                        ) : (
                          <Truck className="h-4 w-4" />
                        )}
                        {busy ? "Updating…" : "Mark as Out for Delivery"}
                      </button>
                    </div>
                  )}

                  {order.status === "OUT_FOR_DELIVERY" && (
                    <div className="pt-2 border-t border-stone-100">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => {
                          const act = getNextStatusAction(order);
                          if (act) setConfirmAction(act);
                        }}
                        className="flex w-full items-center justify-center gap-1.5 rounded-xl bg-emerald-600 py-2.5 text-xs font-extrabold text-white transition hover:bg-emerald-700 disabled:opacity-50"
                      >
                        {busy ? (
                          <Loader2 className="h-4 w-4 animate-spin" />
                        ) : (
                          <CheckCircle2 className="h-4 w-4" />
                        )}
                        {busy ? "Updating…" : "Mark as Delivered"}
                      </button>
                    </div>
                  )}

                  {order.status === "DELIVERED" && (
                    <div className="flex items-center justify-center gap-1.5 rounded-xl bg-emerald-50 border border-emerald-200 py-2 text-xs font-bold text-emerald-700">
                      <CheckCircle2 className="h-4 w-4" />
                      Order Completed
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        )}
      </main>

      {/* Confirm Order Status Update Modal */}
      {confirmAction && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-stone-950/60 p-4 backdrop-blur-sm">
          <div className="w-full max-w-md rounded-3xl bg-white p-6 shadow-2xl space-y-4">
            <div className="flex items-start justify-between gap-2">
              <div>
                <h2 className="text-lg font-extrabold text-stone-900">{confirmAction.title}</h2>
                <p className="text-xs text-stone-500">
                  Order <span className="font-mono font-bold">{confirmAction.order.id}</span> ·{" "}
                  {confirmAction.order.customer.name} (
                  {formatINR(confirmAction.order.pricing.total_amount)})
                </p>
              </div>
              <button
                type="button"
                disabled={busyId === confirmAction.order.id}
                onClick={() => setConfirmAction(null)}
                className="rounded-lg p-1 text-stone-400 hover:bg-stone-100 disabled:opacity-40"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="rounded-2xl bg-stone-50 border border-stone-200 px-4 py-3 text-xs text-stone-700 leading-relaxed space-y-2">
              <div className="font-semibold text-stone-900">
                {confirmAction.order.status.replace(/_/g, " ")} →{" "}
                <span className="text-orange-600">
                  {confirmAction.targetStatus.replace(/_/g, " ")}
                </span>
              </div>
              <p>{confirmAction.description}</p>
            </div>

            <div className="flex gap-2.5 pt-1">
              <button
                type="button"
                disabled={busyId === confirmAction.order.id}
                onClick={() => setConfirmAction(null)}
                className="flex-1 rounded-xl border border-stone-200 py-2.5 text-xs font-bold text-stone-700 hover:bg-stone-50 disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={busyId === confirmAction.order.id}
                onClick={handleConfirmedStatusUpdate}
                className={`flex flex-1 items-center justify-center gap-1.5 rounded-xl py-2.5 text-xs font-extrabold text-white transition disabled:opacity-50 ${confirmAction.buttonClass}`}
              >
                {busyId === confirmAction.order.id && (
                  <Loader2 className="h-4 w-4 animate-spin" />
                )}
                {busyId === confirmAction.order.id ? "Updating…" : confirmAction.confirmLabel}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Rejection Reason Modal */}
      {rejectTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-stone-950/60 p-4 backdrop-blur-sm">
          <div className="w-full max-w-md rounded-3xl bg-white p-6 shadow-2xl space-y-4">
            <div className="flex items-start justify-between gap-2">
              <div>
                <h2 className="text-lg font-extrabold text-stone-900">Reject Order</h2>
                <p className="text-xs text-stone-500">
                  Order <span className="font-mono font-bold">{rejectTarget.id}</span> ·{" "}
                  {rejectTarget.customer.name} ({formatINR(rejectTarget.pricing.total_amount)})
                </p>
              </div>
              <button
                onClick={() => setRejectTarget(null)}
                className="rounded-lg p-1 text-stone-400 hover:bg-stone-100"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="space-y-2">
              <label className="block text-xs font-bold text-stone-700">
                Rejection reason (required — shown to the customer)
              </label>
              <textarea
                rows={3}
                value={rejectReason}
                onChange={(e) => {
                  setRejectReason(e.target.value);
                  if (rejectError) setRejectError(null);
                }}
                placeholder="Explain why the order cannot be accepted…"
                className="w-full rounded-xl border border-stone-200 px-3.5 py-2.5 text-sm outline-none focus:border-rose-400 focus:ring-2 focus:ring-rose-100"
              />
              <div className="flex flex-wrap gap-1.5">
                {REJECT_PRESETS.map((preset) => (
                  <button
                    key={preset}
                    type="button"
                    onClick={() => {
                      setRejectReason(preset);
                      setRejectError(null);
                    }}
                    className="rounded-full border border-stone-200 bg-stone-50 px-2.5 py-1 text-[10.5px] font-medium text-stone-600 hover:border-rose-300 hover:bg-rose-50 hover:text-rose-700"
                  >
                    {preset}
                  </button>
                ))}
              </div>
              {rejectError && (
                <div className="text-xs font-semibold text-rose-600">{rejectError}</div>
              )}
            </div>

            <div className="flex gap-2.5 pt-1">
              <button
                type="button"
                onClick={() => setRejectTarget(null)}
                disabled={busyId === rejectTarget.id}
                className="flex-1 rounded-xl border border-stone-200 py-2.5 text-xs font-bold text-stone-700 hover:bg-stone-50"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleRejectConfirm}
                disabled={busyId === rejectTarget.id}
                className="flex-1 rounded-xl bg-rose-600 py-2.5 text-xs font-extrabold text-white hover:bg-rose-700 disabled:opacity-50"
              >
                {busyId === rejectTarget.id ? "Rejecting…" : "Confirm Rejection"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
