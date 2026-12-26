import { Link } from "react-router-dom";
import { Clock, MapPin, ShieldAlert, Star } from "lucide-react";
import type { Restaurant } from "../types/api";
import { getCuisineTheme, PRICE_BAND_LABELS } from "../utils/cuisineTheme";

export function RestaurantCard({ restaurant }: { restaurant: Restaurant }) {
  const theme = getCuisineTheme(restaurant.cuisine);

  return (
    <Link
      to={`/restaurants/${restaurant.id}`}
      className="group flex flex-col overflow-hidden rounded-2xl border border-orange-100/80 bg-white shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:shadow-xl hover:shadow-orange-200/40"
    >
      {/* Cuisine Banner */}
      <div
        className={`relative flex h-36 items-end justify-between bg-gradient-to-br ${theme.gradient} p-4`}
      >
        <div className="absolute inset-0 bg-[radial-gradient(circle_at_top_right,rgba(255,255,255,0.28),transparent_55%)]" />
        <div className="relative z-10 flex items-center gap-2">
          <span
            className={`rounded-full px-2.5 py-1 text-[11px] font-bold shadow-sm ${
              restaurant.is_open
                ? "bg-emerald-500 text-white"
                : "bg-stone-800/90 text-stone-200"
            }`}
          >
            {restaurant.is_open ? "Open Now" : "Closed"}
          </span>
          {restaurant.potential_injection_detected && (
            <span
              title="Catalog description flagged as untrusted text by safety guardrails"
              className="flex items-center gap-1 rounded-full bg-amber-100 px-2 py-1 text-[10px] font-bold text-amber-800 shadow-sm"
            >
              <ShieldAlert className="h-3 w-3" />
              Untrusted Text
            </span>
          )}
        </div>
        <div className="relative z-10 text-5xl drop-shadow-md transition-transform duration-200 group-hover:scale-110">
          {theme.emoji}
        </div>
      </div>

      {/* Content */}
      <div className="flex flex-1 flex-col p-4">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <h3 className="truncate text-base font-bold text-stone-900 group-hover:text-orange-600 transition-colors">
              {restaurant.name}
            </h3>
            <p className="text-xs font-medium text-stone-500">
              {restaurant.cuisine} • {restaurant.id}
            </p>
          </div>
          {restaurant.rating !== null && (
            <div className="flex shrink-0 items-center gap-1 rounded-lg bg-emerald-600 px-2 py-1 text-xs font-bold text-white">
              <Star className="h-3 w-3 fill-white" />
              {restaurant.rating.toFixed(1)}
            </div>
          )}
        </div>

        <p className="mt-2 line-clamp-2 text-xs text-stone-500 leading-relaxed">
          {restaurant.description || theme.tagline}
        </p>

        <div className="mt-auto flex items-center justify-between border-t border-stone-100 pt-3 mt-4 text-xs text-stone-600">
          <span className="flex items-center gap-1 font-medium">
            <MapPin className="h-3.5 w-3.5 text-orange-500" />
            {restaurant.city}
          </span>
          <span className="flex items-center gap-1 font-medium">
            <Clock className="h-3.5 w-3.5 text-orange-500" />
            {restaurant.estimated_eta_minutes ? `${restaurant.estimated_eta_minutes} min` : restaurant.open_hours || "—"}
          </span>
          <span className="rounded-md bg-orange-50 px-2 py-0.5 text-[11px] font-bold text-orange-700">
            {restaurant.price_band ? PRICE_BAND_LABELS[restaurant.price_band] || restaurant.price_band : "—"}
          </span>
        </div>
      </div>
    </Link>
  );
}
