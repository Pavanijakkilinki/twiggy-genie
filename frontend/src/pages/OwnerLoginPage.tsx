import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import {
  AlertTriangle,
  ArrowLeft,
  Building2,
  CheckCircle2,
  ChefHat,
  ChevronRight,
  Circle,
  Clock,
  Eye,
  EyeOff,
  Loader2,
  MailCheck,
  MapPin,
  Search,
  ShieldCheck,
  Store,
  XCircle,
} from "lucide-react";
import { ApiError, getStoredOwnerToken, ownerApi, setStoredOwnerToken } from "../services/api";
import type {
  OwnerCitySummary,
  OwnerDirectoryRestaurant,
  OwnerRegisterResponse,
} from "../types/api";

type LoginStep = "city" | "restaurant" | "auth";
type AuthMode = "login" | "register";
type PostRegisterStage = "form" | "verify_otp" | "pending_approval";

export function OwnerLoginPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const resetSuccess = (location.state as { resetSuccess?: string } | null)?.resetSuccess || null;

  const [step, setStep] = useState<LoginStep>("city");
  const [authMode, setAuthMode] = useState<AuthMode>("login");
  const [regStage, setRegStage] = useState<PostRegisterStage>("form");

  // Step 1: Cities
  const [cities, setCities] = useState<OwnerCitySummary[]>([]);
  const [loadingCities, setLoadingCities] = useState(true);
  const [citiesError, setCitiesError] = useState<string | null>(null);
  const [selectedCity, setSelectedCity] = useState<string | null>(null);

  // Step 2: Restaurants
  const [restaurants, setRestaurants] = useState<OwnerDirectoryRestaurant[]>([]);
  const [loadingRestaurants, setLoadingRestaurants] = useState(false);
  const [restaurantsError, setRestaurantsError] = useState<string | null>(null);
  const [restaurantSearch, setRestaurantSearch] = useState("");
  const [selectedRestaurant, setSelectedRestaurant] = useState<OwnerDirectoryRestaurant | null>(
    null
  );

  // Login form state
  const [loginEmail, setLoginEmail] = useState("");
  const [loginPassword, setLoginPassword] = useState("");
  const [showLoginPw, setShowLoginPw] = useState(false);
  const [loginSubmitting, setLoginSubmitting] = useState(false);
  const [loginError, setLoginError] = useState<string | null>(null);
  const [loginErrorCode, setLoginErrorCode] = useState<string | null>(null);

  // Registration form state
  const [fullName, setFullName] = useState("");
  const [regEmail, setRegEmail] = useState("");
  const [regPassword, setRegPassword] = useState("");
  const [regConfirmPassword, setRegConfirmPassword] = useState("");
  const [showRegPw, setShowRegPw] = useState(false);
  const [showRegConfirmPw, setShowRegConfirmPw] = useState(false);
  const [regSubmitting, setRegSubmitting] = useState(false);
  const [regError, setRegError] = useState<string | null>(null);
  const [regErrorCode, setRegErrorCode] = useState<string | null>(null);
  const [regResult, setRegResult] = useState<OwnerRegisterResponse | null>(null);

  // Inline OTP verification state
  const [otpCode, setOtpCode] = useState("");
  const [verifySubmitting, setVerifySubmitting] = useState(false);
  const [verifyError, setVerifyError] = useState<string | null>(null);
  const [resending, setResending] = useState(false);
  const [resendMessage, setResendMessage] = useState<string | null>(null);
  const [resendDelivered, setResendDelivered] = useState(false);

  useEffect(() => {
    const token = getStoredOwnerToken();
    if (!token) return;
    ownerApi
      .me()
      .then(() => navigate("/owner", { replace: true }))
      .catch(() => setStoredOwnerToken(null));
  }, [navigate]);

  const loadCities = useCallback(async () => {
    setLoadingCities(true);
    setCitiesError(null);
    try {
      const data = await ownerApi.listCities();
      setCities(data);
    } catch (err) {
      setCitiesError(
        err instanceof ApiError ? err.message : "Could not load cities from the server."
      );
    } finally {
      setLoadingCities(false);
    }
  }, []);

  useEffect(() => {
    void loadCities();
  }, [loadCities]);

  const loadRestaurants = useCallback(async (city: string) => {
    setLoadingRestaurants(true);
    setRestaurantsError(null);
    setRestaurants([]);
    try {
      const data = await ownerApi.listRestaurantsByCity(city);
      setRestaurants(data);
    } catch (err) {
      setRestaurantsError(
        err instanceof ApiError
          ? err.message
          : `Could not load restaurants in ${city}. Please try again.`
      );
    } finally {
      setLoadingRestaurants(false);
    }
  }, []);

  function clearAuthForms() {
    setLoginEmail("");
    setLoginPassword("");
    setLoginError(null);
    setLoginErrorCode(null);
    setFullName("");
    setRegEmail("");
    setRegPassword("");
    setRegConfirmPassword("");
    setRegError(null);
    setRegErrorCode(null);
    setRegResult(null);
    setOtpCode("");
    setVerifyError(null);
    setResending(false);
    setResendMessage(null);
    setResendDelivered(false);
    setRegStage("form");
  }

  function handleSelectCity(city: string) {
    setSelectedCity(city);
    setSelectedRestaurant(null);
    setRestaurantSearch("");
    clearAuthForms();
    setStep("restaurant");
    void loadRestaurants(city);
  }

  function handleSelectRestaurant(rest: OwnerDirectoryRestaurant) {
    setSelectedRestaurant(rest);
    clearAuthForms();
    // Default to Login if a real verified owner already owns this restaurant
    setAuthMode(rest.has_active_owner ? "login" : "login");
    setStep("auth");
  }

  function handleBackToCity() {
    setSelectedCity(null);
    setSelectedRestaurant(null);
    setRestaurants([]);
    setRestaurantSearch("");
    clearAuthForms();
    setStep("city");
  }

  function handleBackToRestaurant() {
    setSelectedRestaurant(null);
    clearAuthForms();
    setStep("restaurant");
  }

  const filteredRestaurants = useMemo(() => {
    const q = restaurantSearch.trim().toLowerCase();
    if (!q) return restaurants;
    return restaurants.filter(
      (r) =>
        r.name.toLowerCase().includes(q) ||
        r.id.toLowerCase().includes(q) ||
        r.city.toLowerCase().includes(q)
    );
  }, [restaurants, restaurantSearch]);

  const pwChecks = useMemo(
    () => [
      { label: "8+ characters", ok: regPassword.length >= 8 },
      { label: "Uppercase letter", ok: /[A-Z]/.test(regPassword) },
      { label: "Lowercase letter", ok: /[a-z]/.test(regPassword) },
      { label: "Number", ok: /\d/.test(regPassword) },
      { label: "Special character", ok: /[^A-Za-z0-9]/.test(regPassword) },
      { label: "Passwords match", ok: regPassword.length > 0 && regPassword === regConfirmPassword },
    ],
    [regPassword, regConfirmPassword]
  );
  const regPwValid = pwChecks.every((c) => c.ok);

  async function handleLoginSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedRestaurant) return;
    setLoginError(null);
    setLoginErrorCode(null);
    setLoginSubmitting(true);
    try {
      const res = await ownerApi.login({
        email: loginEmail.trim(),
        password: loginPassword,
        restaurant_id: selectedRestaurant.id,
      });
      setStoredOwnerToken(res.access_token);
      navigate("/owner", { replace: true });
    } catch (err) {
      if (err instanceof ApiError) {
        setLoginError(err.message);
        setLoginErrorCode(err.code);
      } else {
        setLoginError("Could not sign in. Please check your credentials and try again.");
      }
    } finally {
      setLoginSubmitting(false);
    }
  }

  async function handleRegisterSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedRestaurant) return;
    setRegError(null);
    setRegErrorCode(null);
    if (!regPwValid) {
      setRegError("Please satisfy all password security requirements and confirm your password.");
      return;
    }
    setRegSubmitting(true);
    try {
      const resp = await ownerApi.register({
        restaurant_id: selectedRestaurant.id,
        full_name: fullName.trim(),
        email: regEmail.trim(),
        password: regPassword,
        confirm_password: regConfirmPassword,
      });
      setRegResult(resp);
      setOtpCode("");
      setVerifyError(null);
      setResendMessage(null);
      setResendDelivered(false);
      setRegStage("verify_otp");
    } catch (err) {
      if (err instanceof ApiError) {
        setRegError(err.message);
        setRegErrorCode(err.code);
      } else {
        setRegError("Could not submit registration. Please try again.");
      }
    } finally {
      setRegSubmitting(false);
    }
  }

  async function handleVerifyOtpSubmit(e: React.FormEvent) {
    e.preventDefault();
    const emailToVerify = regResult?.email || regEmail.trim();
    if (!emailToVerify || otpCode.trim().length !== 6) {
      setVerifyError("Enter the 6-digit verification code.");
      return;
    }
    setVerifyError(null);
    setVerifySubmitting(true);
    try {
      await ownerApi.verifyEmail({
        email: emailToVerify,
        otp: otpCode.trim(),
      });
      setRegStage("pending_approval");
      if (selectedCity) {
        void loadRestaurants(selectedCity);
      }
    } catch (err) {
      setVerifyError(
        err instanceof ApiError ? err.message : "Could not verify email. Please try again."
      );
    } finally {
      setVerifySubmitting(false);
    }
  }

  async function handleResendOtp() {
    const emailToVerify = regResult?.email || regEmail.trim();
    if (!emailToVerify || resending) return;
    setResending(true);
    setResendMessage(null);
    setResendDelivered(false);
    setVerifyError(null);
    try {
      const resp = await ownerApi.resendVerification(emailToVerify);
      setResendDelivered(Boolean(resp.email_configured));
      setResendMessage(
        resp.delivery_notice ? `${resp.message} ${resp.delivery_notice}` : resp.message
      );
    } catch (err) {
      setVerifyError(err instanceof ApiError ? err.message : "Could not resend code.");
    } finally {
      setResending(false);
    }
  }

  const stepMeta: Array<{ key: LoginStep; num: number; label: string }> = [
    { key: "city", num: 1, label: "City" },
    { key: "restaurant", num: 2, label: "Restaurant" },
    { key: "auth", num: 3, label: "Owner Access" },
  ];
  const currentStepIdx = stepMeta.findIndex((s) => s.key === step);

  return (
    <div className="min-h-screen bg-stone-950 text-stone-100 flex flex-col justify-center px-4 py-8 sm:py-10">
      <div className="mx-auto w-full max-w-5xl grid lg:grid-cols-12 rounded-3xl overflow-hidden border border-stone-800 shadow-2xl bg-stone-900">
        {/* Left Partner Branding Panel */}
        <div className="lg:col-span-4 relative flex flex-col justify-between p-7 sm:p-8 bg-gradient-to-br from-stone-900 via-stone-900 to-orange-950/60 border-b lg:border-b-0 lg:border-r border-stone-800">
          <div className="space-y-6">
            <div className="flex items-center gap-3">
              <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-gradient-to-br from-orange-500 to-amber-500 shadow-lg shadow-orange-950/60">
                <Store className="h-6 w-6 text-white" />
              </div>
              <div>
                <div className="text-xl font-extrabold tracking-tight text-white">
                  Twiggy <span className="text-orange-400">Partner</span>
                </div>
                <div className="text-xs font-medium text-stone-400">Restaurant Owner Portal</div>
              </div>
            </div>

            <div className="space-y-2.5">
              <h1 className="text-2xl font-extrabold leading-tight text-white">
                Verified restaurant ownership.
              </h1>
              <p className="text-xs sm:text-sm text-stone-300 leading-relaxed">
                Every restaurant owner registers with their own personal email and self-created
                password, verifies their email, and awaits Admin approval before activation.
              </p>
            </div>

            <div className="space-y-2.5 text-xs text-stone-300">
              <div className="flex items-start gap-2.5">
                <ShieldCheck className="h-4 w-4 text-emerald-400 shrink-0 mt-0.5" />
                <span>One authorized primary owner per restaurant — no shared passwords.</span>
              </div>
              <div className="flex items-start gap-2.5">
                <ChefHat className="h-4 w-4 text-orange-400 shrink-0 mt-0.5" />
                <span>
                  Live order flow: PLACED → ACCEPTED → PREPARING → OUT FOR DELIVERY → DELIVERED
                </span>
              </div>
            </div>
          </div>

          <div className="mt-7 pt-5 border-t border-stone-800 flex flex-col gap-2">
            <Link
              to="/auth"
              className="inline-flex items-center gap-1.5 text-xs font-semibold text-orange-400 hover:text-orange-300 transition"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              Back to Customer Sign In
            </Link>
            <Link
              to="/admin"
              className="text-[11px] font-medium text-stone-500 hover:text-stone-300 transition"
            >
              Admin? Review Owner Approvals →
            </Link>
          </div>
        </div>

        {/* Right 3-Step Panel */}
        <div className="lg:col-span-8 p-6 sm:p-8 lg:p-9 space-y-6 bg-stone-900">
          {/* Step Indicator */}
          <div className="flex items-center gap-2 sm:gap-3">
            {stepMeta.map((item, idx) => {
              const done = idx < currentStepIdx;
              const active = idx === currentStepIdx;
              return (
                <React.Fragment key={item.key}>
                  <div className="flex items-center gap-2 min-w-0">
                    <span
                      className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-xs font-extrabold transition ${
                        done
                          ? "bg-emerald-500 text-white"
                          : active
                          ? "bg-orange-500 text-white ring-4 ring-orange-500/20"
                          : "bg-stone-800 text-stone-500"
                      }`}
                    >
                      {done ? <CheckCircle2 className="h-4 w-4" /> : item.num}
                    </span>
                    <span
                      className={`text-xs font-bold truncate ${
                        active ? "text-white" : done ? "text-emerald-400" : "text-stone-500"
                      }`}
                    >
                      {item.label}
                    </span>
                  </div>
                  {idx < stepMeta.length - 1 && (
                    <div
                      className={`h-0.5 flex-1 rounded-full transition ${
                        done ? "bg-emerald-500" : "bg-stone-800"
                      }`}
                    />
                  )}
                </React.Fragment>
              );
            })}
          </div>

          {resetSuccess && (
            <div className="flex items-start gap-2 rounded-xl border border-emerald-500/40 bg-emerald-500/10 px-3.5 py-2.5 text-xs font-semibold text-emerald-300">
              <CheckCircle2 className="h-4 w-4 shrink-0 mt-0.5" />
              <span>{resetSuccess}</span>
            </div>
          )}

          {/* STEP 1: SELECT CITY */}
          {step === "city" && (
            <div className="space-y-4">
              <div>
                <h2 className="text-xl font-extrabold text-white">Select City</h2>
                <p className="mt-1 text-xs text-stone-400">
                  Choose the city where your restaurant operates
                </p>
              </div>

              {loadingCities ? (
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
                  {[1, 2, 3, 4, 5, 6].map((n) => (
                    <div key={n} className="h-24 animate-pulse rounded-2xl bg-stone-800/80" />
                  ))}
                </div>
              ) : citiesError ? (
                <div className="rounded-2xl border border-rose-500/40 bg-rose-500/10 p-4 text-xs text-rose-200 space-y-3">
                  <div className="font-semibold">{citiesError}</div>
                  <button
                    type="button"
                    onClick={() => void loadCities()}
                    className="rounded-xl bg-stone-800 border border-stone-700 px-3.5 py-2 font-bold text-white hover:bg-stone-700"
                  >
                    Retry
                  </button>
                </div>
              ) : (
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
                  {cities.map((item) => (
                    <button
                      key={item.city}
                      type="button"
                      onClick={() => handleSelectCity(item.city)}
                      className="group flex flex-col justify-between rounded-2xl border border-stone-800 bg-stone-950/70 p-4 text-left transition hover:border-orange-500/70 hover:bg-stone-800/80"
                    >
                      <div className="flex items-center justify-between w-full">
                        <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-orange-500/15 text-orange-400 group-hover:bg-orange-500 group-hover:text-white transition">
                          <MapPin className="h-4 w-4" />
                        </span>
                        <ChevronRight className="h-4 w-4 text-stone-600 group-hover:text-orange-400 transition" />
                      </div>
                      <div className="mt-3">
                        <div className="text-sm font-extrabold text-white">{item.city}</div>
                        <div className="text-[11px] font-medium text-stone-400">
                          {item.restaurant_count}{" "}
                          {item.restaurant_count === 1 ? "restaurant" : "restaurants"}
                        </div>
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* STEP 2: SELECT RESTAURANT */}
          {step === "restaurant" && selectedCity && (
            <div className="space-y-4">
              <div>
                <button
                  type="button"
                  onClick={handleBackToCity}
                  className="mb-2 inline-flex items-center gap-1 text-xs font-semibold text-orange-400 hover:text-orange-300 transition"
                >
                  <ArrowLeft className="h-3.5 w-3.5" />
                  Change City
                </button>
                <h2 className="text-xl font-extrabold text-white">
                  Select Restaurant in {selectedCity}
                </h2>
                <p className="mt-0.5 text-xs text-stone-400">
                  {loadingRestaurants
                    ? "Loading restaurants from database…"
                    : `Showing ${filteredRestaurants.length} of ${restaurants.length} restaurants`}
                </p>
              </div>

              {!loadingRestaurants && !restaurantsError && restaurants.length > 0 && (
                <div className="relative">
                  <Search className="absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-stone-500" />
                  <input
                    type="text"
                    value={restaurantSearch}
                    onChange={(e) => setRestaurantSearch(e.target.value)}
                    placeholder="Search by restaurant name or ID (e.g., R001)…"
                    className="w-full rounded-xl border border-stone-700 bg-stone-950 pl-10 pr-3.5 py-2.5 text-sm text-white placeholder:text-stone-500 outline-none focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20"
                  />
                </div>
              )}

              {loadingRestaurants ? (
                <div className="flex flex-col items-center justify-center gap-2 rounded-2xl border border-stone-800 bg-stone-950/50 py-14 text-xs text-stone-400">
                  <Loader2 className="h-6 w-6 animate-spin text-orange-400" />
                  Loading {selectedCity} restaurants…
                </div>
              ) : restaurantsError ? (
                <div className="rounded-2xl border border-rose-500/40 bg-rose-500/10 p-4 text-xs text-rose-200 space-y-3">
                  <div className="font-semibold">{restaurantsError}</div>
                  <button
                    type="button"
                    onClick={() => void loadRestaurants(selectedCity)}
                    className="rounded-xl bg-stone-800 border border-stone-700 px-3.5 py-2 font-bold text-white hover:bg-stone-700"
                  >
                    Retry
                  </button>
                </div>
              ) : filteredRestaurants.length === 0 ? (
                <div className="rounded-2xl border border-dashed border-stone-700 py-10 text-center text-xs text-stone-400">
                  No restaurants match &ldquo;{restaurantSearch}&rdquo; in {selectedCity}.
                </div>
              ) : (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 max-h-[360px] overflow-y-auto pr-1">
                  {filteredRestaurants.map((rest) => (
                    <button
                      key={rest.id}
                      type="button"
                      onClick={() => handleSelectRestaurant(rest)}
                      className="group flex items-center justify-between gap-3 rounded-2xl border border-stone-800 bg-stone-950/70 px-4 py-3 text-left transition hover:border-orange-500/70 hover:bg-stone-800/80"
                    >
                      <div className="flex items-center gap-3 min-w-0">
                        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-stone-800 text-orange-400 group-hover:bg-orange-500 group-hover:text-white transition">
                          <Building2 className="h-4 w-4" />
                        </span>
                        <div className="min-w-0">
                          <div className="truncate text-sm font-bold text-white">{rest.name}</div>
                          <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[11px] text-stone-400">
                            <span className="rounded bg-orange-500/15 border border-orange-500/30 px-1.5 py-0.5 font-mono text-[10px] font-bold text-orange-300">
                              {rest.id}
                            </span>
                            <span>{rest.city}</span>
                            {rest.has_active_owner ? (
                              <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-[9.5px] font-bold text-emerald-300">
                                Verified Owner
                              </span>
                            ) : rest.has_pending_claim ? (
                              <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[9.5px] font-bold text-amber-300">
                                Pending Approval
                              </span>
                            ) : (
                              <span className="rounded bg-sky-500/15 px-1.5 py-0.5 text-[9.5px] font-bold text-sky-300">
                                Open to Claim
                              </span>
                            )}
                          </div>
                        </div>
                      </div>
                      <ChevronRight className="h-4 w-4 shrink-0 text-stone-600 group-hover:text-orange-400 transition" />
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* STEP 3: EXISTING OWNER LOGIN OR FIRST TIME REGISTRATION */}
          {step === "auth" && selectedRestaurant && (
            <div className="space-y-5">
              <div className="space-y-3">
                <div className="flex flex-wrap items-center gap-3">
                  <button
                    type="button"
                    onClick={handleBackToRestaurant}
                    className="inline-flex items-center gap-1 text-xs font-semibold text-orange-400 hover:text-orange-300 transition"
                  >
                    <ArrowLeft className="h-3.5 w-3.5" />
                    Change Restaurant
                  </button>
                  <span className="text-stone-700">·</span>
                  <button
                    type="button"
                    onClick={handleBackToCity}
                    className="text-xs font-semibold text-stone-400 hover:text-stone-200 transition"
                  >
                    Change City
                  </button>
                </div>

                {/* Selected Restaurant Banner */}
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-orange-500/30 bg-orange-500/10 px-4 py-3">
                  <div className="flex items-center gap-3 min-w-0">
                    <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-orange-500 text-white">
                      <Store className="h-5 w-5" />
                    </div>
                    <div className="min-w-0">
                      <div className="truncate text-sm font-extrabold text-white">
                        {selectedRestaurant.name}
                      </div>
                      <div className="mt-0.5 flex items-center gap-2 text-xs text-orange-200">
                        <span className="font-mono font-bold">{selectedRestaurant.id}</span>
                        <span>·</span>
                        <span>{selectedRestaurant.city}</span>
                      </div>
                    </div>
                  </div>
                </div>

                {/* Mode Switch */}
                <div className="grid grid-cols-2 rounded-xl bg-stone-950 p-1 border border-stone-800">
                  <button
                    type="button"
                    onClick={() => {
                      setAuthMode("login");
                      setLoginError(null);
                      setLoginErrorCode(null);
                    }}
                    className={`rounded-lg py-2 text-xs sm:text-sm font-bold transition ${
                      authMode === "login"
                        ? "bg-orange-500 text-white shadow-sm"
                        : "text-stone-400 hover:text-white"
                    }`}
                  >
                    Existing Owner Login
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setAuthMode("register");
                      setRegError(null);
                    }}
                    className={`rounded-lg py-2 text-xs sm:text-sm font-bold transition ${
                      authMode === "register"
                        ? "bg-orange-500 text-white shadow-sm"
                        : "text-stone-400 hover:text-white"
                    }`}
                  >
                    First Time Registration
                  </button>
                </div>
              </div>

              {/* EXISTING OWNER LOGIN */}
              {authMode === "login" && (
                <form onSubmit={handleLoginSubmit} className="space-y-4">
                  {loginError && (
                    <div
                      role="alert"
                      className={`rounded-xl border px-3.5 py-3 text-xs font-semibold space-y-2 ${
                        loginErrorCode === "PENDING_ADMIN_APPROVAL"
                          ? "border-amber-500/40 bg-amber-500/10 text-amber-200"
                          : loginErrorCode === "EMAIL_NOT_VERIFIED"
                          ? "border-sky-500/40 bg-sky-500/10 text-sky-200"
                          : "border-rose-500/40 bg-rose-500/10 text-rose-300"
                      }`}
                    >
                      <div className="flex items-start gap-2">
                        {loginErrorCode === "PENDING_ADMIN_APPROVAL" ? (
                          <Clock className="h-4 w-4 shrink-0 mt-0.5 text-amber-400" />
                        ) : loginErrorCode === "EMAIL_NOT_VERIFIED" ? (
                          <MailCheck className="h-4 w-4 shrink-0 mt-0.5 text-sky-400" />
                        ) : (
                          <XCircle className="h-4 w-4 shrink-0 mt-0.5 text-rose-400" />
                        )}
                        <span>{loginError}</span>
                      </div>
                      {loginErrorCode === "EMAIL_NOT_VERIFIED" && (
                        <Link
                          to={`/owner/verify-email?email=${encodeURIComponent(loginEmail.trim())}`}
                          className="inline-block font-bold underline text-sky-300 hover:text-sky-200"
                        >
                          Verify my email address →
                        </Link>
                      )}
                    </div>
                  )}

                  <div>
                    <label className="mb-1.5 block text-xs font-bold text-stone-300">
                      Registered Owner Email
                    </label>
                    <input
                      type="email"
                      required
                      autoComplete="username"
                      value={loginEmail}
                      onChange={(e) => setLoginEmail(e.target.value)}
                      placeholder="Enter registered owner email"
                      className="w-full rounded-xl border border-stone-700 bg-stone-950 px-3.5 py-2.5 text-sm text-white placeholder:text-stone-500 outline-none focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20"
                    />
                  </div>

                  <div>
                    <label className="mb-1.5 block text-xs font-bold text-stone-300">
                      Password
                    </label>
                    <div className="relative">
                      <input
                        type={showLoginPw ? "text" : "password"}
                        required
                        autoComplete="current-password"
                        value={loginPassword}
                        onChange={(e) => setLoginPassword(e.target.value)}
                        placeholder="Enter your password"
                        className="w-full rounded-xl border border-stone-700 bg-stone-950 px-3.5 py-2.5 pr-10 text-sm text-white placeholder:text-stone-500 outline-none focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20"
                      />
                      <button
                        type="button"
                        onClick={() => setShowLoginPw((v) => !v)}
                        className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-lg p-1 text-stone-400 hover:text-stone-200"
                        aria-label={showLoginPw ? "Hide password" : "Show password"}
                      >
                        {showLoginPw ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                      </button>
                    </div>
                    <div className="mt-2 text-right">
                      <Link
                        to="/owner/forgot-password"
                        className="text-xs font-semibold text-orange-400 hover:text-orange-300 transition"
                      >
                        Forgot Password?
                      </Link>
                    </div>
                  </div>

                  <button
                    type="submit"
                    disabled={loginSubmitting}
                    className="flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-orange-500 to-amber-500 py-3 text-sm font-extrabold text-white shadow-lg shadow-orange-950/50 transition hover:brightness-105 disabled:opacity-50"
                  >
                    {loginSubmitting && <Loader2 className="h-4 w-4 animate-spin" />}
                    {loginSubmitting ? "Verifying Owner Account…" : "Login"}
                  </button>
                </form>
              )}

              {/* FIRST TIME REGISTRATION */}
              {authMode === "register" && regStage === "form" && (
                <form onSubmit={handleRegisterSubmit} autoComplete="off" className="space-y-4">
                  {selectedRestaurant.has_active_owner && (
                    <div className="flex items-start gap-2 rounded-xl border border-rose-500/40 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-200">
                      <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5 text-rose-400" />
                      <span>
                        This restaurant already has a verified primary owner account. Registration
                        for a second primary owner will be blocked.
                      </span>
                    </div>
                  )}

                  {selectedRestaurant.has_pending_claim && !selectedRestaurant.has_active_owner && (
                    <div className="flex items-start gap-2 rounded-xl border border-amber-500/40 bg-amber-500/10 px-3.5 py-2.5 text-xs text-amber-200">
                      <Clock className="h-4 w-4 shrink-0 mt-0.5 text-amber-400" />
                      <div className="space-y-1">
                        <div>
                          An ownership registration for this restaurant is currently pending email
                          verification or Admin approval.
                        </div>
                        <Link
                          to="/owner/verify-email"
                          className="inline-block font-bold underline text-amber-300 hover:text-amber-100"
                        >
                          Already registered? Resend Verification Email / Enter OTP →
                        </Link>
                      </div>
                    </div>
                  )}

                  {regError && (
                    <div
                      role="alert"
                      className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-3.5 py-2.5 text-xs font-semibold text-rose-300 space-y-1.5"
                    >
                      <div>{regError}</div>
                      {(regErrorCode === "EMAIL_ALREADY_EXISTS" ||
                        regErrorCode === "REGISTRATION_PENDING") && (
                        <Link
                          to={
                            regEmail.trim()
                              ? `/owner/verify-email?email=${encodeURIComponent(regEmail.trim())}`
                              : "/owner/verify-email"
                          }
                          className="inline-block font-bold underline text-orange-300 hover:text-orange-200"
                        >
                          Pending email verification? Resend Verification Email / Enter OTP →
                        </Link>
                      )}
                    </div>
                  )}

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                    <div>
                      <label className="mb-1.5 block text-xs font-bold text-stone-300">
                        Full Name
                      </label>
                      <input
                        type="text"
                        name="owner-full-name"
                        autoComplete="off"
                        required
                        minLength={2}
                        value={fullName}
                        onChange={(e) => setFullName(e.target.value)}
                        placeholder="Your full name"
                        className="w-full rounded-xl border border-stone-700 bg-stone-950 px-3.5 py-2.5 text-sm text-white placeholder:text-stone-500 outline-none focus:border-orange-500"
                      />
                    </div>
                    <div>
                      <label className="mb-1.5 block text-xs font-bold text-stone-300">
                        Personal Email Address
                      </label>
                      <input
                        type="email"
                        name="owner-personal-email"
                        autoComplete="off"
                        required
                        value={regEmail}
                        onChange={(e) => setRegEmail(e.target.value)}
                        placeholder="Enter your personal email"
                        className="w-full rounded-xl border border-stone-700 bg-stone-950 px-3.5 py-2.5 text-sm text-white placeholder:text-stone-500 outline-none focus:border-orange-500"
                      />
                    </div>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                    <div>
                      <label className="mb-1.5 block text-xs font-bold text-stone-300">
                        Create Password
                      </label>
                      <div className="relative">
                        <input
                          type={showRegPw ? "text" : "password"}
                          required
                          autoComplete="new-password"
                          value={regPassword}
                          onChange={(e) => setRegPassword(e.target.value)}
                          placeholder="Strong password"
                          className="w-full rounded-xl border border-stone-700 bg-stone-950 px-3.5 py-2.5 pr-10 text-sm text-white placeholder:text-stone-500 outline-none focus:border-orange-500"
                        />
                        <button
                          type="button"
                          onClick={() => setShowRegPw((v) => !v)}
                          className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-lg p-1 text-stone-400 hover:text-stone-200"
                        >
                          {showRegPw ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                        </button>
                      </div>
                    </div>
                    <div>
                      <label className="mb-1.5 block text-xs font-bold text-stone-300">
                        Confirm Password
                      </label>
                      <div className="relative">
                        <input
                          type={showRegConfirmPw ? "text" : "password"}
                          required
                          autoComplete="new-password"
                          value={regConfirmPassword}
                          onChange={(e) => setRegConfirmPassword(e.target.value)}
                          placeholder="Re-enter password"
                          className="w-full rounded-xl border border-stone-700 bg-stone-950 px-3.5 py-2.5 pr-10 text-sm text-white placeholder:text-stone-500 outline-none focus:border-orange-500"
                        />
                        <button
                          type="button"
                          onClick={() => setShowRegConfirmPw((v) => !v)}
                          className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-lg p-1 text-stone-400 hover:text-stone-200"
                        >
                          {showRegConfirmPw ? (
                            <EyeOff className="h-4 w-4" />
                          ) : (
                            <Eye className="h-4 w-4" />
                          )}
                        </button>
                      </div>
                    </div>
                  </div>

                  {/* Password strength checklist */}
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-1.5 rounded-2xl border border-stone-800 bg-stone-950/70 p-3">
                    {pwChecks.map((c) => (
                      <div
                        key={c.label}
                        className={`flex items-center gap-1.5 text-[11px] font-medium ${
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

                  <p className="text-[11px] text-stone-400 leading-relaxed">
                    After registration you must verify your email address and wait for Admin
                    approval. You cannot sign in or manage orders until approved.
                  </p>

                  <button
                    type="submit"
                    disabled={regSubmitting || !regPwValid}
                    className="flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-orange-500 to-amber-500 py-3 text-sm font-extrabold text-white shadow-lg shadow-orange-950/50 transition hover:brightness-105 disabled:opacity-50"
                  >
                    {regSubmitting && <Loader2 className="h-4 w-4 animate-spin" />}
                    {regSubmitting ? "Submitting Registration…" : "Register & Verify Email"}
                  </button>
                </form>
              )}

              {/* STEP 3B: INLINE EMAIL OTP VERIFICATION */}
              {authMode === "register" && regStage === "verify_otp" && (
                <div className="space-y-4">
                  <div
                    className={`rounded-2xl border px-4 py-3 text-xs leading-relaxed space-y-1.5 ${
                      regResult?.email_configured
                        ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-200"
                        : "border-amber-500/40 bg-amber-500/10 text-amber-200"
                    }`}
                  >
                    <div className="font-bold flex items-center gap-2">
                      <MailCheck className="h-4 w-4 shrink-0" />
                      {regResult?.message || "Verify your email address"}
                    </div>
                    {regResult?.delivery_notice && (
                      <div className="font-mono text-[11px] break-words opacity-90">
                        {regResult.delivery_notice}
                      </div>
                    )}
                  </div>

                  {verifyError && (
                    <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-3.5 py-2.5 text-xs font-semibold text-rose-300">
                      {verifyError}
                    </div>
                  )}
                  {resendMessage && (
                    <div
                      className={`rounded-xl border px-3.5 py-2.5 text-xs ${
                        resendDelivered
                          ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-200"
                          : "border-amber-500/40 bg-amber-500/10 text-amber-200"
                      }`}
                    >
                      {resendMessage}
                    </div>
                  )}

                  <form onSubmit={handleVerifyOtpSubmit} className="space-y-4">
                    <div>
                      <label className="mb-1.5 block text-xs font-bold text-stone-300">
                        Enter 6-Digit Verification OTP for {regResult?.email || regEmail}
                      </label>
                      <input
                        type="text"
                        inputMode="numeric"
                        maxLength={6}
                        required
                        value={otpCode}
                        onChange={(e) => setOtpCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                        placeholder="000000"
                        className="w-full rounded-xl border border-stone-700 bg-stone-950 px-4 py-3 text-center font-mono text-xl tracking-[0.4em] text-white outline-none focus:border-orange-500"
                      />
                    </div>
                    <button
                      type="submit"
                      disabled={verifySubmitting || otpCode.length !== 6}
                      className="flex w-full items-center justify-center gap-2 rounded-xl bg-emerald-600 py-3 text-sm font-extrabold text-white transition hover:bg-emerald-700 disabled:opacity-50"
                    >
                      {verifySubmitting && <Loader2 className="h-4 w-4 animate-spin" />}
                      {verifySubmitting ? "Verifying…" : "Verify Email & Submit for Approval"}
                    </button>
                  </form>

                  <div className="flex items-center justify-between text-xs pt-1">
                    <button
                      type="button"
                      disabled={resending}
                      onClick={() => void handleResendOtp()}
                      className="inline-flex items-center gap-1.5 font-semibold text-orange-400 hover:text-orange-300 disabled:opacity-50"
                    >
                      {resending && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                      {resending ? "Sending OTP…" : "Resend Verification Email"}
                    </button>
                    <Link
                      to="/owner/verify-email"
                      className="text-stone-400 hover:text-stone-200"
                    >
                      Use verification page
                    </Link>
                  </div>
                </div>
              )}

              {/* STEP 3C: PENDING ADMIN APPROVAL */}
              {authMode === "register" && regStage === "pending_approval" && (
                <div className="rounded-2xl border border-amber-500/40 bg-amber-500/10 p-6 text-center space-y-3">
                  <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-amber-500/20 text-amber-300">
                    <Clock className="h-6 w-6" />
                  </div>
                  <h3 className="text-lg font-extrabold text-white">Pending Admin Approval</h3>
                  <p className="text-xs text-amber-100/90 leading-relaxed max-w-md mx-auto">
                    Your email has been verified for{" "}
                    <strong>
                      {selectedRestaurant.name} ({selectedRestaurant.id})
                    </strong>
                    . An Admin will verify your ownership before activating your account. You will
                    be able to log in with your email and password once approved.
                  </p>
                  <button
                    type="button"
                    onClick={() => {
                      setAuthMode("login");
                      setRegStage("form");
                      setLoginEmail(regResult?.email || regEmail);
                    }}
                    className="mt-2 rounded-xl border border-amber-400/40 bg-stone-900 px-5 py-2 text-xs font-bold text-white hover:bg-stone-800"
                  >
                    Back to Existing Owner Login
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
