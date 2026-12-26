import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowRight, PackageCheck, ShieldCheck, ShoppingBag, Sparkles, Store } from "lucide-react";
import { RestaurantCard } from "../components/RestaurantCard";
import { useAuth } from "../context/AuthContext";
import { api } from "../services/api";
import type { Order, Restaurant } from "../types/api";
import { formatINR } from "../utils/cuisineTheme";

const QUICK_PROMPTS = [
  "Find top-rated open restaurants in my city under ₹400",
  "Show me safe dishes from R001",
  "What is in my cart right now?",
  "Preview my order with delivery ETA",
];

export function HomePage() {
  const { user, cart } = useAuth();
  const navigate = useNavigate();
  const [restaurants, setRestaurants] = useState<Restaurant[]>([]);
  const [totalRestaurants, setTotalRestaurants] = useState(0);
  const [orders, setOrders] = useState<Order[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    async function load() {
      try {
        const [restRes, ordersRes] = await Promise.all([
          api.listRestaurants({ city: user?.city || undefined, is_open: true, limit: 6 }),
          api.listOrders(),
        ]);
        setRestaurants(restRes.items);
        setTotalRestaurants(restRes.total);
        setOrders(ordersRes);
      } finally {
        setLoading(false);
      }
    }
    load();
  }, [user?.city]);

  const activeOrders = orders.filter((o) => !["DELIVERED", "CANCELLED"].includes(o.status)).length;

  return (
    <div className="space-y-8">
      {/* Hero Banner */}
      <section className="relative overflow-hidden rounded-3xl bg-gradient-to-r from-orange-500 via-amber-500 to-rose-500 p-7 sm:p-10 text-white shadow-xl shadow-orange-200/60">
        <div className="absolute -right-12 -top-12 h-64 w-64 rounded-full bg-white/15 blur-2xl" />
        <div className="absolute bottom-0 right-24 h-40 w-40 rounded-full bg-yellow-300/20 blur-2xl" />
        <div className="relative z-10 max-w-2xl space-y-4">
          <div className="inline-flex items-center gap-2 rounded-full bg-white/20 px-3 py-1 text-xs font-bold backdrop-blur-sm">
            <Sparkles className="h-3.5 w-3.5" />
            Powered by Groq + Model Context Protocol (MCP)
          </div>
          <h1 className="text-3xl sm:text-4xl font-extrabold tracking-tight leading-tight">
            Hungry, {user?.name?.split(" ")[0] || "foodie"}? <br />
            Let <span className="text-yellow-100">AI Genie</span> build your meal.
          </h1>
          <p className="text-sm sm:text-base text-orange-50/95">
            Your <span className="font-bold uppercase">{user?.diet}</span> profile
            {user?.allergens?.length ? ` (no ${user.allergens.join(", ")})` : ""} is strictly
            enforced at the backend & MCP level.
          </p>
          <div className="flex flex-wrap gap-3 pt-2">
            <Link
              to="/genie"
              className="inline-flex items-center gap-2 rounded-xl bg-stone-950 px-5 py-3 text-sm font-bold text-white shadow-lg transition hover:bg-stone-800"
            >
              <Sparkles className="h-4 w-4 text-amber-400" />
              Chat with AI Genie
            </Link>
            <Link
              to="/restaurants"
              className="inline-flex items-center gap-2 rounded-xl bg-white/20 px-5 py-3 text-sm font-bold text-white backdrop-blur-sm transition hover:bg-white/30"
            >
              Browse Restaurants
              <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
        </div>
      </section>

      {/* Stats Grid */}
      <section className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="rounded-2xl border border-orange-100 bg-white p-5 shadow-sm">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-orange-100 text-orange-600 mb-3">
            <Store className="h-5 w-5" />
          </div>
          <div className="text-2xl font-extrabold text-stone-900">{totalRestaurants}</div>
          <div className="text-xs font-medium text-stone-500">
            Open in {user?.city || "all cities"}
          </div>
        </div>
        <div className="rounded-2xl border border-orange-100 bg-white p-5 shadow-sm">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-emerald-100 text-emerald-600 mb-3">
            <ShieldCheck className="h-5 w-5" />
          </div>
          <div className="text-2xl font-extrabold capitalize text-stone-900">{user?.diet}</div>
          <div className="text-xs font-medium text-stone-500">
            {user?.allergens?.length ? `${user.allergens.length} allergen(s) blocked` : "Safety guardrails active"}
          </div>
        </div>
        <div className="rounded-2xl border border-orange-100 bg-white p-5 shadow-sm">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-amber-100 text-amber-600 mb-3">
            <ShoppingBag className="h-5 w-5" />
          </div>
          <div className="text-2xl font-extrabold text-stone-900">
            {formatINR(cart?.pricing.total_amount ?? 0)}
          </div>
          <div className="text-xs font-medium text-stone-500">
            {cart?.item_count ?? 0} item(s) in cart
          </div>
        </div>
        <div className="rounded-2xl border border-orange-100 bg-white p-5 shadow-sm">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-rose-100 text-rose-600 mb-3">
            <PackageCheck className="h-5 w-5" />
          </div>
          <div className="text-2xl font-extrabold text-stone-900">{activeOrders}</div>
          <div className="text-xs font-medium text-stone-500">
            Active ({orders.length} total) orders
          </div>
        </div>
      </section>

      {/* Quick AI Genie Prompts */}
      <section className="rounded-2xl border border-orange-100 bg-white p-5 shadow-sm">
        <div className="mb-3 flex items-center gap-2 text-sm font-extrabold text-stone-900">
          <Sparkles className="h-4 w-4 text-orange-500" />
          Try asking AI Genie
        </div>
        <div className="flex flex-wrap gap-2">
          {QUICK_PROMPTS.map((prompt) => (
            <button
              key={prompt}
              onClick={() => navigate(`/genie?prompt=${encodeURIComponent(prompt)}`)}
              className="rounded-full border border-orange-200 bg-orange-50 px-3.5 py-2 text-xs font-semibold text-orange-800 transition hover:bg-orange-100"
            >
              “{prompt}”
            </button>
          ))}
        </div>
      </section>

      {/* Featured Open Restaurants */}
      <section className="space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-xl font-extrabold text-stone-900">
              Top Rated in {user?.city || "Your Area"}
            </h2>
            <p className="text-xs text-stone-500">Loaded live from the SQLite database</p>
          </div>
          <Link
            to="/restaurants"
            className="inline-flex items-center gap-1 text-sm font-bold text-orange-600 hover:text-orange-700"
          >
            View all <ArrowRight className="h-4 w-4" />
          </Link>
        </div>

        {loading ? (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-5">
            {[1, 2, 3].map((n) => (
              <div key={n} className="h-72 animate-pulse rounded-2xl bg-orange-100/60" />
            ))}
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-5">
            {restaurants.map((rest) => (
              <RestaurantCard key={rest.id} restaurant={rest} />
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
