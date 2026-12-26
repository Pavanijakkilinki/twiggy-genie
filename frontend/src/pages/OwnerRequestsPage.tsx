import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Eye, RefreshCw, X, XCircle } from "lucide-react";
import { AdminLayout } from "../components/AdminLayout";
import { ApiError, adminApi } from "../services/api";
import type { AdminOwnerRegistrationItem } from "../types/api";

const TABS = [
  { key: "pending", label: "Pending Admin Approval" },
  { key: "unverified", label: "Pending Email Verification" },
  { key: "approved", label: "Approved" },
  { key: "rejected", label: "Rejected" },
];

export function OwnerRequestsPage() {
  const [tab, setTab] = useState("pending");
  const [items, setItems] = useState<AdminOwnerRegistrationItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [banner, setBanner] = useState<{ text: string; type: "success" | "error" | "info" } | null>(
    null
  );

  const [detailTarget, setDetailTarget] = useState<AdminOwnerRegistrationItem | null>(null);
  const [approveTarget, setApproveTarget] = useState<AdminOwnerRegistrationItem | null>(null);
  const [approveNote, setApproveNote] = useState("");
  const [rejectTarget, setRejectTarget] = useState<AdminOwnerRegistrationItem | null>(null);
  const [rejectReason, setRejectReason] = useState("");

  const load = useCallback(async (status: string) => {
    setLoading(true);
    try {
      const data = await adminApi.listRegistrations(status);
      // Defense-in-depth: Pending Admin Approval tab only displays verified emails
      setItems(
        status === "pending"
          ? data.filter((r) => r.email_verified && r.approval_status === "PENDING_ADMIN_APPROVAL")
          : data
      );
    } catch (err) {
      setBanner({
        text: err instanceof ApiError ? err.message : "Could not load owner requests.",
        type: "error",
      });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(tab);
  }, [tab, load]);

  async function handleConfirmApprove() {
    if (!approveTarget) return;
    setBusyId(approveTarget.id);
    try {
      await adminApi.approveRegistration(
        approveTarget.id,
        approveNote.trim() || "Verified and approved by Admin"
      );
      setBanner({
        text: `Approved ${approveTarget.name} for ${approveTarget.restaurant_name} (${approveTarget.restaurant_id}).`,
        type: "success",
      });
      setApproveTarget(null);
      setApproveNote("");
      await load(tab);
    } catch (err) {
      setBanner({
        text: err instanceof ApiError ? err.message : "Approval failed.",
        type: "error",
      });
    } finally {
      setBusyId(null);
    }
  }

  async function handleConfirmReject() {
    if (!rejectTarget) return;
    const reason = rejectReason.trim();
    if (reason.length < 3) return;
    setBusyId(rejectTarget.id);
    try {
      await adminApi.rejectRegistration(rejectTarget.id, reason);
      setBanner({
        text: `Rejected registration #${rejectTarget.id} (${rejectTarget.restaurant_id}).`,
        type: "info",
      });
      setRejectTarget(null);
      setRejectReason("");
      await load(tab);
    } catch (err) {
      setBanner({
        text: err instanceof ApiError ? err.message : "Rejection failed.",
        type: "error",
      });
    } finally {
      setBusyId(null);
    }
  }

  return (
    <AdminLayout
      title="Owner Registration Requests"
      subtitle="Review verified owner applications and approve or reject restaurant access"
      actions={
        <button
          onClick={() => void load(tab)}
          className="inline-flex items-center gap-1.5 rounded-xl border border-stone-200 bg-white px-3.5 py-2 text-xs font-bold text-stone-700 hover:bg-stone-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      }
    >
      <div className="space-y-5">
        {banner && (
          <div
            className={`flex items-center justify-between rounded-2xl border px-4 py-3 text-xs font-bold ${
              banner.type === "success"
                ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                : banner.type === "error"
                ? "border-rose-200 bg-rose-50 text-rose-800"
                : "border-sky-200 bg-sky-50 text-sky-900"
            }`}
          >
            <span>{banner.text}</span>
            <button onClick={() => setBanner(null)} className="ml-3">
              <X className="h-4 w-4" />
            </button>
          </div>
        )}

        <div className="flex flex-wrap gap-2">
          {TABS.map((t) => (
            <button
              key={t.key}
              onClick={() => setTab(t.key)}
              className={`rounded-full px-4 py-2 text-xs font-bold transition ${
                tab === t.key
                  ? "bg-stone-900 text-white"
                  : "border border-stone-200 bg-white text-stone-600 hover:border-stone-400"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        <div className="rounded-3xl border border-stone-200 bg-white shadow-sm overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-stone-50 border-b border-stone-200 text-stone-500 uppercase tracking-wider text-[10.5px]">
                <tr>
                  <th className="px-4 py-3 font-bold">Owner ID</th>
                  <th className="px-4 py-3 font-bold">Owner Name</th>
                  <th className="px-4 py-3 font-bold">Restaurant</th>
                  <th className="px-4 py-3 font-bold">Registered Email</th>
                  <th className="px-4 py-3 font-bold">Email Verified</th>
                  <th className="px-4 py-3 font-bold">Approval Status</th>
                  <th className="px-4 py-3 font-bold">Registered</th>
                  <th className="px-4 py-3 font-bold text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-stone-100">
                {loading ? (
                  <tr>
                    <td colSpan={8} className="px-4 py-12 text-center text-stone-400">
                      Loading registrations…
                    </td>
                  </tr>
                ) : items.length === 0 ? (
                  <tr>
                    <td colSpan={8} className="px-4 py-12 text-center text-stone-500">
                      No registration requests found in this section.
                    </td>
                  </tr>
                ) : (
                  items.map((item) => {
                    const canApprove =
                      item.email_verified && item.approval_status === "PENDING_ADMIN_APPROVAL";
                    const canReject =
                      item.approval_status === "PENDING_ADMIN_APPROVAL" ||
                      item.approval_status === "PENDING_EMAIL_VERIFICATION";
                    const busy = busyId === item.id;
                    return (
                      <tr key={item.id} className="hover:bg-stone-50/70">
                        <td className="px-4 py-3.5 font-mono font-bold text-stone-700">
                          #{item.id}
                        </td>
                        <td className="px-4 py-3.5 font-bold text-stone-900">{item.name}</td>
                        <td className="px-4 py-3.5">
                          <div className="font-semibold text-stone-800">{item.restaurant_name}</div>
                          <div className="font-mono text-[10.5px] text-orange-700">
                            {item.restaurant_id} · {item.restaurant_city}
                          </div>
                        </td>
                        <td className="px-4 py-3.5 text-stone-700 break-all">{item.email}</td>
                        <td className="px-4 py-3.5">
                          <span
                            className={`rounded-full px-2.5 py-0.5 text-[10.5px] font-bold ${
                              item.email_verified
                                ? "bg-emerald-100 text-emerald-700"
                                : "bg-amber-100 text-amber-800"
                            }`}
                          >
                            {item.email_verified ? "Verified" : "Unverified"}
                          </span>
                        </td>
                        <td className="px-4 py-3.5">
                          <span className="rounded-full bg-stone-100 px-2.5 py-0.5 text-[10.5px] font-bold text-stone-700">
                            {item.approval_status.replace(/_/g, " ")}
                          </span>
                        </td>
                        <td className="px-4 py-3.5 text-stone-500 whitespace-nowrap">
                          {new Date(item.created_at).toLocaleDateString()}
                        </td>
                        <td className="px-4 py-3.5">
                          <div className="flex items-center justify-end gap-1.5 whitespace-nowrap">
                            <button
                              onClick={() => setDetailTarget(item)}
                              className="inline-flex items-center gap-1 rounded-lg border border-stone-200 bg-white px-2.5 py-1.5 text-[11px] font-bold text-stone-700 hover:bg-stone-50"
                            >
                              <Eye className="h-3.5 w-3.5" />
                              Details
                            </button>
                            {canApprove && (
                              <button
                                disabled={busy}
                                onClick={() => {
                                  setApproveTarget(item);
                                  setApproveNote("");
                                }}
                                className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2.5 py-1.5 text-[11px] font-bold text-white hover:bg-emerald-700 disabled:opacity-50"
                              >
                                <CheckCircle2 className="h-3.5 w-3.5" />
                                Approve
                              </button>
                            )}
                            {canReject && (
                              <button
                                disabled={busy}
                                onClick={() => {
                                  setRejectTarget(item);
                                  setRejectReason("");
                                }}
                                className="inline-flex items-center gap-1 rounded-lg border border-rose-300 bg-rose-50 px-2.5 py-1.5 text-[11px] font-bold text-rose-700 hover:bg-rose-100 disabled:opacity-50"
                              >
                                <XCircle className="h-3.5 w-3.5" />
                                Reject
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* View Details Modal */}
      {detailTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-stone-950/60 p-4 backdrop-blur-sm">
          <div className="w-full max-w-md rounded-3xl bg-white p-6 shadow-2xl space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-extrabold text-stone-900">Registration Details</h2>
              <button onClick={() => setDetailTarget(null)} className="text-stone-400">
                <X className="h-5 w-5" />
              </button>
            </div>
            <dl className="grid grid-cols-2 gap-y-2.5 gap-x-3 text-xs">
              <dt className="text-stone-500 font-semibold">Owner ID</dt>
              <dd className="font-mono font-bold text-stone-900">#{detailTarget.id}</dd>
              <dt className="text-stone-500 font-semibold">Owner Name</dt>
              <dd className="font-bold text-stone-900">{detailTarget.name}</dd>
              <dt className="text-stone-500 font-semibold">Restaurant</dt>
              <dd className="font-semibold text-stone-900">
                {detailTarget.restaurant_name} ({detailTarget.restaurant_id})
              </dd>
              <dt className="text-stone-500 font-semibold">City</dt>
              <dd className="text-stone-800">{detailTarget.restaurant_city}</dd>
              <dt className="text-stone-500 font-semibold">Registered Email</dt>
              <dd className="text-stone-900 break-all">{detailTarget.email}</dd>
              <dt className="text-stone-500 font-semibold">Locked Canonical Email</dt>
              <dd className="text-stone-900 break-all">
                {detailTarget.verified_email || "Not locked yet"}
              </dd>
              <dt className="text-stone-500 font-semibold">Email Verification</dt>
              <dd className="font-bold">{detailTarget.email_verified ? "Verified" : "Unverified"}</dd>
              <dt className="text-stone-500 font-semibold">Approval Status</dt>
              <dd className="font-bold">{detailTarget.approval_status.replace(/_/g, " ")}</dd>
              <dt className="text-stone-500 font-semibold">Created</dt>
              <dd>{new Date(detailTarget.created_at).toLocaleString()}</dd>
              {detailTarget.admin_notes && (
                <>
                  <dt className="text-stone-500 font-semibold">Admin Notes</dt>
                  <dd className="text-stone-800">{detailTarget.admin_notes}</dd>
                </>
              )}
            </dl>
            <button
              onClick={() => setDetailTarget(null)}
              className="w-full rounded-xl bg-stone-900 py-2.5 text-xs font-bold text-white"
            >
              Close
            </button>
          </div>
        </div>
      )}

      {/* Approve Confirmation Modal */}
      {approveTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-stone-950/60 p-4 backdrop-blur-sm">
          <div className="w-full max-w-md rounded-3xl bg-white p-6 shadow-2xl space-y-4">
            <h2 className="text-lg font-extrabold text-stone-900">Confirm Owner Approval</h2>
            <p className="text-xs text-stone-600 leading-relaxed">
              Approve <strong>{approveTarget.name}</strong> ({approveTarget.email}) as the primary
              owner of{" "}
              <strong>
                {approveTarget.restaurant_name} ({approveTarget.restaurant_id})
              </strong>
              ? They will be able to sign in immediately using their verified email and self-created
              password.
            </p>
            <textarea
              rows={2}
              value={approveNote}
              onChange={(e) => setApproveNote(e.target.value)}
              placeholder="Optional approval note…"
              className="w-full rounded-xl border border-stone-200 px-3.5 py-2 text-xs outline-none focus:border-emerald-500"
            />
            <div className="flex gap-2">
              <button
                onClick={() => setApproveTarget(null)}
                className="flex-1 rounded-xl border border-stone-200 py-2.5 text-xs font-bold"
              >
                Cancel
              </button>
              <button
                disabled={busyId === approveTarget.id}
                onClick={() => void handleConfirmApprove()}
                className="flex-1 rounded-xl bg-emerald-600 py-2.5 text-xs font-extrabold text-white hover:bg-emerald-700 disabled:opacity-50"
              >
                Confirm Approval
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Reject Reason Modal */}
      {rejectTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-stone-950/60 p-4 backdrop-blur-sm">
          <div className="w-full max-w-md rounded-3xl bg-white p-6 shadow-2xl space-y-4">
            <h2 className="text-lg font-extrabold text-stone-900">Reject Registration</h2>
            <p className="text-xs text-stone-500">
              {rejectTarget.name} ({rejectTarget.email}) — {rejectTarget.restaurant_id}. The record
              will be preserved and login will be blocked.
            </p>
            <textarea
              rows={3}
              value={rejectReason}
              onChange={(e) => setRejectReason(e.target.value)}
              placeholder="Reason for rejection (minimum 3 characters, required)…"
              className="w-full rounded-xl border border-stone-200 px-3.5 py-2.5 text-sm outline-none focus:border-rose-400"
            />
            <div className="flex gap-2">
              <button
                onClick={() => setRejectTarget(null)}
                className="flex-1 rounded-xl border border-stone-200 py-2.5 text-xs font-bold"
              >
                Cancel
              </button>
              <button
                disabled={rejectReason.trim().length < 3 || busyId === rejectTarget.id}
                onClick={() => void handleConfirmReject()}
                className="flex-1 rounded-xl bg-rose-600 py-2.5 text-xs font-extrabold text-white disabled:opacity-50"
              >
                Confirm Rejection
              </button>
            </div>
          </div>
        </div>
      )}
    </AdminLayout>
  );
}
