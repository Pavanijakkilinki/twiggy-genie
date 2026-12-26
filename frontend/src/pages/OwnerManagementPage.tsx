import { useCallback, useEffect, useState } from "react";
import {
  History,
  Mail,
  PauseCircle,
  PlayCircle,
  RefreshCw,
  Search,
  X,
} from "lucide-react";
import { AdminLayout } from "../components/AdminLayout";
import { ApiError, adminApi } from "../services/api";
import type {
  AdminEmailAuditLogItem,
  AdminEmailChangeRequestItem,
  AdminOwnerRegistrationItem,
} from "../types/api";

export function OwnerManagementPage() {
  const [owners, setOwners] = useState<AdminOwnerRegistrationItem[]>([]);
  const [emailChanges, setEmailChanges] = useState<AdminEmailChangeRequestItem[]>([]);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [includeDemo, setIncludeDemo] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [banner, setBanner] = useState<{ text: string; type: "success" | "error" | "info" } | null>(
    null
  );

  // Email change modal
  const [changeTarget, setChangeTarget] = useState<AdminOwnerRegistrationItem | null>(null);
  const [newEmail, setNewEmail] = useState("");
  const [changeReason, setChangeReason] = useState("");
  const [confirmOtpTarget, setConfirmOtpTarget] = useState<AdminEmailChangeRequestItem | null>(null);
  const [confirmOtp, setConfirmOtp] = useState("");

  // Audit log modal
  const [auditOwner, setAuditOwner] = useState<AdminOwnerRegistrationItem | null>(null);
  const [auditLogs, setAuditLogs] = useState<AdminEmailAuditLogItem[]>([]);
  const [auditLoading, setAuditLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [ownersData, chgData] = await Promise.all([
        adminApi.listOwners({
          status: statusFilter,
          search: search.trim() || undefined,
          include_demo: includeDemo,
        }),
        adminApi.listEmailChangeRequests(true),
      ]);
      setOwners(ownersData);
      setEmailChanges(chgData);
    } catch (err) {
      setBanner({
        text: err instanceof ApiError ? err.message : "Could not load owners.",
        type: "error",
      });
    } finally {
      setLoading(false);
    }
  }, [statusFilter, search, includeDemo]);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleSuspend(owner: AdminOwnerRegistrationItem) {
    setBusyId(owner.id);
    try {
      await adminApi.suspendOwner(owner.id, "Suspended by Admin");
      setBanner({ text: `Suspended ${owner.name} (${owner.restaurant_id}).`, type: "info" });
      await load();
    } catch (err) {
      setBanner({
        text: err instanceof ApiError ? err.message : "Could not suspend owner.",
        type: "error",
      });
    } finally {
      setBusyId(null);
    }
  }

  async function handleReactivate(owner: AdminOwnerRegistrationItem) {
    setBusyId(owner.id);
    try {
      await adminApi.reactivateOwner(owner.id, "Reactivated by Admin");
      setBanner({ text: `Reactivated ${owner.name} (${owner.restaurant_id}).`, type: "success" });
      await load();
    } catch (err) {
      setBanner({
        text: err instanceof ApiError ? err.message : "Could not reactivate owner.",
        type: "error",
      });
    } finally {
      setBusyId(null);
    }
  }

  async function handleOpenAudit(owner: AdminOwnerRegistrationItem) {
    setAuditOwner(owner);
    setAuditLogs([]);
    setAuditLoading(true);
    try {
      const logs = await adminApi.getEmailAuditLogs(owner.id);
      setAuditLogs(logs);
    } catch (err) {
      setBanner({
        text: err instanceof ApiError ? err.message : "Could not load audit logs.",
        type: "error",
      });
    } finally {
      setAuditLoading(false);
    }
  }

  async function handleSubmitEmailChangeRequest() {
    if (!changeTarget) return;
    setBusyId(changeTarget.id);
    try {
      const res = await adminApi.requestEmailChange(
        changeTarget.id,
        newEmail.trim(),
        changeReason.trim()
      );
      setBanner({
        text: res.delivery_notice ? `${res.message} ${res.delivery_notice}` : res.message,
        type: res.email_configured ? "success" : "info",
      });
      setChangeTarget(null);
      setNewEmail("");
      setChangeReason("");
      await load();
    } catch (err) {
      setBanner({
        text: err instanceof ApiError ? err.message : "Could not initiate email change.",
        type: "error",
      });
    } finally {
      setBusyId(null);
    }
  }

  async function handleConfirmEmailChangeOtp() {
    if (!confirmOtpTarget) return;
    setBusyId(confirmOtpTarget.owner_id);
    try {
      await adminApi.confirmEmailChange(confirmOtpTarget.owner_id, confirmOtp.trim());
      setBanner({
        text: `Verified and updated locked email for ${confirmOtpTarget.restaurant_id}. Audit log recorded.`,
        type: "success",
      });
      setConfirmOtpTarget(null);
      setConfirmOtp("");
      await load();
    } catch (err) {
      setBanner({
        text: err instanceof ApiError ? err.message : "OTP confirmation failed.",
        type: "error",
      });
    } finally {
      setBusyId(null);
    }
  }

  return (
    <AdminLayout
      title="Owner Management"
      subtitle="Manage restaurant owners, account status, verified email changes, and audit logs"
      actions={
        <button
          onClick={() => void load()}
          className="inline-flex items-center gap-1.5 rounded-xl border border-stone-200 bg-white px-3.5 py-2 text-xs font-bold text-stone-700 hover:bg-stone-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      }
    >
      <div className="space-y-6">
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

        {/* Filters */}
        <div className="flex flex-wrap items-center gap-3">
          <div className="relative flex-1 min-w-[220px]">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-stone-400" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search owner name, email, or restaurant ID…"
              className="w-full rounded-xl border border-stone-200 bg-white pl-9 pr-3 py-2 text-xs outline-none focus:border-emerald-500"
            />
          </div>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-xl border border-stone-200 bg-white px-3 py-2 text-xs font-semibold text-stone-700"
          >
            <option value="all">All statuses</option>
            <option value="approved">Approved</option>
            <option value="pending">Pending Admin Approval</option>
            <option value="unverified">Pending Email Verification</option>
            <option value="suspended">Suspended</option>
            <option value="rejected">Rejected</option>
            <option value="demo">Legacy Demo</option>
          </select>
          <label className="inline-flex items-center gap-2 text-xs font-semibold text-stone-600 cursor-pointer">
            <input
              type="checkbox"
              checked={includeDemo}
              onChange={(e) => setIncludeDemo(e.target.checked)}
              className="rounded border-stone-300"
            />
            Show legacy demo accounts
          </label>
        </div>

        {/* Owners Table */}
        <div className="rounded-3xl border border-stone-200 bg-white shadow-sm overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-stone-50 border-b border-stone-200 text-stone-500 uppercase tracking-wider text-[10.5px]">
                <tr>
                  <th className="px-4 py-3 font-bold">Owner</th>
                  <th className="px-4 py-3 font-bold">Restaurant</th>
                  <th className="px-4 py-3 font-bold">Locked Email</th>
                  <th className="px-4 py-3 font-bold">Status</th>
                  <th className="px-4 py-3 font-bold text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-stone-100">
                {loading ? (
                  <tr>
                    <td colSpan={5} className="px-4 py-12 text-center text-stone-400">
                      Loading owners…
                    </td>
                  </tr>
                ) : owners.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="px-4 py-12 text-center text-stone-500">
                      No owners match the current filters.
                    </td>
                  </tr>
                ) : (
                  owners.map((owner) => {
                    const busy = busyId === owner.id;
                    return (
                      <tr key={owner.id} className="hover:bg-stone-50/70">
                        <td className="px-4 py-3.5">
                          <div className="font-bold text-stone-900">
                            {owner.name}{" "}
                            <span className="font-mono text-[10px] text-stone-400">#{owner.id}</span>
                          </div>
                          {owner.is_demo_account && (
                            <span className="inline-block mt-0.5 rounded bg-purple-100 px-1.5 py-0.5 text-[10px] font-bold text-purple-700">
                              Legacy Demo
                            </span>
                          )}
                        </td>
                        <td className="px-4 py-3.5">
                          <div className="font-semibold text-stone-800">{owner.restaurant_name}</div>
                          <div className="font-mono text-[10.5px] text-orange-700">
                            {owner.restaurant_id} · {owner.restaurant_city}
                          </div>
                        </td>
                        <td className="px-4 py-3.5 break-all">
                          <div className="text-stone-800">{owner.verified_email || owner.email}</div>
                          <div className="text-[10.5px] text-stone-400">
                            {owner.email_verified ? "Verified & Locked" : "Unverified"}
                          </div>
                        </td>
                        <td className="px-4 py-3.5">
                          <div className="flex flex-wrap gap-1.5">
                            <span className="rounded-full bg-stone-100 px-2 py-0.5 text-[10.5px] font-bold text-stone-700">
                              {owner.approval_status.replace(/_/g, " ")}
                            </span>
                            <span
                              className={`rounded-full px-2 py-0.5 text-[10.5px] font-bold ${
                                owner.is_active
                                  ? "bg-emerald-100 text-emerald-700"
                                  : "bg-rose-100 text-rose-700"
                              }`}
                            >
                              {owner.is_active ? "Active" : "Inactive"}
                            </span>
                          </div>
                        </td>
                        <td className="px-4 py-3.5">
                          <div className="flex items-center justify-end gap-1.5 whitespace-nowrap">
                            {owner.is_active && (
                              <button
                                disabled={busy}
                                onClick={() => void handleSuspend(owner)}
                                className="inline-flex items-center gap-1 rounded-lg border border-amber-300 bg-amber-50 px-2.5 py-1.5 text-[11px] font-bold text-amber-800 hover:bg-amber-100 disabled:opacity-50"
                              >
                                <PauseCircle className="h-3.5 w-3.5" />
                                Suspend
                              </button>
                            )}
                            {!owner.is_active &&
                              owner.email_verified &&
                              owner.approval_status === "APPROVED" && (
                                <button
                                  disabled={busy}
                                  onClick={() => void handleReactivate(owner)}
                                  className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2.5 py-1.5 text-[11px] font-bold text-white hover:bg-emerald-700 disabled:opacity-50"
                                >
                                  <PlayCircle className="h-3.5 w-3.5" />
                                  Reactivate
                                </button>
                              )}
                            {owner.email_verified && (
                              <button
                                disabled={busy}
                                onClick={() => {
                                  setChangeTarget(owner);
                                  setNewEmail("");
                                  setChangeReason("");
                                }}
                                className="inline-flex items-center gap-1 rounded-lg border border-stone-200 bg-white px-2.5 py-1.5 text-[11px] font-bold text-stone-700 hover:bg-stone-50"
                              >
                                <Mail className="h-3.5 w-3.5" />
                                Change Email
                              </button>
                            )}
                            <button
                              onClick={() => void handleOpenAudit(owner)}
                              className="inline-flex items-center gap-1 rounded-lg border border-stone-200 bg-white px-2.5 py-1.5 text-[11px] font-bold text-stone-700 hover:bg-stone-50"
                            >
                              <History className="h-3.5 w-3.5" />
                              Audit Log
                            </button>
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

        {/* Pending Email-Change Requests */}
        <section className="rounded-3xl border border-stone-200 bg-white p-6 shadow-sm space-y-3">
          <h2 className="text-base font-extrabold text-stone-900">
            Pending Admin Email-Change Requests
          </h2>
          {emailChanges.length === 0 ? (
            <p className="text-xs text-stone-500">No pending email-change requests.</p>
          ) : (
            <div className="divide-y divide-stone-100">
              {emailChanges.map((req) => (
                <div key={req.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                  <div className="text-xs space-y-0.5">
                    <div className="font-bold text-stone-900">
                      {req.owner_name} · {req.restaurant_name} ({req.restaurant_id})
                    </div>
                    <div className="text-stone-600">
                      {req.old_email} → <strong>{req.new_email}</strong>
                    </div>
                    <div className="text-stone-400">Reason: {req.reason}</div>
                  </div>
                  <button
                    onClick={() => {
                      setConfirmOtpTarget(req);
                      setConfirmOtp("");
                    }}
                    className="rounded-xl bg-emerald-600 px-3.5 py-2 text-xs font-bold text-white hover:bg-emerald-700"
                  >
                    Confirm New Email OTP
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      {/* Initiate Email Change Modal */}
      {changeTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-stone-950/60 p-4 backdrop-blur-sm">
          <div className="w-full max-w-md rounded-3xl bg-white p-6 shadow-2xl space-y-4">
            <h2 className="text-lg font-extrabold text-stone-900">Admin Email Change</h2>
            <p className="text-xs text-stone-500">
              Current locked email: <strong>{changeTarget.verified_email || changeTarget.email}</strong>.
              A 6-digit OTP will be sent to the new email before any update takes effect.
            </p>
            <input
              type="email"
              value={newEmail}
              onChange={(e) => setNewEmail(e.target.value)}
              placeholder="New verified email address"
              className="w-full rounded-xl border border-stone-200 px-3.5 py-2.5 text-sm outline-none focus:border-emerald-500"
            />
            <textarea
              rows={2}
              value={changeReason}
              onChange={(e) => setChangeReason(e.target.value)}
              placeholder="Reason for email change (minimum 5 characters, required)…"
              className="w-full rounded-xl border border-stone-200 px-3.5 py-2 text-xs outline-none focus:border-emerald-500"
            />
            <div className="flex gap-2">
              <button
                onClick={() => setChangeTarget(null)}
                className="flex-1 rounded-xl border border-stone-200 py-2.5 text-xs font-bold"
              >
                Cancel
              </button>
              <button
                disabled={!newEmail.trim() || changeReason.trim().length < 5 || busyId === changeTarget.id}
                onClick={() => void handleSubmitEmailChangeRequest()}
                className="flex-1 rounded-xl bg-emerald-600 py-2.5 text-xs font-extrabold text-white disabled:opacity-50"
              >
                Send Verification OTP
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Confirm Email Change OTP Modal */}
      {confirmOtpTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-stone-950/60 p-4 backdrop-blur-sm">
          <div className="w-full max-w-md rounded-3xl bg-white p-6 shadow-2xl space-y-4">
            <h2 className="text-lg font-extrabold text-stone-900">Confirm New Email OTP</h2>
            <p className="text-xs text-stone-500">
              Enter the 6-digit OTP sent to <strong>{confirmOtpTarget.new_email}</strong>.
            </p>
            <input
              type="text"
              inputMode="numeric"
              maxLength={6}
              value={confirmOtp}
              onChange={(e) => setConfirmOtp(e.target.value.replace(/\D/g, "").slice(0, 6))}
              placeholder="000000"
              className="w-full rounded-xl border border-stone-200 px-4 py-3 text-center font-mono text-xl tracking-[0.4em]"
            />
            <div className="flex gap-2">
              <button
                onClick={() => setConfirmOtpTarget(null)}
                className="flex-1 rounded-xl border border-stone-200 py-2.5 text-xs font-bold"
              >
                Cancel
              </button>
              <button
                disabled={confirmOtp.length !== 6 || busyId === confirmOtpTarget.owner_id}
                onClick={() => void handleConfirmEmailChangeOtp()}
                className="flex-1 rounded-xl bg-emerald-600 py-2.5 text-xs font-extrabold text-white disabled:opacity-50"
              >
                Confirm & Record Audit
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Audit Log Modal */}
      {auditOwner && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-stone-950/60 p-4 backdrop-blur-sm">
          <div className="w-full max-w-lg rounded-3xl bg-white p-6 shadow-2xl space-y-4">
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-lg font-extrabold text-stone-900">Email Change Audit Log</h2>
                <p className="text-xs text-stone-500">
                  {auditOwner.name} ({auditOwner.restaurant_id})
                </p>
              </div>
              <button onClick={() => setAuditOwner(null)} className="text-stone-400">
                <X className="h-5 w-5" />
              </button>
            </div>
            {auditLoading ? (
              <p className="text-xs text-stone-400 py-6 text-center">Loading audit history…</p>
            ) : auditLogs.length === 0 ? (
              <p className="text-xs text-stone-500 py-6 text-center">
                No email changes have been recorded for this owner.
              </p>
            ) : (
              <div className="max-h-72 overflow-y-auto divide-y divide-stone-100 text-xs">
                {auditLogs.map((log) => (
                  <div key={log.id} className="py-3 space-y-1">
                    <div className="font-bold text-stone-900">
                      {log.old_email} → {log.new_email}
                    </div>
                    <div className="text-stone-600">Reason: {log.reason}</div>
                    <div className="text-stone-400">
                      By {log.changed_by_admin_email} ·{" "}
                      {new Date(log.verified_at).toLocaleString()}
                    </div>
                  </div>
                ))}
              </div>
            )}
            <button
              onClick={() => setAuditOwner(null)}
              className="w-full rounded-xl bg-stone-900 py-2.5 text-xs font-bold text-white"
            >
              Close
            </button>
          </div>
        </div>
      )}
    </AdminLayout>
  );
}
