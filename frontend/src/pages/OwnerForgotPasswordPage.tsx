import React, { useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, ArrowLeft, CheckCircle2, Mail, Store } from "lucide-react";
import { ApiError, ownerApi } from "../services/api";
import type { OwnerForgotPasswordResponse } from "../types/api";

export function OwnerForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<OwnerForgotPasswordResponse | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setResult(null);
    setSubmitting(true);
    try {
      const resp = await ownerApi.forgotPassword(email.trim());
      setResult(resp);
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Could not process password reset request."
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
            <h1 className="text-xl font-extrabold text-white">Forgot Password?</h1>
            <p className="text-xs text-stone-400">Twiggy Partner — Restaurant Owner Recovery</p>
          </div>
        </div>

        <p className="text-xs text-stone-300 leading-relaxed">
          Enter your registered restaurant owner email address. We will prepare a single-use
          password reset link that expires in <strong>15 minutes</strong>.
        </p>

        {error && (
          <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-3.5 py-2.5 text-xs font-semibold text-rose-300">
            {error}
          </div>
        )}

        {result && (
          <div className="space-y-3">
            <div
              className={`flex items-start gap-2.5 rounded-xl border px-3.5 py-3 text-xs leading-relaxed ${
                result.email_configured
                  ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-200"
                  : "border-amber-500/40 bg-amber-500/10 text-amber-200"
              }`}
            >
              {result.email_configured ? (
                <CheckCircle2 className="h-4 w-4 shrink-0 mt-0.5 text-emerald-400" />
              ) : (
                <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5 text-amber-400" />
              )}
              <div className="space-y-1.5">
                <div className="font-semibold">{result.message}</div>
                {result.delivery_notice && (
                  <div className="text-[11px] text-amber-300/90 font-mono break-words">
                    {result.delivery_notice}
                  </div>
                )}
              </div>
            </div>
            <div className="text-center">
              <Link
                to="/owner/reset-password"
                className="text-xs font-semibold text-orange-400 hover:text-orange-300"
              >
                Already have a reset token? Enter it here →
              </Link>
            </div>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="mb-1.5 block text-xs font-bold text-stone-300">
              Registered Owner Email
            </label>
            <div className="relative">
              <Mail className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-stone-500" />
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="owner.r001@twiggygenie.demo"
                className="w-full rounded-xl border border-stone-700 bg-stone-950 pl-10 pr-3.5 py-2.5 text-sm text-white placeholder:text-stone-500 outline-none focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20"
              />
            </div>
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-xl bg-gradient-to-r from-orange-500 to-amber-500 py-3 text-sm font-extrabold text-white shadow-lg shadow-orange-950/50 transition hover:brightness-105 disabled:opacity-50"
          >
            {submitting ? "Submitting…" : "Request Password Reset"}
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
