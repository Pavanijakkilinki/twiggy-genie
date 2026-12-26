import React from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { AdminDashboardPage } from "./pages/AdminDashboardPage";
import { AdminLoginPage } from "./pages/AdminLoginPage";
import { OwnerManagementPage } from "./pages/OwnerManagementPage";
import { OwnerRequestsPage } from "./pages/OwnerRequestsPage";
import { AuthPage } from "./pages/AuthPage";
import { CartPage } from "./pages/CartPage";
import { GenieChatPage } from "./pages/GenieChatPage";
import { HomePage } from "./pages/HomePage";
import { MenuPage } from "./pages/MenuPage";
import { OrdersPage } from "./pages/OrdersPage";
import { OwnerDashboardPage } from "./pages/OwnerDashboardPage";
import { OwnerForgotPasswordPage } from "./pages/OwnerForgotPasswordPage";
import { OwnerLoginPage } from "./pages/OwnerLoginPage";
import { OwnerResetPasswordPage } from "./pages/OwnerResetPasswordPage";
import { OwnerVerifyEmailPage } from "./pages/OwnerVerifyEmailPage";
import { ProfilePage } from "./pages/ProfilePage";
import { RestaurantsPage } from "./pages/RestaurantsPage";

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth();
  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#FFFBF5]">
        <div className="h-10 w-10 animate-spin rounded-full border-4 border-orange-200 border-t-orange-500" />
      </div>
    );
  }
  if (!user) return <Navigate to="/auth" replace />;
  return <Layout>{children}</Layout>;
}

export function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/auth" element={<AuthPage />} />
          <Route path="/owner/login" element={<OwnerLoginPage />} />
          <Route path="/owner/verify-email" element={<OwnerVerifyEmailPage />} />
          <Route path="/owner/forgot-password" element={<OwnerForgotPasswordPage />} />
          <Route path="/owner/reset-password" element={<OwnerResetPasswordPage />} />
          <Route path="/owner" element={<OwnerDashboardPage />} />
          <Route path="/admin" element={<Navigate to="/admin/dashboard" replace />} />
          <Route path="/admin/login" element={<AdminLoginPage />} />
          <Route path="/admin/dashboard" element={<AdminDashboardPage />} />
          <Route path="/admin/owner-requests" element={<OwnerRequestsPage />} />
          <Route path="/admin/owners" element={<OwnerManagementPage />} />
          <Route
            path="/"
            element={
              <ProtectedRoute>
                <HomePage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/restaurants"
            element={
              <ProtectedRoute>
                <RestaurantsPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/restaurants/:restaurantId"
            element={
              <ProtectedRoute>
                <MenuPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/cart"
            element={
              <ProtectedRoute>
                <CartPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/orders"
            element={
              <ProtectedRoute>
                <OrdersPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/genie"
            element={
              <ProtectedRoute>
                <GenieChatPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/profile"
            element={
              <ProtectedRoute>
                <ProfilePage />
              </ProtectedRoute>
            }
          />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}

export default App;
