import React, { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ChefHat, ShieldCheck, Sparkles, UtensilsCrossed } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { ApiError } from "../services/api";
import type { DietType } from "../types/api";
import { CITIES, COMMON_ALLERGENS } from "../utils/cuisineTheme";

const DIET_OPTIONS: Array<{ value: DietType; label: string; color: string }> = [
  { value: "veg", label: "Veg", color: "emerald" },
  { value: "jain", label: "Jain", color: "amber" },
  { value: "eggetarian", label: "Eggetarian", color: "yellow" },
  { value: "nonveg", label: "Non-Veg", color: "rose" },
];

export function AuthPage() {
  const { login, register, showToast } = useAuth();
  const navigate = useNavigate();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Login / Register state
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [city, setCity] = useState("Bengaluru");
  const [address, setAddress] = useState("");
  const [diet, setDiet] = useState<DietType>("veg");
  const [allergens, setAllergens] = useState<string[]>([]);
  const [budget, setBudget] = useState("500");

  function toggleAllergen(item: string) {
    setAllergens((prev) =>
      prev.includes(item) ? prev.filter((a) => a !== item) : [...prev, item]
    );
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      if (mode === "login") {
        await login(email.trim(), password);
      } else {
        await register({
          name: name.trim(),
          email: email.trim(),
          password,
          city,
          delivery_address: address.trim() || `${city} Default Address`,
          diet,
          allergens,
          default_budget: budget ? Number(budget) : undefined,
        });
      }
      navigate("/");
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "Something went wrong. Please try again.";
      setError(msg);
      showToast(msg, "error");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="grid min-h-screen lg:grid-cols-2 bg-[#FFFBF5]">
      {/* Left Brand Showcase */}
      <div className="relative hidden lg:flex flex-col justify-between overflow-hidden bg-gradient-to-br from-orange-600 via-amber-500 to-rose-600 p-12 text-white">
        <div className="absolute -right-20 -top-20 h-96 w-96 rounded-full bg-white/10 blur-3xl" />
        <div className="absolute -bottom-24 -left-16 h-96 w-96 rounded-full bg-yellow-300/20 blur-3xl" />

        <div className="relative z-10 flex items-center gap-3">
          <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-white/20 backdrop-blur-md">
            <ChefHat className="h-7 w-7 text-white" />
          </div>
          <div>
            <div className="text-2xl font-extrabold tracking-tight">Twiggy Genie</div>
            <div className="text-xs font-medium text-orange-100">AI Food Ordering Platform</div>
          </div>
        </div>

        <div className="relative z-10 space-y-6 max-w-md">
          <h1 className="text-4xl font-extrabold leading-tight">
            Crave it. Say it. <br />
            <span className="text-yellow-200">Ordered safely by AI.</span>
          </h1>
          <p className="text-base text-orange-50/90 leading-relaxed">
            Browse 120 real restaurants & 3,000 dishes, or chat naturally with AI Genie — powered
            by Groq & the Model Context Protocol with strict dietary and allergen guardrails.
          </p>
          <div className="space-y-3 pt-2">
            {[
              { icon: Sparkles, text: "Natural-language ordering through 8 verified MCP tools" },
              { icon: ShieldCheck, text: "Code-level veg, Jain, allergen & ₹2,000 confirmation safety" },
              { icon: UtensilsCrossed, text: "Real restaurant menus across 6 Indian cities" },
            ].map(({ icon: Icon, text }) => (
              <div key={text} className="flex items-center gap-3 text-sm font-semibold text-white">
                <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-white/20">
                  <Icon className="h-4 w-4" />
                </div>
                {text}
              </div>
            ))}
          </div>
        </div>

        <div className="relative z-10 text-xs text-orange-100/80">
          AI Open Round 2 — Twiggy Genie Build Challenge
        </div>
      </div>

      {/* Right Auth Form */}
      <div className="flex items-center justify-center px-6 py-10">
        <div className="w-full max-w-md space-y-6">
          <div className="flex items-center gap-2 lg:hidden justify-center">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-orange-500 to-rose-500 text-white">
              <ChefHat className="h-5 w-5" />
            </div>
            <span className="text-xl font-extrabold text-stone-900">
              Twiggy <span className="text-orange-500">Genie</span>
            </span>
          </div>

          <div className="rounded-3xl border border-orange-100 bg-white p-7 shadow-xl shadow-orange-100/50">
            {/* Mode Switch */}
            <div className="mb-6 grid grid-cols-2 rounded-xl bg-stone-100 p-1">
              <button
                type="button"
                onClick={() => {
                  setMode("login");
                  setError(null);
                }}
                className={`rounded-lg py-2 text-sm font-bold transition ${
                  mode === "login"
                    ? "bg-white text-orange-600 shadow-sm"
                    : "text-stone-500 hover:text-stone-800"
                }`}
              >
                Sign In
              </button>
              <button
                type="button"
                onClick={() => {
                  setMode("register");
                  setError(null);
                }}
                className={`rounded-lg py-2 text-sm font-bold transition ${
                  mode === "register"
                    ? "bg-white text-orange-600 shadow-sm"
                    : "text-stone-500 hover:text-stone-800"
                }`}
              >
                Create Account
              </button>
            </div>

            {error && (
              <div className="mb-4 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs font-semibold text-rose-700">
                {error}
              </div>
            )}

            <form onSubmit={handleSubmit} className="space-y-4">
              {mode === "register" && (
                <div>
                  <label className="mb-1 block text-xs font-bold text-stone-700">Full Name</label>
                  <input
                    type="text"
                    required
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="e.g., Aarav Sharma"
                    className="w-full rounded-xl border border-stone-200 px-3.5 py-2.5 text-sm outline-none focus:border-orange-400 focus:ring-2 focus:ring-orange-100"
                  />
                </div>
              )}

              <div>
                <label className="mb-1 block text-xs font-bold text-stone-700">Email</label>
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@example.com"
                  className="w-full rounded-xl border border-stone-200 px-3.5 py-2.5 text-sm outline-none focus:border-orange-400 focus:ring-2 focus:ring-orange-100"
                />
              </div>

              <div>
                <label className="mb-1 block text-xs font-bold text-stone-700">Password</label>
                <input
                  type="password"
                  required
                  minLength={6}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Minimum 6 characters"
                  className="w-full rounded-xl border border-stone-200 px-3.5 py-2.5 text-sm outline-none focus:border-orange-400 focus:ring-2 focus:ring-orange-100"
                />
              </div>

              {mode === "register" && (
                <>
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className="mb-1 block text-xs font-bold text-stone-700">City</label>
                      <select
                        value={city}
                        onChange={(e) => setCity(e.target.value)}
                        className="w-full rounded-xl border border-stone-200 px-3 py-2.5 text-sm outline-none focus:border-orange-400 focus:ring-2 focus:ring-orange-100"
                      >
                        {CITIES.map((c) => (
                          <option key={c} value={c}>
                            {c}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label className="mb-1 block text-xs font-bold text-stone-700">
                        Default Budget (₹)
                      </label>
                      <input
                        type="number"
                        min={50}
                        value={budget}
                        onChange={(e) => setBudget(e.target.value)}
                        placeholder="500"
                        className="w-full rounded-xl border border-stone-200 px-3.5 py-2.5 text-sm outline-none focus:border-orange-400 focus:ring-2 focus:ring-orange-100"
                      />
                    </div>
                  </div>

                  <div>
                    <label className="mb-1 block text-xs font-bold text-stone-700">
                      Delivery Address
                    </label>
                    <input
                      type="text"
                      value={address}
                      onChange={(e) => setAddress(e.target.value)}
                      placeholder="Flat / Street / Landmark"
                      className="w-full rounded-xl border border-stone-200 px-3.5 py-2.5 text-sm outline-none focus:border-orange-400 focus:ring-2 focus:ring-orange-100"
                    />
                  </div>

                  <div>
                    <label className="mb-1.5 block text-xs font-bold text-stone-700">
                      Diet Preference
                    </label>
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                      {DIET_OPTIONS.map((opt) => (
                        <button
                          key={opt.value}
                          type="button"
                          onClick={() => setDiet(opt.value)}
                          className={`rounded-xl border py-2 text-xs font-bold transition ${
                            diet === opt.value
                              ? "border-orange-500 bg-orange-50 text-orange-700"
                              : "border-stone-200 text-stone-600 hover:bg-stone-50"
                          }`}
                        >
                          {opt.label}
                        </button>
                      ))}
                    </div>
                  </div>

                  <div>
                    <label className="mb-1.5 block text-xs font-bold text-stone-700">
                      Allergens to Strictly Block
                    </label>
                    <div className="flex flex-wrap gap-1.5">
                      {COMMON_ALLERGENS.map((item) => {
                        const active = allergens.includes(item);
                        return (
                          <button
                            key={item}
                            type="button"
                            onClick={() => toggleAllergen(item)}
                            className={`rounded-full border px-3 py-1 text-xs font-semibold transition ${
                              active
                                ? "border-rose-500 bg-rose-50 text-rose-700"
                                : "border-stone-200 text-stone-600 hover:bg-stone-50"
                            }`}
                          >
                            {active ? `✕ ${item}` : item}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                </>
              )}

              <button
                type="submit"
                disabled={submitting}
                className="w-full rounded-xl bg-gradient-to-r from-orange-500 to-rose-500 py-3 text-sm font-bold text-white shadow-lg shadow-orange-200 transition hover:brightness-105 disabled:opacity-60"
              >
                {submitting
                  ? "Please wait..."
                  : mode === "login"
                  ? "Sign In to Twiggy Genie"
                  : "Create Account & Start Ordering"}
              </button>
            </form>

            <div className="mt-5 pt-4 border-t border-stone-100 flex flex-col items-center gap-2 text-center">
              <Link
                to="/owner/login"
                className="inline-flex items-center gap-1.5 text-xs font-bold text-stone-600 hover:text-orange-600 transition"
              >
                Restaurant Owner? Open Partner Portal →
              </Link>
              <Link
                to="/admin/login"
                className="inline-flex items-center gap-1.5 text-xs font-semibold text-stone-500 hover:text-emerald-700 transition"
              >
                Admin Login →
              </Link>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
