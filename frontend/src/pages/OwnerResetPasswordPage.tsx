import React, { useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ArrowLeft, CheckCircle2, Circle, Eye, EyeOff, KeyRound, Store } from "lucide-react";
import { ApiError, ownerApi, setStoredOwnerToken } from "../services/api";

export function OwnerResetPasswordPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const tokenFromUrl = searchParams.get("token") || "";

  const [token, setToken] = useState(tokenFromUrl);
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showNew, setShowNew] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const checks = useMemo(
    () => [
      { label: "At least 8 characters", ok: newPassword.length >= 8 },
      { label: "One uppercase letter (A-Z)", ok: /[A-Z]/.test(newPassword) },
      { label: "One lowercase letter (a-z)", ok: /[a-z]/.test(newPassword) },
      { label: "One number (0-9)", ok: /\d/.test(newPassword) },
      { label: "One special character (!@#$...)", ok: /[^A-Za-z0-9]/.test(newPassword) },
      {
        label: "Passwords match",
        ok: newPassword.length > 0 && newPassword === confirmPassword,
      },
    ],
    [newPassword, confirmPassword]
  );

  const allValid = checks.every((c) => c.ok) && token.trim().length >= 16;

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);

    if (newPassword !== confirmPassword) {
      setError("New password and confirm new password do not match.");
      return;
    }
    if (!allValid) {
      setError("Please satisfy all password security requirements and include a valid token.");
      return;
    }

    setSubmitting(true);
    try {
      const resp = await ownerApi.resetPassword({
        token: token.trim(),
        new_password: newPassword,
        confirm_password: confirmPassword,
      });
      // Clear any previous owner session locally (backend also bumped token_version)
      setStoredOwnerToken(null);
      navigate("/owner/login", {
        replace: true,
        state: { resetSuccess: resp.message },
      });
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Could not reset password. Your reset link may be invalid or expired."
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="min-h-screen bg-stone-950 text-stone-100 flex items-center justify-center px-4 py-10">
      <div className="w-full max-w-md rounded-3xl border border-stone-800 bg-stone-900 p-7 sm:p-9 shadow-2xl space-y-6">
        <div className="flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-gradient-to-br from-orange-500 to-amber-500 shadow-lg">
            <Store className="h-6 w-6 text-white" />
          </div>
          <div>
            <h1 className="text-xl font-extrabold text-white">Reset Password</h1>
            <p className="text-xs text-stone-400">Set a new password for your owner account</p>
          </div>
        </div>

        {error && (
          <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-3.5 py-2.5 text-xs font-semibold text-rose-300">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          {!tokenFromUrl && (
            <div>
              <label className="mb-1.5 block text-xs font-bold text-stone-300">Reset Token</label>
              <div className="relative">
                <KeyRound className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-stone-500" />
                <input
                  type="text"
                  required
                  value={token}
                  onChange={(e) => setToken(e.target.value)}
                  placeholder="Paste reset token from your link"
                  className="w-full rounded-xl border border-stone-700 bg-stone-950 pl-10 pr-3.5 py-2.5 text-sm text-white font-mono placeholder:text-stone-500 outline-none focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20"
                />
              </div>
            </div>
          )}

          <div>
            <label className="mb-1.5 block text-xs font-bold text-stone-300">New Password</label>
            <div className="relative">
              <input
                type={showNew ? "text" : "password"}
                required
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                placeholder="Enter strong new password"
                className="w-full rounded-xl border border-stone-700 bg-stone-950 px-3.5 py-2.5 pr-10 text-sm text-white placeholder:text-stone-500 outline-none focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20"
              />
              <button
                type="button"
                onClick={() => setShowNew((v) => !v)}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-lg p-1 text-stone-400 hover:text-stone-200"
                aria-label={showNew ? "Hide new password" : "Show new password"}
              >
                {showNew ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-bold text-stone-300">
              Confirm New Password
            </label>
            <div className="relative">
              <input
                type={showConfirm ? "text" : "password"}
                required
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                placeholder="Re-enter new password"
                className="w-full rounded-xl border border-stone-700 bg-stone-950 px-3.5 py-2.5 pr-10 text-sm text-white placeholder:text-stone-500 outline-none focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20"
              />
              <button
                type="button"
                onClick={() => setShowConfirm((v) => !v)}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-lg p-1 text-stone-400 hover:text-stone-200"
                aria-label={showConfirm ? "Hide confirm password" : "Show confirm password"}
              >
                {showConfirm ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
          </div>

          {/* Live Password Strength Checklist */}
          <div className="rounded-2xl border border-stone-800 bg-stone-950/70 p-3.5 space-y-1.5">
            {checks.map((c) => (
              <div
                key={c.label}
                className={`flex items-center gap-2 text-[11.5px] font-medium ${
                  c.ok ? "text-emerald-400" : "text-stone-500"
                }`}
              >
                {c.ok ? (
                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                ) : (
                  <Circle className="h-3.5 w-3.5 shrink-0" />
                )}
                <span>{c.label}</span>
              </div>
            ))}
          </div>

          <button
            type="submit"
            disabled={submitting || !allValid}
            className="w-full rounded-xl bg-gradient-to-r from-orange-500 to-amber-500 py-3 text-sm font-extrabold text-white shadow-lg shadow-orange-950/50 transition hover:brightness-105 disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {submitting ? "Updating Password…" : "Reset Password"}
          </button>
        </form>

        <div className="pt-4 border-t border-stone-800 text-center">
          <Link
            to="/owner/login"
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-stone-400 hover:text-orange-400 transition"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Owner Sign In
          </Link>
        </div>
      </div>
    </div>
  );
}
