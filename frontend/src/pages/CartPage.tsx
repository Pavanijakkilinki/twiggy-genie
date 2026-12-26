import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  AlertTriangle,
  Minus,
  Plus,
  ShoppingBag,
  Sparkles,
  Trash2,
} from "lucide-react";
import { OrderPreviewModal } from "../components/OrderPreviewModal";
import { useAuth } from "../context/AuthContext";
import { ApiError, api } from "../services/api";
import type { OrderPreview } from "../types/api";
import { formatINR } from "../utils/cuisineTheme";

export function CartPage() {
  const { user, cart, setCart, refreshCart, showToast } = useAuth();
  const navigate = useNavigate();
  const [busyId, setBusyId] = useState<number | null>(null);
  const [preview, setPreview] = useState<OrderPreview | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [placing, setPlacing] = useState(false);

  const [deliveryAddress, setDeliveryAddress] = useState(user?.delivery_address || "");
  const [deliveryCity, setDeliveryCity] = useState(user?.city || "");

  async function updateQty(itemId: number, nextQty: number) {
    setBusyId(itemId);
    try {
      const updated =
        nextQty <= 0
          ? await api.removeCartItem(itemId)
          : await api.updateCartItem(itemId, nextQty);
      setCart(updated);
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : "Update failed.", "error");
    } finally {
      setBusyId(null);
    }
  }

  async function handleClear() {
    try {
      const cleared = await api.clearCart();
      setCart(cleared);
      showToast("Cart cleared.", "info");
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : "Could not clear cart.", "error");
    }
  }

  async function handlePreview() {
    setPreviewing(true);
    try {
      const p = await api.previewOrder({
        delivery_address: deliveryAddress.trim() || undefined,
        delivery_city: deliveryCity.trim() || undefined,
      });
      setPreview(p);
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : "Could not generate preview.", "error");
    } finally {
      setPreviewing(false);
    }
  }

  async function handlePlaceOrder(confirmHighValue: boolean) {
    if (!preview) return;
    setPlacing(true);
    try {
      const order = await api.placeOrder(preview.confirmation_id, confirmHighValue);
      setPreview(null);
      await refreshCart();
      showToast(
        `Order ${order.id} placed! Your order has been sent to the restaurant. Waiting for confirmation.`,
        "success"
      );
      navigate("/orders");
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : "Failed to place order.", "error");
    } finally {
      setPlacing(false);
    }
  }

  if (!cart || cart.items.length === 0) {
    return (
      <div className="mx-auto max-w-lg py-16 text-center space-y-4">
        <div className="mx-auto flex h-20 w-20 items-center justify-center rounded-3xl bg-orange-100 text-orange-500">
          <ShoppingBag className="h-10 w-10" />
        </div>
        <h1 className="text-2xl font-extrabold text-stone-900">Your cart is empty</h1>
        <p className="text-sm text-stone-500">
          Explore restaurants or ask AI Genie to find something delicious for you!
        </p>
        <div className="flex justify-center gap-3 pt-2">
          <Link
            to="/restaurants"
            className="rounded-xl bg-orange-500 px-5 py-2.5 text-sm font-bold text-white hover:bg-orange-600"
          >
            Browse Restaurants
          </Link>
          <Link
            to="/genie"
            className="inline-flex items-center gap-1.5 rounded-xl border border-orange-200 bg-orange-50 px-5 py-2.5 text-sm font-bold text-orange-700 hover:bg-orange-100"
          >
            <Sparkles className="h-4 w-4" /> Ask AI Genie
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl sm:text-3xl font-extrabold text-stone-900">Your Cart</h1>
          <p className="text-sm text-stone-500">
            Ordering from{" "}
            <Link
              to={`/restaurants/${cart.restaurant_id}`}
              className="font-bold text-orange-600 hover:underline"
            >
              {cart.restaurant_name} ({cart.restaurant_id})
            </Link>
          </p>
        </div>
        <button
          onClick={handleClear}
          className="inline-flex items-center gap-1.5 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-bold text-rose-700 hover:bg-rose-100"
        >
          <Trash2 className="h-3.5 w-3.5" />
          Clear Cart
        </button>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Items */}
        <div className="lg:col-span-2 space-y-3">
          {cart.items.map((item) => (
            <div
              key={item.id}
              className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 rounded-2xl border border-orange-100 bg-white p-4 shadow-sm"
            >
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  <span
                    className={`rounded px-1.5 py-0.5 text-[10px] font-bold uppercase ${
                      item.veg_type === "veg"
                        ? "bg-emerald-100 text-emerald-700"
                        : item.veg_type === "egg"
                        ? "bg-amber-100 text-amber-700"
                        : "bg-rose-100 text-rose-700"
                    }`}
                  >
                    {item.veg_type}
                  </span>
                  {item.jain_friendly && (
                    <span className="rounded bg-yellow-100 px-1.5 py-0.5 text-[10px] font-bold text-yellow-800">
                      Jain
                    </span>
                  )}
                </div>
                <div className="text-base font-bold text-stone-900">{item.dish_name}</div>
                <div className="text-xs text-stone-500">
                  {formatINR(item.unit_price)} each • {item.prep_minutes} min prep
                </div>
              </div>

              <div className="flex items-center justify-between sm:justify-end gap-4">
                <div className="flex items-center gap-2 rounded-xl border border-stone-200 bg-stone-50 p-1">
                  <button
                    disabled={busyId === item.id}
                    onClick={() => updateQty(item.id, item.quantity - 1)}
                    className="flex h-7 w-7 items-center justify-center rounded-lg bg-white text-stone-700 shadow-sm hover:bg-orange-50 disabled:opacity-40"
                    aria-label="Decrease quantity"
                  >
                    <Minus className="h-3.5 w-3.5" />
                  </button>
                  <span className="w-6 text-center text-sm font-extrabold">{item.quantity}</span>
                  <button
                    disabled={busyId === item.id}
                    onClick={() => updateQty(item.id, item.quantity + 1)}
                    className="flex h-7 w-7 items-center justify-center rounded-lg bg-white text-stone-700 shadow-sm hover:bg-orange-50 disabled:opacity-40"
                    aria-label="Increase quantity"
                  >
                    <Plus className="h-3.5 w-3.5" />
                  </button>
                </div>

                <div className="w-20 text-right text-sm font-extrabold text-stone-900">
                  {formatINR(item.line_total)}
                </div>

                <button
                  disabled={busyId === item.id}
                  onClick={() => updateQty(item.id, 0)}
                  className="rounded-lg p-1.5 text-stone-400 hover:bg-rose-50 hover:text-rose-600"
                  aria-label="Remove item"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
            </div>
          ))}
        </div>

        {/* Summary Panel */}
        <div className="space-y-4">
          <div className="rounded-2xl border border-orange-100 bg-white p-5 shadow-sm space-y-4">
            <h2 className="text-base font-extrabold text-stone-900">Delivery Details</h2>
            <div className="space-y-2.5">
              <input
                type="text"
                value={deliveryAddress}
                onChange={(e) => setDeliveryAddress(e.target.value)}
                placeholder="Delivery address"
                className="w-full rounded-xl border border-stone-200 px-3 py-2 text-xs outline-none focus:border-orange-400"
              />
              <input
                type="text"
                value={deliveryCity}
                onChange={(e) => setDeliveryCity(e.target.value)}
                placeholder="City"
                className="w-full rounded-xl border border-stone-200 px-3 py-2 text-xs outline-none focus:border-orange-400"
              />
            </div>

            <div className="border-t border-stone-100 pt-4 space-y-2 text-sm">
              <div className="flex justify-between text-stone-600">
                <span>Subtotal</span>
                <span>{formatINR(cart.pricing.subtotal)}</span>
              </div>
              <div className="flex justify-between text-stone-600">
                <span>Delivery Fee</span>
                <span>{formatINR(cart.pricing.delivery_fee)}</span>
              </div>
              <div className="flex justify-between text-stone-600">
                <span>Platform Fee</span>
                <span>{formatINR(cart.pricing.platform_fee)}</span>
              </div>
              <div className="flex justify-between text-stone-600">
                <span>Taxes (5% GST)</span>
                <span>{formatINR(cart.pricing.taxes)}</span>
              </div>
              <div className="flex justify-between border-t border-stone-200 pt-2.5 text-base font-extrabold text-stone-900">
                <span>Total</span>
                <span className="text-orange-600">{formatINR(cart.pricing.total_amount)}</span>
              </div>
            </div>

            {cart.pricing.requires_high_value_confirmation && (
              <div className="flex items-start gap-2 rounded-xl bg-amber-50 border border-amber-200 p-3 text-xs text-amber-900">
                <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600 mt-0.5" />
                Orders above ₹{cart.pricing.high_value_threshold} require extra confirmation at checkout.
              </div>
            )}

            <button
              onClick={handlePreview}
              disabled={previewing}
              className="w-full rounded-xl bg-gradient-to-r from-orange-500 to-rose-500 py-3 text-sm font-extrabold text-white shadow-lg shadow-orange-200 transition hover:brightness-105 disabled:opacity-60"
            >
              {previewing ? "Generating Preview..." : "Preview Order & Checkout"}
            </button>
          </div>
        </div>
      </div>

      {preview && (
        <OrderPreviewModal
          preview={preview}
          placing={placing}
          onConfirm={handlePlaceOrder}
          onClose={() => setPreview(null)}
        />
      )}
    </div>
  );
}
