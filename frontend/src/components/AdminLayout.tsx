import React, { useEffect, useState } from "react";
import { Link, NavLink, useNavigate } from "react-router-dom";
import {
  ClipboardCheck,
  LayoutDashboard,
  LogOut,
  Menu,
  ShieldCheck,
  Store,
  Users,
  X,
} from "lucide-react";
import { adminApi, getStoredAdminToken, setStoredAdminToken } from "../services/api";

interface AdminLayoutProps {
  title: string;
  subtitle?: string;
  actions?: React.ReactNode;
  children: React.ReactNode;
}

const NAV_ITEMS = [
  { to: "/admin/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { to: "/admin/owner-requests", label: "Owner Requests", icon: ClipboardCheck },
  { to: "/admin/owners", label: "Owner Management", icon: Users },
];

export function AdminLayout({ title, subtitle, actions, children }: AdminLayoutProps) {
  const navigate = useNavigate();
  const [adminEmail, setAdminEmail] = useState<string>("");
  const [checking, setChecking] = useState(true);
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    const token = getStoredAdminToken();
    if (!token) {
      navigate("/admin/login", { replace: true });
      return;
    }
    let cancelled = false;
    adminApi
      .me()
      .then((res) => {
        if (!cancelled) {
          setAdminEmail(res.email);
          setChecking(false);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setStoredAdminToken(null);
          navigate("/admin/login", { replace: true });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [navigate]);

  function handleLogout() {
    setStoredAdminToken(null);
    navigate("/admin/login", { replace: true });
  }

  if (checking) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-stone-950 text-stone-200">
        <div className="flex items-center gap-3 text-sm font-semibold">
          <div className="h-6 w-6 animate-spin rounded-full border-2 border-emerald-500/30 border-t-emerald-400" />
          Verifying Admin session…
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[#F7F5F2] text-stone-900 flex">
      {/* Desktop Sidebar */}
      <aside className="hidden md:flex md:w-64 md:flex-col bg-stone-950 text-stone-100 border-r border-stone-800 sticky top-0 h-screen">
        <div className="flex items-center gap-3 px-6 py-5 border-b border-stone-800">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-emerald-500 to-teal-600 shadow-lg">
            <ShieldCheck className="h-5 w-5 text-white" />
          </div>
          <div className="min-w-0">
            <div className="text-sm font-extrabold text-white">Twiggy Admin</div>
            <div className="text-[11px] text-stone-400 truncate">Control Panel</div>
          </div>
        </div>

        <nav className="flex-1 px-3 py-4 space-y-1">
          {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-semibold transition ${
                  isActive
                    ? "bg-emerald-600 text-white shadow-sm"
                    : "text-stone-400 hover:bg-stone-900 hover:text-white"
                }`
              }
            >
              <Icon className="h-4 w-4 shrink-0" />
              {label}
            </NavLink>
          ))}
        </nav>

        <div className="p-4 border-t border-stone-800 space-y-3">
          <div className="rounded-xl bg-stone-900 px-3 py-2 text-[11px] text-stone-400">
            <div className="font-bold text-stone-200 truncate">{adminEmail || "Admin"}</div>
            <div>Role: admin</div>
          </div>
          <Link
            to="/owner/login"
            className="flex items-center gap-2 rounded-xl px-3 py-2 text-xs font-semibold text-stone-400 hover:bg-stone-900 hover:text-orange-400"
          >
            <Store className="h-3.5 w-3.5" />
            Owner Portal
          </Link>
          <button
            onClick={handleLogout}
            className="flex w-full items-center gap-2 rounded-xl border border-stone-800 bg-stone-900 px-3 py-2 text-xs font-bold text-stone-300 hover:bg-rose-500/20 hover:text-rose-300"
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign Out
          </button>
        </div>
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 md:hidden flex">
          <div className="fixed inset-0 bg-stone-950/60" onClick={() => setMobileOpen(false)} />
          <div className="relative z-10 flex w-64 flex-col bg-stone-950 text-stone-100 p-4 space-y-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 font-extrabold text-white">
                <ShieldCheck className="h-5 w-5 text-emerald-400" />
                Twiggy Admin
              </div>
              <button onClick={() => setMobileOpen(false)} className="text-stone-400">
                <X className="h-5 w-5" />
              </button>
            </div>
            <nav className="space-y-1 flex-1">
              {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
                <NavLink
                  key={to}
                  to={to}
                  onClick={() => setMobileOpen(false)}
                  className={({ isActive }) =>
                    `flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-semibold ${
                      isActive ? "bg-emerald-600 text-white" : "text-stone-400 hover:bg-stone-900"
                    }`
                  }
                >
                  <Icon className="h-4 w-4" />
                  {label}
                </NavLink>
              ))}
            </nav>
            <button
              onClick={handleLogout}
              className="flex items-center gap-2 rounded-xl border border-stone-800 px-3 py-2 text-xs font-bold text-rose-300"
            >
              <LogOut className="h-3.5 w-3.5" />
              Sign Out
            </button>
          </div>
        </div>
      )}

      {/* Main content */}
      <div className="flex-1 min-w-0 flex flex-col">
        <header className="sticky top-0 z-20 bg-white border-b border-stone-200 px-4 sm:px-8 py-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3 min-w-0">
              <button
                type="button"
                onClick={() => setMobileOpen(true)}
                className="md:hidden rounded-xl border border-stone-200 p-2 text-stone-700"
                aria-label="Open admin menu"
              >
                <Menu className="h-5 w-5" />
              </button>
              <div className="min-w-0">
                <h1 className="text-lg sm:text-xl font-extrabold text-stone-900 truncate">
                  {title}
                </h1>
                {subtitle && <p className="text-xs text-stone-500 truncate">{subtitle}</p>}
              </div>
            </div>
            {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
          </div>
        </header>
        <main className="flex-1 px-4 sm:px-8 py-6 max-w-7xl w-full mx-auto">{children}</main>
      </div>
    </div>
  );
}
