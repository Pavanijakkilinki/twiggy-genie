import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, getStoredToken, setStoredToken } from "../services/api";
import type { Cart, DietType, User } from "../types/api";

interface Toast {
  id: number;
  message: string;
  type: "success" | "error" | "info";
}

interface AuthContextValue {
  user: User | null;
  cart: Cart | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (payload: {
    name: string;
    email: string;
    password: string;
    city: string;
    delivery_address: string;
    diet: DietType;
    allergens: string[];
    default_budget?: number;
  }) => Promise<void>;
  logout: () => void;
  refreshProfile: () => Promise<void>;
  refreshCart: () => Promise<void>;
  setCart: (cart: Cart) => void;
  showToast: (message: string, type?: "success" | "error" | "info") => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [cart, setCart] = useState<Cart | null>(null);
  const [loading, setLoading] = useState(true);
  const [toasts, setToasts] = useState<Toast[]>([]);

  const showToast = useCallback((message: string, type: "success" | "error" | "info" = "info") => {
    const id = Date.now() + Math.random();
    setToasts((prev) => [...prev, { id, message, type }]);
    window.setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 3600);
  }, []);

  const refreshProfile = useCallback(async () => {
    const profile = await api.getProfile();
    setUser(profile);
  }, []);

  const refreshCart = useCallback(async () => {
    try {
      const data = await api.getCart();
      setCart(data);
    } catch {
      // Ignore if unauthenticated
    }
  }, []);

  useEffect(() => {
    async function bootstrap() {
      const token = getStoredToken();
      if (!token) {
        setLoading(false);
        return;
      }
      try {
        const [profile, cartData] = await Promise.all([api.getProfile(), api.getCart()]);
        setUser(profile);
        setCart(cartData);
      } catch {
        setStoredToken(null);
        setUser(null);
        setCart(null);
      } finally {
        setLoading(false);
      }
    }
    bootstrap();
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const res = await api.login({ email, password });
    setStoredToken(res.access_token);
    setUser(res.user);
    const cartData = await api.getCart();
    setCart(cartData);
    showToast(`Welcome back, ${res.user.name}!`, "success");
  }, [showToast]);

  const register = useCallback(
    async (payload: {
      name: string;
      email: string;
      password: string;
      city: string;
      delivery_address: string;
      diet: DietType;
      allergens: string[];
      default_budget?: number;
    }) => {
      const res = await api.register(payload);
      setStoredToken(res.access_token);
      setUser(res.user);
      const cartData = await api.getCart();
      setCart(cartData);
      showToast(`Account created! Welcome to Twiggy Genie, ${res.user.name}.`, "success");
    },
    [showToast]
  );

  const logout = useCallback(() => {
    setStoredToken(null);
    setUser(null);
    setCart(null);
    showToast("Signed out successfully.", "info");
  }, [showToast]);

  return (
    <AuthContext.Provider
      value={{
        user,
        cart,
        loading,
        login,
        register,
        logout,
        refreshProfile,
        refreshCart,
        setCart,
        showToast,
      }}
    >
      {children}
      {/* Floating Toast Notifications */}
      <div className="fixed bottom-4 right-4 z-50 flex flex-col gap-2 max-w-sm">
        {toasts.map((t) => (
          <div
            key={t.id}
            className={`px-4 py-3 rounded-xl shadow-lg text-sm font-medium text-white transition-all ${
              t.type === "success"
                ? "bg-emerald-600"
                : t.type === "error"
                ? "bg-rose-600"
                : "bg-stone-800"
            }`}
          >
            {t.message}
          </div>
        ))}
      </div>
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
