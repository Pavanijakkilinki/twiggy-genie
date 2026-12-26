import { useEffect, useState } from "react";
import { Filter, Search, X } from "lucide-react";
import { RestaurantCard } from "../components/RestaurantCard";
import { useAuth } from "../context/AuthContext";
import { api } from "../services/api";
import type { Restaurant } from "../types/api";
import { CITIES, CUISINES } from "../utils/cuisineTheme";

export function RestaurantsPage() {
  const { user } = useAuth();
  const [restaurants, setRestaurants] = useState<Restaurant[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [name, setName] = useState("");
  const [city, setCity] = useState(user?.city || "");
  const [cuisine, setCuisine] = useState("");
  const [minRating, setMinRating] = useState("");
  const [priceBand, setPriceBand] = useState("");
  const [onlyOpen, setOnlyOpen] = useState(false);

  async function fetchRestaurants() {
    setLoading(true);
    setError(null);
    try {
      const res = await api.listRestaurants({
        name: name.trim() || undefined,
        city: city || undefined,
        cuisine: cuisine || undefined,
        min_rating: minRating ? Number(minRating) : undefined,
        price_band: priceBand || undefined,
        is_open: onlyOpen ? true : undefined,
        limit: 120,
      });
      setRestaurants(res.items);
      setTotal(res.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load restaurants.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    fetchRestaurants();
  }, [city, cuisine, minRating, priceBand, onlyOpen]);

  function resetFilters() {
    setName("");
    setCity("");
    setCuisine("");
    setMinRating("");
    setPriceBand("");
    setOnlyOpen(false);
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl sm:text-3xl font-extrabold text-stone-900">
            Explore Restaurants
          </h1>
          <p className="text-sm text-stone-500">
            Showing <span className="font-bold text-stone-800">{total}</span> real restaurants from
            Twiggy Genie catalog
          </p>
        </div>
        <button
          onClick={resetFilters}
          className="inline-flex items-center gap-1.5 self-start rounded-xl border border-stone-200 bg-white px-3 py-2 text-xs font-bold text-stone-600 hover:bg-stone-50"
        >
          <X className="h-3.5 w-3.5" />
          Reset Filters
        </button>
      </div>

      {/* Filters Panel */}
      <div className="rounded-2xl border border-orange-100 bg-white p-4 shadow-sm space-y-3">
        <div className="flex gap-2">
          <div className="relative flex-1">
            <Search className="absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-stone-400" />
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && fetchRestaurants()}
              placeholder="Search restaurant name (e.g., Dosa Express, Royal Point)..."
              className="w-full rounded-xl border border-stone-200 pl-10 pr-4 py-2.5 text-sm outline-none focus:border-orange-400 focus:ring-2 focus:ring-orange-100"
            />
          </div>
          <button
            onClick={fetchRestaurants}
            className="rounded-xl bg-orange-500 px-5 py-2.5 text-sm font-bold text-white hover:bg-orange-600 transition"
          >
            Search
          </button>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5 items-center">
          <select
            value={city}
            onChange={(e) => setCity(e.target.value)}
            className="rounded-xl border border-stone-200 px-3 py-2 text-xs font-semibold outline-none focus:border-orange-400"
          >
            <option value="">All Cities</option>
            {CITIES.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>

          <select
            value={cuisine}
            onChange={(e) => setCuisine(e.target.value)}
            className="rounded-xl border border-stone-200 px-3 py-2 text-xs font-semibold outline-none focus:border-orange-400"
          >
            <option value="">All Cuisines</option>
            {CUISINES.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>

          <select
            value={minRating}
            onChange={(e) => setMinRating(e.target.value)}
            className="rounded-xl border border-stone-200 px-3 py-2 text-xs font-semibold outline-none focus:border-orange-400"
          >
            <option value="">Any Rating</option>
            <option value="3.5">3.5+ ★</option>
            <option value="4.0">4.0+ ★</option>
            <option value="4.5">4.5+ ★</option>
          </select>

          <select
            value={priceBand}
            onChange={(e) => setPriceBand(e.target.value)}
            className="rounded-xl border border-stone-200 px-3 py-2 text-xs font-semibold outline-none focus:border-orange-400"
          >
            <option value="">Any Price Band</option>
            <option value="1">₹ Budget (1)</option>
            <option value="2">₹₹ Moderate (2)</option>
            <option value="3">₹₹₹ Premium (3)</option>
          </select>

          <label className="flex items-center justify-center gap-2 rounded-xl border border-stone-200 px-3 py-2 text-xs font-bold text-stone-700 cursor-pointer hover:bg-orange-50">
            <input
              type="checkbox"
              checked={onlyOpen}
              onChange={(e) => setOnlyOpen(e.target.checked)}
              className="rounded border-stone-300 text-orange-500 focus:ring-orange-400"
            />
            Open Only
          </label>
        </div>
      </div>

      {error && (
        <div className="rounded-2xl border border-rose-200 bg-rose-50 p-4 text-sm font-semibold text-rose-700">
          {error}
        </div>
      )}

      {loading ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-5">
          {[1, 2, 3, 4, 5, 6].map((n) => (
            <div key={n} className="h-72 animate-pulse rounded-2xl bg-orange-100/60" />
          ))}
        </div>
      ) : restaurants.length === 0 ? (
        <div className="flex flex-col items-center justify-center rounded-3xl border border-dashed border-stone-300 bg-white py-16 text-center">
          <Filter className="h-10 w-10 text-stone-300 mb-3" />
          <div className="text-base font-bold text-stone-700">No restaurants match your filters</div>
          <p className="mt-1 text-xs text-stone-500">Try clearing a filter or changing the city.</p>
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-5">
          {restaurants.map((rest) => (
            <RestaurantCard key={rest.id} restaurant={rest} />
          ))}
        </div>
      )}
    </div>
  );
}
