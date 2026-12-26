import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowLeft,
  CheckCircle2,
  KeyRound,
  LogOut,
  RefreshCw,
  ShieldCheck,
  X,
  XCircle,
} from "lucide-react";
import {
  ApiError,
  adminApi,
  getStoredAdminToken,
  setStoredAdminToken,
} from "../services/api";
import type { AdminOwnerRegistrationItem } from "../types/api";

const FILTER_TABS = [
  { key: "pending", label: "Pending Approval" },
  { key: "unverified", label: "Awaiting Email" },
  { key: "approved", label: "Approved Owners" },
  { key: "rejected", label: "Rejected" },
  { key: "demo", label: "Legacy Demo" },
];

export function AdminApprovalsPage() {
  const [token, setToken] = useState<string | null>(() => getStoredAdminToken());
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loginError, setLoginError] = useState<string | null>(null);
  const [loggingIn, setLoggingIn] = useState(false);

  const [tab, setTab] = useState("pending");
  const [items, setItems] = useState<AdminOwnerRegistrationItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [banner, setBanner] = useState<{ text: string; type: "success" | "error" | "info" } | null>(
    null
  );

  const [rejectTarget, setRejectTarget] = useState<AdminOwnerRegistrationItem | null>(null);
  const [rejectReason, setRejectReason] = useState("");

  const loadList = useCallback(async (status: string) => {
    setLoading(true);
    try {
      const data = await adminApi.listRegistrations(status);
      setItems(data);
    } catch (err) {
      if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
        setStoredAdminToken(null);
        setToken(null);
        return;
      }
      setBanner({
        text: err instanceof ApiError ? err.message : "Could not load registrations.",
        type: "error",
      });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!token) return;
    void loadList(tab);
  }, [token, tab, loadList]);

  async function handleAdminLogin(e: React.FormEvent) {
    e.preventDefault();
    setLoginError(null);
    setLoggingIn(true);
    try {
      const res = await adminApi.login({ email: email.trim(), password });
      setStoredAdminToken(res.access_token);
      setToken(res.access_token);
    } catch (err) {
      setLoginError(err instanceof ApiError ? err.message : "Admin login failed.");
    } finally {
      setLoggingIn(false);
    }
  }

  async function handleApprove(item: AdminOwnerRegistrationItem) {
    setBusyId(item.id);
    try {
      await adminApi.approveRegistration(item.id, "Verified by Admin");
      setBanner({
        text: `Approved ${item.name} as primary owner of ${item.restaurant_name} (${item.restaurant_id}).`,
        type: "success",
      });
      await loadList(tab);
    } catch (err) {
      setBanner({
        text: err instanceof ApiError ? err.message : "Approval failed.",
        type: "error",
      });
    } finally {
      setBusyId(null);
    }
  }

  async function handleConfirmReject() {
    if (!rejectTarget) return;
    const trimmed = rejectReason.trim();
    if (trimmed.length < 3) return;
    setBusyId(rejectTarget.id);
    try {
      await adminApi.rejectRegistration(rejectTarget.id, trimmed);
      setBanner({ text: `Rejected registration for ${rejectTarget.email}.`, type: "info" });
      setRejectTarget(null);
      setRejectReason("");
      await loadList(tab);
    } catch (err) {
      setBanner({
        text: err instanceof ApiError ? err.message : "Rejection failed.",
        type: "error",
      });
    } finally {
      setBusyId(null);
    }
  }

  async function handleInvite(item: AdminOwnerRegistrationItem) {
    setBusyId(item.id);
    try {
      const res = await adminApi.invitePasswordSetup(item.id);
      setBanner({ text: res.message, type: "info" });
    } catch (err) {
      setBanner({
        text: err instanceof ApiError ? err.message : "Could not send invite.",
        type: "error",
      });
    } finally {
      setBusyId(null);
    }
  }

  if (!token) {
    return (
      <div className="min-h-screen bg-stone-950 text-stone-100 flex items-center justify-center px-4 py-10">
        <div className="w-full max-w-md rounded-3xl border border-stone-800 bg-stone-900 p-8 shadow-2xl space-y-6">
          <div className="flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-gradient-to-br from-emerald-500 to-teal-600 shadow-lg">
              <ShieldCheck className="h-6 w-6 text-white" />
            </div>
            <div>
              <h1 className="text-xl font-extrabold text-white">Admin Approvals</h1>
              <p className="text-xs text-stone-400">Twiggy Genie Owner Verification Console</p>
            </div>
          </div>

          {loginError && (
            <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-3.5 py-2.5 text-xs font-semibold text-rose-300">
              {loginError}
            </div>
          )}

          <form onSubmit={handleAdminLogin} className="space-y-4">
            <div>
              <label className="mb-1.5 block text-xs font-bold text-stone-300">Admin Email</label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="Configured in backend/.env"
                className="w-full rounded-xl border border-stone-700 bg-stone-950 px-3.5 py-2.5 text-sm text-white outline-none focus:border-emerald-500"
              />
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-bold text-stone-300">
                Admin Password
              </label>
              <input
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Admin password"
                className="w-full rounded-xl border border-stone-700 bg-stone-950 px-3.5 py-2.5 text-sm text-white outline-none focus:border-emerald-500"
              />
            </div>
            <button
              type="submit"
              disabled={loggingIn}
              className="w-full rounded-xl bg-emerald-600 py-3 text-sm font-extrabold text-white hover:bg-emerald-700 disabled:opacity-50"
            >
              {loggingIn ? "Signing in…" : "Sign In as Admin"}
            </button>
          </form>

          <div className="text-center pt-2 border-t border-stone-800">
            <Link
              to="/owner/login"
              className="inline-flex items-center gap-1.5 text-xs font-semibold text-stone-400 hover:text-orange-400"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              Back to Owner Portal
            </Link>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[#F7F5F2] text-stone-900">
      <header className="sticky top-0 z-20 bg-stone-950 text-white border-b border-stone-800">
        <div className="mx-auto max-w-6xl flex flex-wrap items-center justify-between gap-3 px-4 sm:px-6 py-4">
          <div className="flex items-center gap-3">
            <ShieldCheck className="h-6 w-6 text-emerald-400" />
            <div>
              <h1 className="text-base sm:text-lg font-extrabold">
                Owner Registration Approvals
              </h1>
              <p className="text-xs text-stone-400">Twiggy Genie Admin Console</p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={() => void loadList(tab)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-stone-700 bg-stone-900 px-3 py-2 text-xs font-bold hover:bg-stone-800"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
            <button
              onClick={() => {
                setStoredAdminToken(null);
                setToken(null);
              }}
              className="inline-flex items-center gap-1.5 rounded-xl border border-stone-700 bg-stone-900 px-3 py-2 text-xs font-bold hover:bg-rose-500/20 hover:text-rose-300"
            >
              <LogOut className="h-3.5 w-3.5" />
              Sign Out
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 sm:px-6 py-6 space-y-5">
        {banner && (
          <div
            className={`flex items-center justify-between rounded-2xl border px-4 py-3 text-xs font-bold ${
              banner.type === "success"
                ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                : banner.type === "error"
                ? "border-rose-200 bg-rose-50 text-rose-800"
                : "border-sky-200 bg-sky-50 text-sky-900"
            }`}
          >
            <span className="break-words">{banner.text}</span>
            <button onClick={() => setBanner(null)} className="ml-3">
              <X className="h-4 w-4" />
            </button>
          </div>
        )}

        <div className="flex flex-wrap gap-2">
          {FILTER_TABS.map((t) => (
            <button
              key={t.key}
              onClick={() => setTab(t.key)}
              className={`rounded-full px-4 py-2 text-xs font-bold transition ${
                tab === t.key
                  ? "bg-stone-900 text-white"
                  : "border border-stone-200 bg-white text-stone-600 hover:border-stone-400"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        {loading ? (
          <div className="space-y-3">
            {[1, 2, 3].map((n) => (
              <div key={n} className="h-24 animate-pulse rounded-2xl bg-stone-200" />
            ))}
          </div>
        ) : items.length === 0 ? (
          <div className="rounded-3xl border border-dashed border-stone-300 bg-white py-14 text-center text-xs text-stone-500">
            No records in &ldquo;{FILTER_TABS.find((t) => t.key === tab)?.label}&rdquo;.
          </div>
        ) : (
          <div className="space-y-3">
            {items.map((item) => {
              const busy = busyId === item.id;
              return (
                <div
                  key={item.id}
                  className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 rounded-2xl border border-stone-200 bg-white p-5 shadow-sm"
                >
                  <div className="space-y-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-extrabold text-stone-900">{item.name}</span>
                      <span className="rounded bg-orange-100 px-2 py-0.5 font-mono text-[10.5px] font-bold text-orange-800">
                        {item.restaurant_id}
                      </span>
                      <span className="text-xs font-semibold text-stone-600">
                        {item.restaurant_name} · {item.restaurant_city}
                      </span>
                    </div>
                    <div className="text-xs text-stone-500">{item.email}</div>
                    <div className="flex flex-wrap items-center gap-2 text-[11px]">
                      <span
                        className={`rounded-full px-2 py-0.5 font-bold ${
                          item.email_verified
                            ? "bg-emerald-100 text-emerald-700"
                            : "bg-amber-100 text-amber-800"
                        }`}
                      >
                        {item.email_verified ? "Email Verified" : "Email Unverified"}
                      </span>
                      <span className="rounded-full bg-stone-100 px-2 py-0.5 font-bold text-stone-700">
                        {item.approval_status.replace(/_/g, " ")}
                      </span>
                      {item.is_demo_account && (
                        <span className="rounded-full bg-purple-100 px-2 py-0.5 font-bold text-purple-700">
                          Legacy Demo
                        </span>
                      )}
                    </div>
                    {item.admin_notes && (
                      <div className="text-xs text-stone-500">Note: {item.admin_notes}</div>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center gap-2 shrink-0">
                    {item.approval_status === "PENDING_ADMIN_APPROVAL" && (
                      <>
                        <button
                          disabled={busy}
                          onClick={() => void handleApprove(item)}
                          className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-4 py-2 text-xs font-bold text-white hover:bg-emerald-700 disabled:opacity-50"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          Approve
                        </button>
                        <button
                          disabled={busy}
                          onClick={() => {
                            setRejectTarget(item);
                            setRejectReason("");
                          }}
                          className="inline-flex items-center gap-1.5 rounded-xl border border-rose-300 bg-rose-50 px-4 py-2 text-xs font-bold text-rose-700 hover:bg-rose-100 disabled:opacity-50"
                        >
                          <XCircle className="h-3.5 w-3.5" />
                          Reject
                        </button>
                      </>
                    )}
                    {item.is_demo_account && item.is_active && (
                      <button
                        disabled={busy}
                        onClick={() => void handleInvite(item)}
                        className="inline-flex items-center gap-1.5 rounded-xl border border-stone-300 bg-stone-50 px-3.5 py-2 text-xs font-bold text-stone-700 hover:bg-stone-100 disabled:opacity-50"
                      >
                        <KeyRound className="h-3.5 w-3.5" />
                        Send Password Setup Invite
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </main>

      {rejectTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-stone-950/60 p-4 backdrop-blur-sm">
          <div className="w-full max-w-md rounded-3xl bg-white p-6 shadow-2xl space-y-4">
            <h2 className="text-lg font-extrabold text-stone-900">Reject Registration</h2>
            <p className="text-xs text-stone-500">
              {rejectTarget.name} ({rejectTarget.email}) — {rejectTarget.restaurant_id}
            </p>
            <textarea
              rows={3}
              value={rejectReason}
              onChange={(e) => setRejectReason(e.target.value)}
              placeholder="Reason for rejecting this ownership claim (required)…"
              className="w-full rounded-xl border border-stone-200 px-3.5 py-2.5 text-sm outline-none focus:border-rose-400"
            />
            <div className="flex gap-2">
              <button
                onClick={() => setRejectTarget(null)}
                className="flex-1 rounded-xl border border-stone-200 py-2.5 text-xs font-bold"
              >
                Cancel
              </button>
              <button
                disabled={rejectReason.trim().length < 3 || busyId === rejectTarget.id}
                onClick={() => void handleConfirmReject()}
                className="flex-1 rounded-xl bg-rose-600 py-2.5 text-xs font-extrabold text-white disabled:opacity-50"
              >
                Confirm Rejection
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
