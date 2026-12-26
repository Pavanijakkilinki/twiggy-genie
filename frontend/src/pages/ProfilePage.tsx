import React, { useState } from "react";
import { Save, ShieldCheck } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { ApiError, api } from "../services/api";
import type { DietType } from "../types/api";
import { CITIES, COMMON_ALLERGENS } from "../utils/cuisineTheme";

const DIETS: DietType[] = ["veg", "jain", "eggetarian", "nonveg"];

export function ProfilePage() {
  const { user, refreshProfile, showToast } = useAuth();
  const [name, setName] = useState(user?.name || "");
  const [city, setCity] = useState(user?.city || "Bengaluru");
  const [address, setAddress] = useState(user?.delivery_address || "");
  const [diet, setDiet] = useState<DietType>(user?.diet || "veg");
  const [allergens, setAllergens] = useState<string[]>(user?.allergens || []);
  const [budget, setBudget] = useState(user?.default_budget ? String(user.default_budget) : "");
  const [saving, setSaving] = useState(false);

  function toggleAllergen(item: string) {
    setAllergens((prev) =>
      prev.includes(item) ? prev.filter((a) => a !== item) : [...prev, item]
    );
  }

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      await api.updateProfile({
        name: name.trim(),
        city,
        delivery_address: address.trim(),
        diet,
        allergens,
        default_budget: budget ? Number(budget) : null,
      });
      await refreshProfile();
      showToast("Profile & safety preferences updated!", "success");
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : "Failed to save profile.", "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <div>
        <h1 className="text-2xl sm:text-3xl font-extrabold text-stone-900">
          Profile & Safety Rules
        </h1>
        <p className="text-sm text-stone-500">
          These preferences are strictly enforced across both the web app and AI Genie MCP tools.
        </p>
      </div>

      <form
        onSubmit={handleSave}
        className="space-y-5 rounded-3xl border border-orange-100 bg-white p-6 shadow-sm"
      >
        <div className="flex items-center gap-2 rounded-xl bg-emerald-50 border border-emerald-200 px-4 py-2.5 text-xs font-semibold text-emerald-800">
          <ShieldCheck className="h-4 w-4 text-emerald-600" />
          Signed in as <span className="font-bold">{user?.email}</span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label className="mb-1 block text-xs font-bold text-stone-700">Full Name</label>
            <input
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="w-full rounded-xl border border-stone-200 px-3.5 py-2.5 text-sm outline-none focus:border-orange-400"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-bold text-stone-700">City</label>
            <select
              value={city}
              onChange={(e) => setCity(e.target.value)}
              className="w-full rounded-xl border border-stone-200 px-3.5 py-2.5 text-sm outline-none focus:border-orange-400"
            >
              {CITIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div className="sm:col-span-2">
            <label className="mb-1 block text-xs font-bold text-stone-700">Delivery Address</label>
            <input
              type="text"
              value={address}
              onChange={(e) => setAddress(e.target.value)}
              className="w-full rounded-xl border border-stone-200 px-3.5 py-2.5 text-sm outline-none focus:border-orange-400"
            />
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
              className="w-full rounded-xl border border-stone-200 px-3.5 py-2.5 text-sm outline-none focus:border-orange-400"
            />
          </div>
        </div>

        <div>
          <label className="mb-2 block text-xs font-bold text-stone-700">Diet Preference</label>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
            {DIETS.map((d) => (
              <button
                key={d}
                type="button"
                onClick={() => setDiet(d)}
                className={`rounded-xl border py-2.5 text-xs font-bold uppercase transition ${
                  diet === d
                    ? "border-orange-500 bg-orange-50 text-orange-700"
                    : "border-stone-200 text-stone-600 hover:bg-stone-50"
                }`}
              >
                {d}
              </button>
            ))}
          </div>
        </div>

        <div>
          <label className="mb-2 block text-xs font-bold text-stone-700">
            Blocked Allergens
          </label>
          <div className="flex flex-wrap gap-2">
            {COMMON_ALLERGENS.map((item) => {
              const active = allergens.includes(item);
              return (
                <button
                  key={item}
                  type="button"
                  onClick={() => toggleAllergen(item)}
                  className={`rounded-full border px-3.5 py-1.5 text-xs font-bold transition ${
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

        <button
          type="submit"
          disabled={saving}
          className="inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-orange-500 to-rose-500 px-6 py-3 text-sm font-bold text-white shadow-lg shadow-orange-200 transition hover:brightness-105 disabled:opacity-60"
        >
          <Save className="h-4 w-4" />
          {saving ? "Saving..." : "Save Preferences"}
        </button>
      </form>
    </div>
  );
}
