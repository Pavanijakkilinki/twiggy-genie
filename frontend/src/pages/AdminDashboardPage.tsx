import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  MailWarning,
  RefreshCw,
  Store,
  Users,
  XCircle,
} from "lucide-react";
import { AdminLayout } from "../components/AdminLayout";
import { ApiError, adminApi } from "../services/api";
import type { AdminDashboardStats, AdminOwnerRegistrationItem } from "../types/api";

export function AdminDashboardPage() {
  const [stats, setStats] = useState<AdminDashboardStats | null>(null);
  const [pending, setPending] = useState<AdminOwnerRegistrationItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [statsRes, pendingRes] = await Promise.all([
        adminApi.getStats(),
        adminApi.listRegistrations("pending"),
      ]);
      setStats(statsRes);
      setPending(pendingRes.slice(0, 5));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load Admin statistics.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const cards = [
    {
      label: "Total Restaurants",
      value: stats?.total_restaurants ?? "—",
      icon: Store,
      tone: "bg-stone-900 text-white",
    },
    {
      label: "Total Registered Owners",
      value: stats?.total_registered_owners ?? "—",
      icon: Users,
      tone: "bg-sky-600 text-white",
    },
    {
      label: "Pending Email Verification",
      value: stats?.pending_email_verification ?? "—",
      icon: MailWarning,
      tone: "bg-amber-500 text-white",
    },
    {
      label: "Pending Admin Approval",
      value: stats?.pending_admin_approval ?? "—",
      icon: Clock,
      tone: "bg-orange-500 text-white",
    },
    {
      label: "Approved Owners",
      value: stats?.approved_owners ?? "—",
      icon: CheckCircle2,
      tone: "bg-emerald-600 text-white",
    },
    {
      label: "Rejected Owners",
      value: stats?.rejected_owners ?? "—",
      icon: XCircle,
      tone: "bg-rose-600 text-white",
    },
  ];

  return (
    <AdminLayout
      title="Admin Dashboard"
      subtitle="Platform overview, owner approvals, and identity compliance"
      actions={
        <button
          onClick={() => void load()}
          className="inline-flex items-center gap-1.5 rounded-xl border border-stone-200 bg-white px-3.5 py-2 text-xs font-bold text-stone-700 hover:bg-stone-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      }
    >
      <div className="space-y-6">
        {error && (
          <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs font-bold text-rose-800">
            {error}
          </div>
        )}

        {/* KPI Cards */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {cards.map(({ label, value, icon: Icon, tone }) => (
            <div
              key={label}
              className="flex items-center justify-between rounded-2xl border border-stone-200 bg-white p-5 shadow-sm"
            >
              <div>
                <div className="text-xs font-bold text-stone-500">{label}</div>
                <div className="mt-1.5 text-3xl font-extrabold text-stone-900">
                  {loading ? "…" : value}
                </div>
              </div>
              <div className={`flex h-12 w-12 items-center justify-center rounded-2xl ${tone}`}>
                <Icon className="h-6 w-6" />
              </div>
            </div>
          ))}
        </div>

        {/* Verified Pending Requests Preview */}
        <section className="rounded-3xl border border-stone-200 bg-white p-6 shadow-sm space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-extrabold text-stone-900">
                Pending Admin Approval (Verified Emails Only)
              </h2>
              <p className="text-xs text-stone-500">
                Unverified registrations cannot be approved until email OTP verification completes.
              </p>
            </div>
            <Link
              to="/admin/owner-requests"
              className="inline-flex items-center gap-1.5 rounded-xl bg-stone-900 px-3.5 py-2 text-xs font-bold text-white hover:bg-stone-800"
            >
              <ClipboardCheck className="h-3.5 w-3.5" />
              Review All Requests
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>

          {loading ? (
            <div className="h-24 animate-pulse rounded-2xl bg-stone-100" />
          ) : pending.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-stone-200 py-10 text-center text-xs text-stone-500">
              No verified owner registrations are waiting for Admin approval right now.
            </div>
          ) : (
            <div className="divide-y divide-stone-100">
              {pending.map((item) => (
                <div
                  key={item.id}
                  className="flex flex-wrap items-center justify-between gap-3 py-3.5"
                >
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-bold text-stone-900">{item.name}</span>
                      <span className="rounded bg-orange-100 px-1.5 py-0.5 font-mono text-[10.5px] font-bold text-orange-800">
                        {item.restaurant_id}
                      </span>
                      <span className="text-xs text-stone-600">{item.restaurant_name}</span>
                    </div>
                    <div className="text-xs text-stone-500 mt-0.5">{item.email}</div>
                  </div>
                  <Link
                    to="/admin/owner-requests"
                    className="rounded-xl border border-emerald-300 bg-emerald-50 px-3 py-1.5 text-xs font-bold text-emerald-800 hover:bg-emerald-100"
                  >
                    Review
                  </Link>
                </div>
              ))}
            </div>
          )}
        </section>

        {/* Quick Links */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <Link
            to="/admin/owner-requests"
            className="flex items-center justify-between rounded-2xl border border-stone-200 bg-white p-5 hover:border-emerald-400 transition"
          >
            <div>
              <div className="text-sm font-extrabold text-stone-900">Owner Registration Requests</div>
              <div className="text-xs text-stone-500 mt-0.5">
                Inspect details, approve verified owners, or reject with a reason.
              </div>
            </div>
            <ArrowRight className="h-5 w-5 text-emerald-600 shrink-0" />
          </Link>
          <Link
            to="/admin/owners"
            className="flex items-center justify-between rounded-2xl border border-stone-200 bg-white p-5 hover:border-emerald-400 transition"
          >
            <div>
              <div className="text-sm font-extrabold text-stone-900">Owner Management & Audit Logs</div>
              <div className="text-xs text-stone-500 mt-0.5">
                Suspend/reactivate owners, manage email-change requests, and inspect audit history.
              </div>
            </div>
            <ArrowRight className="h-5 w-5 text-emerald-600 shrink-0" />
          </Link>
        </div>
      </div>
    </AdminLayout>
  );
}
