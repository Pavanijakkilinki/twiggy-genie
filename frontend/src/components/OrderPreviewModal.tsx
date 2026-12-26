import { useState } from "react";
import { AlertTriangle, CheckCircle2, Clock, MapPin, ShieldCheck, X } from "lucide-react";
import type { OrderPreview } from "../types/api";
import { formatINR } from "../utils/cuisineTheme";

interface Props {
  preview: OrderPreview;
  placing: boolean;
  onConfirm: (confirmHighValue: boolean) => Promise<void>;
  onClose: () => void;
}

export function OrderPreviewModal({ preview, placing, onConfirm, onClose }: Props) {
  const [confirmHighValue, setConfirmHighValue] = useState(false);
  const needsHV = preview.pricing.requires_high_value_confirmation;
  const expiryTime = new Date(preview.expires_at).toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
  });

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-stone-950/60 p-4 backdrop-blur-sm">
      <div className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-3xl bg-white shadow-2xl">
        {/* Header */}
        <div className="sticky top-0 flex items-center justify-between border-b border-stone-100 bg-white px-6 py-4 rounded-t-3xl">
          <div>
            <h2 className="text-lg font-extrabold text-stone-900">Confirm Your Order</h2>
            <p className="text-xs font-medium text-stone-500">
              {preview.restaurant_name} ({preview.restaurant_id})
            </p>
          </div>
          <button
            onClick={onClose}
            className="rounded-xl p-2 text-stone-400 hover:bg-stone-100 hover:text-stone-700"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="space-y-5 p-6">
          {/* Confirmation ID badge */}
          <div className="flex items-center justify-between rounded-2xl bg-orange-50 border border-orange-200 px-4 py-3">
            <div className="flex items-center gap-2.5">
              <ShieldCheck className="h-5 w-5 text-orange-600" />
              <div>
                <div className="text-[11px] font-bold uppercase tracking-wider text-orange-700">
                  Confirmation ID
                </div>
                <div className="font-mono text-xs font-bold text-stone-900">
                  {preview.confirmation_id}
                </div>
              </div>
            </div>
            <div className="text-right text-[11px] text-stone-600">
              Expires at <span className="font-bold text-stone-900">{expiryTime}</span>
            </div>
          </div>

          {/* Delivery Info */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 rounded-2xl bg-stone-50 p-4 text-xs">
            <div className="flex items-start gap-2">
              <MapPin className="h-4 w-4 shrink-0 text-orange-500 mt-0.5" />
              <div>
                <div className="font-bold text-stone-800">Delivery Address</div>
                <div className="text-stone-600">{preview.delivery_address}</div>
                <div className="text-stone-500">{preview.delivery_city}</div>
              </div>
            </div>
            <div className="flex items-start gap-2">
              <Clock className="h-4 w-4 shrink-0 text-orange-500 mt-0.5" />
              <div>
                <div className="font-bold text-stone-800">
                  Estimated ETA: {preview.estimated_eta_minutes} min
                </div>
                <div className="text-stone-600">
                  Prep {preview.estimated_prep_minutes}m + Travel {preview.estimated_travel_minutes}m
                </div>
                <div className="text-[10px] text-stone-400">Haversine estimate (no live traffic)</div>
              </div>
            </div>
          </div>

          {/* Items */}
          <div className="space-y-2">
            <div className="text-xs font-bold uppercase tracking-wider text-stone-400">
              Order Items
            </div>
            {preview.items.map((item) => (
              <div
                key={item.dish_id}
                className="flex items-center justify-between rounded-xl border border-stone-100 px-3.5 py-2.5 text-sm"
              >
                <div>
                  <span className="font-semibold text-stone-900">{item.dish_name}</span>
                  <span className="ml-2 text-xs text-stone-500">× {item.quantity}</span>
                </div>
                <span className="font-bold text-stone-800">{formatINR(item.line_total)}</span>
              </div>
            ))}
          </div>

          {/* Pricing Breakdown */}
          <div className="space-y-2 rounded-2xl border border-stone-200 p-4 text-sm">
            <div className="flex justify-between text-stone-600">
              <span>Subtotal</span>
              <span>{formatINR(preview.pricing.subtotal)}</span>
            </div>
            <div className="flex justify-between text-stone-600">
              <span>Delivery Fee</span>
              <span>{formatINR(preview.pricing.delivery_fee)}</span>
            </div>
            <div className="flex justify-between text-stone-600">
              <span>Platform Fee</span>
              <span>{formatINR(preview.pricing.platform_fee)}</span>
            </div>
            <div className="flex justify-between text-stone-600">
              <span>Taxes (5% GST)</span>
              <span>{formatINR(preview.pricing.taxes)}</span>
            </div>
            <div className="flex justify-between border-t border-stone-200 pt-2.5 text-base font-extrabold text-stone-900">
              <span>Final Total</span>
              <span className="text-orange-600">{formatINR(preview.pricing.total_amount)}</span>
            </div>
          </div>

          {/* High-Value Confirmation Warning */}
          {needsHV && (
            <div className="rounded-2xl border-2 border-amber-400 bg-amber-50 p-4">
              <div className="flex items-start gap-2.5 text-amber-900">
                <AlertTriangle className="h-5 w-5 shrink-0 text-amber-600 mt-0.5" />
                <div className="text-xs leading-relaxed">
                  <div className="font-extrabold text-sm">High-Value Order Confirmation</div>
                  <p className="mt-1">
                    {preview.high_value_warning ||
                      `This order exceeds ₹${preview.pricing.high_value_threshold}. Please explicitly confirm before placing.`}
                  </p>
                </div>
              </div>
              <label className="mt-3 flex items-center gap-2.5 text-xs font-bold text-amber-950 cursor-pointer">
                <input
                  type="checkbox"
                  checked={confirmHighValue}
                  onChange={(e) => setConfirmHighValue(e.target.checked)}
                  className="h-4 w-4 rounded border-amber-400 text-orange-600 focus:ring-orange-500"
                />
                I explicitly confirm placing this high-value order of{" "}
                {formatINR(preview.pricing.total_amount)}.
              </label>
            </div>
          )}

          {/* Actions */}
          <div className="flex gap-3 pt-1">
            <button
              onClick={onClose}
              disabled={placing}
              className="flex-1 rounded-xl border border-stone-200 py-3 text-sm font-bold text-stone-700 hover:bg-stone-50"
            >
              Back to Cart
            </button>
            <button
              onClick={() => onConfirm(needsHV ? confirmHighValue : false)}
              disabled={placing || (needsHV && !confirmHighValue)}
              className="flex flex-1 items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-orange-500 to-rose-500 py-3 text-sm font-bold text-white shadow-lg shadow-orange-200 transition hover:brightness-105 disabled:opacity-50 disabled:cursor-not-allowed"
            >
              <CheckCircle2 className="h-4 w-4" />
              {placing ? "Placing Order..." : "Confirm & Place Order"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
