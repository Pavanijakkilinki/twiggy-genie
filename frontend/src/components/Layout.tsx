import React, { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import {
  ChefHat,
  Home,
  LogOut,
  Menu,
  PackageCheck,
  ShoppingBag,
  Sparkles,
  Store,
  User,
  X,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";

const NAV_ITEMS = [
  { to: "/", label: "Dashboard", icon: Home },
  { to: "/restaurants", label: "Restaurants", icon: Store },
  { to: "/genie", label: "AI Genie", icon: Sparkles, highlight: true },
  { to: "/cart", label: "Cart", icon: ShoppingBag, showCartBadge: true },
  { to: "/orders", label: "My Orders", icon: PackageCheck },
  { to: "/profile", label: "Profile", icon: User },
];

export function Layout({ children }: { children: React.ReactNode }) {
  const { user, cart, logout } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const [mobileOpen, setMobileOpen] = useState(false);

  const itemCount = cart?.item_count ?? 0;

  const dietBadgeColor =
    user?.diet === "veg"
      ? "bg-emerald-500/20 text-emerald-300 border-emerald-500/30"
      : user?.diet === "jain"
      ? "bg-amber-500/20 text-amber-300 border-amber-500/30"
      : user?.diet === "eggetarian"
      ? "bg-yellow-500/20 text-yellow-300 border-yellow-500/30"
      : "bg-rose-500/20 text-rose-300 border-rose-500/30";

  const sidebarContent = (
    <div className="flex h-full flex-col bg-stone-950 text-stone-100">
      {/* Brand */}
      <div className="flex items-center justify-between px-5 py-5 border-b border-stone-800/80">
        <Link to="/" className="flex items-center gap-3" onClick={() => setMobileOpen(false)}>
          <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-gradient-to-br from-orange-500 via-amber-500 to-rose-500 shadow-lg shadow-orange-950/40">
            <ChefHat className="h-5 w-5 text-white" />
          </div>
          <div>
            <div className="text-lg font-extrabold tracking-tight text-white">
              Twiggy <span className="text-orange-400">Genie</span>
            </div>
            <div className="text-[11px] font-medium text-stone-400">AI Food Ordering</div>
          </div>
        </Link>
        <button
          onClick={() => setMobileOpen(false)}
          className="lg:hidden rounded-lg p-1.5 text-stone-400 hover:bg-stone-800 hover:text-white"
          aria-label="Close navigation"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      {/* Navigation */}
      <nav className="flex-1 space-y-1.5 px-3 py-5 overflow-y-auto">
        {NAV_ITEMS.map(({ to, label, icon: Icon, highlight, showCartBadge }) => {
          const active =
            to === "/" ? location.pathname === "/" : location.pathname.startsWith(to);
          return (
            <Link
              key={to}
              to={to}
              onClick={() => setMobileOpen(false)}
              className={`flex items-center justify-between rounded-xl px-3.5 py-2.5 text-sm font-semibold transition-all ${
                active
                  ? highlight
                    ? "bg-gradient-to-r from-orange-500 to-rose-500 text-white shadow-md shadow-orange-950/40"
                    : "bg-orange-500/15 text-orange-400 border border-orange-500/30"
                  : highlight
                  ? "text-amber-300 hover:bg-stone-800/80"
                  : "text-stone-300 hover:bg-stone-800/80 hover:text-white"
              }`}
            >
              <span className="flex items-center gap-3">
                <Icon className="h-4 w-4" />
                {label}
              </span>
              {showCartBadge && itemCount > 0 && (
                <span className="flex h-5 min-w-[20px] items-center justify-center rounded-full bg-orange-500 px-1.5 text-[11px] font-bold text-white">
                  {itemCount}
                </span>
              )}
              {highlight && !active && (
                <span className="rounded-full bg-amber-400/20 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide text-amber-300">
                  MCP
                </span>
              )}
            </Link>
          );
        })}
      </nav>

      {/* User Card */}
      {user && (
        <div className="border-t border-stone-800/80 p-4 space-y-3">
          <div className="rounded-xl bg-stone-900/90 p-3 border border-stone-800">
            <div className="flex items-center justify-between gap-2">
              <div className="min-w-0">
                <div className="truncate text-sm font-bold text-white">{user.name}</div>
                <div className="truncate text-xs text-stone-400">{user.city || "Set city"}</div>
              </div>
              <span
                className={`shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-bold uppercase ${dietBadgeColor}`}
              >
                {user.diet}
              </span>
            </div>
            {user.allergens.length > 0 && (
              <div className="mt-2 flex flex-wrap gap-1">
                {user.allergens.map((a) => (
                  <span
                    key={a}
                    className="rounded-md bg-rose-500/15 px-1.5 py-0.5 text-[10px] font-medium text-rose-300"
                  >
                    No {a}
                  </span>
                ))}
              </div>
            )}
          </div>
          <button
            onClick={() => {
              logout();
              navigate("/auth");
            }}
            className="flex w-full items-center justify-center gap-2 rounded-xl border border-stone-800 py-2 text-xs font-semibold text-stone-300 transition hover:bg-rose-500/15 hover:text-rose-300 hover:border-rose-500/30"
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign Out
          </button>
        </div>
      )}
    </div>
  );

  return (
    <div className="flex min-h-screen bg-[#FFFBF5]">
      {/* Desktop Sidebar */}
      <aside className="hidden lg:fixed lg:inset-y-0 lg:flex lg:w-64 lg:flex-col z-30">
        {sidebarContent}
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-stone-950/60 backdrop-blur-sm"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="relative flex w-64 max-w-[80vw] flex-col z-10">
            {sidebarContent}
          </aside>
        </div>
      )}

      {/* Main Content */}
      <div className="flex flex-1 flex-col lg:pl-64 min-w-0">
        {/* Mobile Header */}
        <header className="sticky top-0 z-20 flex items-center justify-between border-b border-orange-100 bg-white/90 px-4 py-3 backdrop-blur-md lg:hidden">
          <button
            onClick={() => setMobileOpen(true)}
            className="rounded-xl p-2 text-stone-700 hover:bg-orange-50"
            aria-label="Open navigation"
          >
            <Menu className="h-5 w-5" />
          </button>
          <Link to="/" className="flex items-center gap-2 font-extrabold text-stone-900">
            <ChefHat className="h-5 w-5 text-orange-500" />
            Twiggy <span className="text-orange-500">Genie</span>
          </Link>
          <Link
            to="/cart"
            className="relative rounded-xl p-2 text-stone-700 hover:bg-orange-50"
            aria-label="Cart"
          >
            <ShoppingBag className="h-5 w-5" />
            {itemCount > 0 && (
              <span className="absolute -right-0.5 -top-0.5 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-orange-500 px-1 text-[10px] font-bold text-white">
                {itemCount}
              </span>
            )}
          </Link>
        </header>

        <main className="flex-1 px-4 py-6 sm:px-6 lg:px-8 max-w-7xl w-full mx-auto">
          {children}
        </main>
      </div>
    </div>
  );
}
