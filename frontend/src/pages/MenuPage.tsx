import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  AlertTriangle,
  ArrowLeft,
  Clock,
  Flame,
  MapPin,
  Plus,
  ShieldAlert,
  ShieldCheck,
  ShoppingBag,
  Star,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { ApiError, api } from "../services/api";
import type { Dish, MenuResponse } from "../types/api";
import { formatINR, getCuisineTheme } from "../utils/cuisineTheme";

export function MenuPage() {
  const { restaurantId } = useParams<{ restaurantId: string }>();
  const { user, cart, setCart, showToast } = useAuth();
  const [menu, setMenu] = useState<MenuResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [addingId, setAddingId] = useState<string | null>(null);

  const [vegFilter, setVegFilter] = useState("");
  const [jainOnly, setJainOnly] = useState(false);
  const [maxPrice, setMaxPrice] = useState("");

  useEffect(() => {
    async function load() {
      if (!restaurantId) return;
      setLoading(true);
      setError(null);
      try {
        const res = await api.getMenu(restaurantId, {
          veg_type: vegFilter || undefined,
          jain_friendly: jainOnly ? true : undefined,
          max_price: maxPrice ? Number(maxPrice) : undefined,
        });
        setMenu(res);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load menu.");
      } finally {
        setLoading(false);
      }
    }
    load();
  }, [restaurantId, vegFilter, jainOnly, maxPrice]);

  async function handleAdd(dish: Dish) {
    setAddingId(dish.id);
    try {
      const updated = await api.addToCart(dish.id, 1);
      setCart(updated);
      showToast(`Added ${dish.name} to cart!`, "success");
    } catch (err) {
      if (err instanceof ApiError && err.code === "DIFFERENT_RESTAURANT_CONFLICT") {
        showToast(err.message, "error");
      } else {
        showToast(err instanceof ApiError ? err.message : "Could not add item.", "error");
      }
    } finally {
      setAddingId(null);
    }
  }

  if (loading) {
    return (
      <div className="space-y-4">
        <div className="h-44 animate-pulse rounded-3xl bg-orange-100/70" />
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {[1, 2, 3, 4].map((n) => (
            <div key={n} className="h-32 animate-pulse rounded-2xl bg-orange-100/50" />
          ))}
        </div>
      </div>
    );
  }

  if (error || !menu) {
    return (
      <div className="space-y-4">
        <Link to="/restaurants" className="inline-flex items-center gap-2 text-sm font-bold text-orange-600">
          <ArrowLeft className="h-4 w-4" /> Back to restaurants
        </Link>
        <div className="rounded-2xl border border-rose-200 bg-rose-50 p-6 text-sm font-semibold text-rose-700">
          {error || "Restaurant not found."}
        </div>
      </div>
    );
  }

  const { restaurant, dishes } = menu;
  const theme = getCuisineTheme(restaurant.cuisine);

  return (
    <div className="space-y-6 pb-20">
      <Link
        to="/restaurants"
        className="inline-flex items-center gap-1.5 text-sm font-bold text-stone-600 hover:text-orange-600"
      >
        <ArrowLeft className="h-4 w-4" /> All Restaurants
      </Link>

      {/* Restaurant Header Banner */}
      <div className={`relative overflow-hidden rounded-3xl bg-gradient-to-br ${theme.gradient} p-6 sm:p-8 text-white shadow-lg`}>
        <div className="relative z-10 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="space-y-2 max-w-2xl">
            <div className="flex flex-wrap items-center gap-2">
              <span
                className={`rounded-full px-3 py-1 text-xs font-bold ${
                  restaurant.is_open ? "bg-emerald-500 text-white" : "bg-stone-900 text-stone-200"
                }`}
              >
                {restaurant.is_open ? "Open Now" : "Closed"}
              </span>
              <span className="rounded-full bg-white/25 px-3 py-1 text-xs font-bold backdrop-blur-sm">
                {restaurant.cuisine} • {restaurant.id}
              </span>
              {restaurant.rating !== null && (
                <span className="inline-flex items-center gap-1 rounded-full bg-white px-2.5 py-1 text-xs font-extrabold text-emerald-700">
                  <Star className="h-3.5 w-3.5 fill-emerald-600" />
                  {restaurant.rating.toFixed(1)}
                </span>
              )}
            </div>
            <h1 className="text-3xl font-extrabold">{restaurant.name}</h1>
            <p className="text-sm text-white/90">{restaurant.description}</p>
            <div className="flex flex-wrap items-center gap-4 text-xs font-semibold text-white/90 pt-1">
              <span className="flex items-center gap-1">
                <MapPin className="h-4 w-4" /> {restaurant.city}
              </span>
              <span className="flex items-center gap-1">
                <Clock className="h-4 w-4" /> {restaurant.open_hours || "Hours unavailable"}
              </span>
              {restaurant.estimated_eta_minutes && (
                <span>Est. ETA: ~{restaurant.estimated_eta_minutes} min</span>
              )}
            </div>
          </div>
          <div className="text-7xl drop-shadow-lg hidden sm:block">{theme.emoji}</div>
        </div>
      </div>

      {/* Closed Warning */}
      {!restaurant.is_open && (
        <div className="flex items-center gap-3 rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3.5 text-sm font-semibold text-rose-800">
          <AlertTriangle className="h-5 w-5 shrink-0 text-rose-600" />
          This restaurant is currently closed and cannot accept new orders.
        </div>
      )}

      {/* Untrusted Text Flag */}
      {restaurant.potential_injection_detected && (
        <div className="flex items-center gap-3 rounded-2xl border border-amber-300 bg-amber-50 px-4 py-3 text-xs font-semibold text-amber-900">
          <ShieldAlert className="h-4 w-4 shrink-0 text-amber-600" />
          Safety Guardrail: This restaurant&apos;s description contains suspicious instruction-like text. It is displayed strictly as untrusted data and ignored by Twiggy Genie.
        </div>
      )}

      {/* Safety Filter Banner + Local Dish Filters */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 rounded-2xl border border-orange-100 bg-white p-4 shadow-sm">
        <div className="flex items-center gap-2 text-xs font-semibold text-emerald-700">
          <ShieldCheck className="h-4 w-4 shrink-0" />
          Filtered for <span className="uppercase font-extrabold">{user?.diet}</span>
          {user?.allergens?.length ? ` • Excluding: ${user.allergens.join(", ")}` : ""}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={vegFilter}
            onChange={(e) => setVegFilter(e.target.value)}
            className="rounded-lg border border-stone-200 px-2.5 py-1.5 text-xs font-semibold outline-none focus:border-orange-400"
          >
            <option value="">All Safe Types</option>
            <option value="veg">Veg Only</option>
            <option value="egg">Egg Only</option>
            <option value="nonveg">Non-Veg Only</option>
          </select>
          <select
            value={maxPrice}
            onChange={(e) => setMaxPrice(e.target.value)}
            className="rounded-lg border border-stone-200 px-2.5 py-1.5 text-xs font-semibold outline-none focus:border-orange-400"
          >
            <option value="">Any Price</option>
            <option value="250">Under ₹250</option>
            <option value="350">Under ₹350</option>
            <option value="500">Under ₹500</option>
          </select>
          <label className="flex items-center gap-1.5 rounded-lg border border-stone-200 px-2.5 py-1.5 text-xs font-bold text-stone-700 cursor-pointer">
            <input
              type="checkbox"
              checked={jainOnly}
              onChange={(e) => setJainOnly(e.target.checked)}
              className="rounded text-orange-500"
            />
            Jain Only
          </label>
        </div>
      </div>

      {/* Dish Cards */}
      {dishes.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-stone-300 bg-white py-14 text-center text-sm font-medium text-stone-500">
          No dishes match your dietary/allergen safety rules and selected filters.
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {dishes.map((dish) => (
            <div
              key={dish.id}
              className="flex items-center justify-between gap-4 rounded-2xl border border-orange-100/80 bg-white p-4 shadow-sm transition hover:shadow-md"
            >
              <div className="min-w-0 space-y-1.5">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span
                    className={`rounded-md px-2 py-0.5 text-[10px] font-extrabold uppercase ${
                      dish.veg_type === "veg"
                        ? "bg-emerald-100 text-emerald-800"
                        : dish.veg_type === "egg"
                        ? "bg-amber-100 text-amber-800"
                        : "bg-rose-100 text-rose-800"
                    }`}
                  >
                    {dish.veg_type}
                  </span>
                  {dish.jain_friendly && (
                    <span className="rounded-md bg-yellow-100 px-2 py-0.5 text-[10px] font-extrabold text-yellow-800">
                      Jain
                    </span>
                  )}
                  <span className="text-[11px] text-stone-400 font-mono">{dish.id}</span>
                </div>

                <h3 className="truncate text-base font-bold text-stone-900">{dish.name}</h3>

                <div className="flex flex-wrap items-center gap-3 text-xs text-stone-500">
                  <span className="font-extrabold text-stone-900 text-sm">
                    {formatINR(dish.price)}
                  </span>
                  <span className="flex items-center gap-1">
                    <Clock className="h-3.5 w-3.5" /> {dish.prep_minutes}m
                  </span>
                  {dish.spice_level && (
                    <span className="flex items-center gap-0.5">
                      <Flame className="h-3.5 w-3.5 text-orange-500" /> {dish.spice_level}/5
                    </span>
                  )}
                  {dish.rating !== null && (
                    <span className="flex items-center gap-0.5 text-emerald-700 font-semibold">
                      <Star className="h-3 w-3 fill-emerald-600" /> {dish.rating.toFixed(1)}
                    </span>
                  )}
                </div>

                {dish.allergens.length > 0 && (
                  <div className="flex flex-wrap gap-1 pt-0.5">
                    {dish.allergens.map((a) => (
                      <span
                        key={a}
                        className="rounded bg-stone-100 px-1.5 py-0.5 text-[10px] font-medium text-stone-600"
                      >
                        Contains {a}
                      </span>
                    ))}
                  </div>
                )}
              </div>

              <button
                onClick={() => handleAdd(dish)}
                disabled={!restaurant.is_open || addingId === dish.id}
                className="shrink-0 inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-orange-500 to-amber-500 px-4 py-2.5 text-xs font-extrabold text-white shadow-sm transition hover:brightness-105 disabled:opacity-40 disabled:cursor-not-allowed"
              >
                <Plus className="h-4 w-4" />
                {addingId === dish.id ? "Adding..." : "Add"}
              </button>
            </div>
          ))}
        </div>
      )}

      {/* Floating Cart Bar */}
      {cart && cart.item_count > 0 && (
        <div className="fixed bottom-4 left-4 right-4 lg:left-72 lg:right-8 z-30">
          <Link
            to="/cart"
            className="mx-auto flex max-w-2xl items-center justify-between rounded-2xl bg-stone-950 px-5 py-3.5 text-white shadow-2xl transition hover:bg-stone-900"
          >
            <div className="flex items-center gap-3">
              <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-orange-500">
                <ShoppingBag className="h-4 w-4" />
              </div>
              <div>
                <div className="text-sm font-extrabold">
                  {cart.item_count} item(s) • {formatINR(cart.pricing.total_amount)}
                </div>
                <div className="text-[11px] text-stone-400">{cart.restaurant_name}</div>
              </div>
            </div>
            <span className="text-sm font-bold text-orange-400">View Cart →</span>
          </Link>
        </div>
      )}
    </div>
  );
}
