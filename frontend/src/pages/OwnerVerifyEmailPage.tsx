import React, { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ArrowLeft, CheckCircle2, Clock, Loader2, MailCheck, Store } from "lucide-react";
import { ApiError, ownerApi } from "../services/api";
import type { OwnerVerifyEmailResponse } from "../types/api";

export function OwnerVerifyEmailPage() {
  const [searchParams] = useSearchParams();
  const tokenFromUrl = searchParams.get("token") || "";
  const emailFromUrl = searchParams.get("email") || "";

  const [email, setEmail] = useState(emailFromUrl);
  const [otp, setOtp] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [resending, setResending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [resendMsg, setResendMsg] = useState<string | null>(null);
  const [resendDelivered, setResendDelivered] = useState(false);
  const [result, setResult] = useState<OwnerVerifyEmailResponse | null>(null);

  useEffect(() => {
    if (!tokenFromUrl) return;
    let cancelled = false;
    async function verifyByLink() {
      setSubmitting(true);
      setError(null);
      try {
        const res = await ownerApi.verifyEmail({ token: tokenFromUrl });
        if (!cancelled) setResult(res);
      } catch (err) {
        if (!cancelled) {
          setError(
            err instanceof ApiError ? err.message : "Invalid or expired verification link."
          );
        }
      } finally {
        if (!cancelled) setSubmitting(false);
      }
    }
    void verifyByLink();
    return () => {
      cancelled = true;
    };
  }, [tokenFromUrl]);

  async function handleOtpSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const res = await ownerApi.verifyEmail({
        email: email.trim(),
        otp: otp.trim(),
      });
      setResult(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not verify email.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleResend() {
    if (!email.trim() || resending) {
      if (!email.trim()) {
        setError("Enter your registered email address first to resend the verification OTP.");
      }
      return;
    }
    setResending(true);
    setResendMsg(null);
    setResendDelivered(false);
    setError(null);
    try {
      const resp = await ownerApi.resendVerification(email.trim());
      setResendDelivered(Boolean(resp.email_configured));
      setResendMsg(
        resp.delivery_notice ? `${resp.message} ${resp.delivery_notice}` : resp.message
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not resend code.");
    } finally {
      setResending(false);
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
            <h1 className="text-xl font-extrabold text-white">Verify Owner Email</h1>
            <p className="text-xs text-stone-400">Twiggy Partner Registration</p>
          </div>
        </div>

        {result ? (
          <div className="rounded-2xl border border-amber-500/40 bg-amber-500/10 p-5 text-center space-y-3">
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-emerald-500/20 text-emerald-300">
              {result.approval_status === "APPROVED" ? (
                <CheckCircle2 className="h-6 w-6" />
              ) : (
                <Clock className="h-6 w-6 text-amber-300" />
              )}
            </div>
            <h2 className="text-base font-extrabold text-white">
              {result.approval_status === "APPROVED"
                ? "Account Approved!"
                : "Email Verified — Pending Admin Approval"}
            </h2>
            <p className="text-xs text-stone-200 leading-relaxed">{result.message}</p>
            <div className="text-[11px] font-mono text-orange-300">
              {result.restaurant_name} ({result.restaurant_id})
            </div>
            <Link
              to="/owner/login"
              className="mt-2 inline-block rounded-xl bg-orange-500 px-5 py-2.5 text-xs font-extrabold text-white hover:bg-orange-600"
            >
              Go to Owner Login
            </Link>
          </div>
        ) : (
          <>
            {submitting && tokenFromUrl && (
              <div className="flex items-center justify-center gap-2 py-6 text-xs text-stone-300">
                <Loader2 className="h-5 w-5 animate-spin text-orange-400" />
                Verifying your email link…
              </div>
            )}

            {error && (
              <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-3.5 py-2.5 text-xs font-semibold text-rose-300">
                {error}
              </div>
            )}
            {resendMsg && (
              <div
                className={`rounded-xl border px-3.5 py-2.5 text-xs ${
                  resendDelivered
                    ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-200"
                    : "border-amber-500/40 bg-amber-500/10 text-amber-200"
                }`}
              >
                {resendMsg}
              </div>
            )}

            {!tokenFromUrl && (
              <form onSubmit={handleOtpSubmit} className="space-y-4">
                <div>
                  <label className="mb-1.5 block text-xs font-bold text-stone-300">
                    Registered Email
                  </label>
                  <input
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@domain.com"
                    className="w-full rounded-xl border border-stone-700 bg-stone-950 px-3.5 py-2.5 text-sm text-white placeholder:text-stone-500 outline-none focus:border-orange-500"
                  />
                </div>
                <div>
                  <label className="mb-1.5 block text-xs font-bold text-stone-300">
                    6-Digit OTP Code
                  </label>
                  <input
                    type="text"
                    inputMode="numeric"
                    maxLength={6}
                    required
                    value={otp}
                    onChange={(e) => setOtp(e.target.value.replace(/\D/g, "").slice(0, 6))}
                    placeholder="000000"
                    className="w-full rounded-xl border border-stone-700 bg-stone-950 px-4 py-3 text-center font-mono text-xl tracking-[0.4em] text-white outline-none focus:border-orange-500"
                  />
                </div>
                <button
                  type="submit"
                  disabled={submitting || otp.length !== 6}
                  className="flex w-full items-center justify-center gap-2 rounded-xl bg-emerald-600 py-3 text-sm font-extrabold text-white hover:bg-emerald-700 disabled:opacity-50"
                >
                  <MailCheck className="h-4 w-4" />
                  {submitting ? "Verifying…" : "Verify Email"}
                </button>
                <div className="text-center space-y-1.5">
                  <button
                    type="button"
                    disabled={resending}
                    onClick={() => void handleResend()}
                    className="inline-flex items-center gap-1.5 text-xs font-semibold text-orange-400 hover:text-orange-300 disabled:opacity-50"
                  >
                    {resending && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                    {resending ? "Sending Verification Email…" : "Resend Verification Email"}
                  </button>
                  <p className="text-[11px] text-stone-500">
                    Sends a fresh 6-digit OTP (valid 15 min) and invalidates any previous code.
                  </p>
                </div>
              </form>
            )}
          </>
        )}

        <div className="pt-4 border-t border-stone-800 text-center">
          <Link
            to="/owner/login"
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-stone-400 hover:text-orange-400"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Owner Login
          </Link>
        </div>
      </div>
    </div>
  );
}
