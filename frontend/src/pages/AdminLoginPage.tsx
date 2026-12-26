import React, { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowLeft, Eye, EyeOff, Loader2, ShieldCheck } from "lucide-react";
import {
  ApiError,
  adminApi,
  getStoredAdminToken,
  setStoredAdminToken,
} from "../services/api";

export function AdminLoginPage() {
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    const token = getStoredAdminToken();
    if (!token) return;
    adminApi
      .me()
      .then(() => navigate("/admin/dashboard", { replace: true }))
      .catch(() => setStoredAdminToken(null));
  }, [navigate]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const res = await adminApi.login({ email: email.trim(), password });
      setStoredAdminToken(res.access_token);
      navigate("/admin/dashboard", { replace: true });
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Could not sign in as Admin. Please try again."
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="min-h-screen bg-stone-950 text-stone-100 flex items-center justify-center px-4 py-10">
      <div className="w-full max-w-md rounded-3xl border border-stone-800 bg-stone-900 p-8 shadow-2xl space-y-6">
        <div className="flex items-center gap-3">
          <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-br from-emerald-500 to-teal-600 shadow-lg">
            <ShieldCheck className="h-6 w-6 text-white" />
          </div>
          <div>
            <h1 className="text-xl font-extrabold text-white">Admin Sign In</h1>
            <p className="text-xs text-stone-400">Twiggy Genie Platform Administration</p>
          </div>
        </div>

        <p className="text-xs text-stone-400 leading-relaxed">
          Sign in with the <code className="text-emerald-300">ADMIN_EMAIL</code> and{" "}
          <code className="text-emerald-300">ADMIN_PASSWORD</code> configured in{" "}
          <code className="text-stone-300">backend/.env</code>. Admin authentication is strictly
          isolated from Customer and Restaurant Owner accounts.
        </p>

        {error && (
          <div
            role="alert"
            className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-3.5 py-2.5 text-xs font-semibold text-rose-300"
          >
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="mb-1.5 block text-xs font-bold text-stone-300">Admin Email</label>
            <input
              type="email"
              required
              autoComplete="username"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="admin@yourdomain.com"
              className="w-full rounded-xl border border-stone-700 bg-stone-950 px-3.5 py-2.5 text-sm text-white placeholder:text-stone-500 outline-none focus:border-emerald-500 focus:ring-2 focus:ring-emerald-500/20"
            />
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-bold text-stone-300">
              Admin Password
            </label>
            <div className="relative">
              <input
                type={showPw ? "text" : "password"}
                required
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter Admin password"
                className="w-full rounded-xl border border-stone-700 bg-stone-950 px-3.5 py-2.5 pr-10 text-sm text-white placeholder:text-stone-500 outline-none focus:border-emerald-500 focus:ring-2 focus:ring-emerald-500/20"
              />
              <button
                type="button"
                onClick={() => setShowPw((v) => !v)}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-lg p-1 text-stone-400 hover:text-stone-200"
                aria-label={showPw ? "Hide password" : "Show password"}
              >
                {showPw ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="flex w-full items-center justify-center gap-2 rounded-xl bg-emerald-600 py-3 text-sm font-extrabold text-white shadow-lg transition hover:bg-emerald-700 disabled:opacity-50"
          >
            {submitting && <Loader2 className="h-4 w-4 animate-spin" />}
            {submitting ? "Verifying…" : "Sign In as Admin"}
          </button>
        </form>

        <div className="pt-4 border-t border-stone-800 flex items-center justify-between text-xs">
          <Link
            to="/owner/login"
            className="inline-flex items-center gap-1.5 font-semibold text-stone-400 hover:text-orange-400"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Owner Portal
          </Link>
          <Link to="/auth" className="font-semibold text-stone-400 hover:text-white">
            Customer Sign In
          </Link>
        </div>
      </div>
    </div>
  );
}
