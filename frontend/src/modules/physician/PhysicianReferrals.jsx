import { useId, useState } from "react";
import { useOutletContext } from "react-router-dom";

import { PageHeader } from "../../shared/WorkspaceShell.jsx";
import { describeError, isUnconfirmed } from "../../shared/taskApi.js";
import { useRemote } from "../../shared/useRemote.js";
import { Badge, EmptyMessage, ErrorMessage, LoadingMessage, Panel, RefreshButton } from "../../shared/workspaceUi.jsx";
import {
  APPROVAL_KIND_LABELS,
  EMPTY_DECISION,
  MAX_CLARIFICATION,
  buildDecisionPayload,
  describeDecisionResult,
  formatDateTime,
  statusTone,
  validateDecision,
} from "./physician.js";
import { decideApproval, getApproval, listApprovals } from "./physicianApi.js";

/** Presentational: one referral or correction and, while it is pending, the decision form. */
export function ReferralDetail({ detail, onDecide }) {
  const baseId = useId();
  const [form, setForm] = useState(EMPTY_DECISION);
  const [touched, setTouched] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const errors = touched ? validateDecision(form) : {};
  const isCorrection = detail.kind === "correction";

  async function handleSubmit(event) {
    event.preventDefault();
    setTouched(true);
    if (busy || Object.keys(validateDecision(form)).length > 0) return;
    setBusy(true);
    setError("");
    try {
      await onDecide(buildDecisionPayload(form, detail));
    } catch (requestError) {
      setError(isUnconfirmed(requestError) ? `${describeError(requestError)} Refresh before deciding again.` : describeError(requestError));
      setBusy(false);
    }
  }

  return (
    <div>
      <div className="ph-record-top">
        <h3 className="ws-section-title">{detail.title ?? APPROVAL_KIND_LABELS[detail.kind]}</h3>
        <Badge tone={statusTone(detail.status)}>{detail.status}</Badge>
      </div>
      <dl className="ph-facts">
        <div><dt>Type</dt><dd>{APPROVAL_KIND_LABELS[detail.kind]}</dd></div>
        <div><dt>Patient</dt><dd>{detail.patient_name ?? `Patient ${detail.patient_id}`}</dd></div>
        <div><dt>Received</dt><dd>{formatDateTime(detail.created_at) ?? "—"}</dd></div>
        {detail.appointment_label && <div><dt>Requested appointment</dt><dd>{detail.appointment_label}</dd></div>}
      </dl>

      {!isCorrection && (
        <div className="ph-compare">
          <div>
            <h4>Request</h4>
            <p>{detail.task_description ?? "No description was provided."}</p>
            {detail.appointment_reason && <p>Patient&apos;s reason: {detail.appointment_reason}</p>}
          </div>
          <div className="ph-proposed">
            <h4>Technician&apos;s internal case note</h4>
            <p>{detail.internal_note ?? "No note was provided."}</p>
          </div>
        </div>
      )}
      {isCorrection && (
        <div className="ph-compare">
          <div><h4>Recorded treatment now</h4><p>{detail.current_treatment ?? "Not recorded"}</p></div>
          <div className="ph-proposed"><h4>Patient&apos;s proposed correction</h4><p>{detail.proposed_treatment ?? "Not available"}</p></div>
        </div>
      )}

      {detail.clarification && (
        <div className="ph-record"><h4>Your clarification</h4><p>{detail.clarification}</p></div>
      )}
      {!detail.can_decide && (
        <p className="ws-form-note">
          Decided{formatDateTime(detail.reviewed_at) ? ` on ${formatDateTime(detail.reviewed_at)}` : ""}. A decision cannot be changed.
        </p>
      )}

      {detail.can_decide && (
        <form aria-busy={busy} className="ws-form ph-form" noValidate onSubmit={handleSubmit}>
          <h4 className="ws-section-title">Your decision</h4>
          <p className="ws-form-note">
            {isCorrection
              ? "You decide whether the correction is clinically right. The care team closes the request afterwards."
              : "You give the clinical clarification. The Technician still approves or rejects the patient's request itself."}
          </p>
          <fieldset className="ph-actions" disabled={busy}>
            <legend className="ws-visually-hidden">Decision</legend>
            {["Approved", "Rejected"].map((value) => (
              <label className="ph-check" key={value}>
                <input
                  checked={form.decision === value}
                  name={`${baseId}-decision`}
                  onChange={() => setForm((current) => ({ ...current, decision: value }))}
                  type="radio"
                  value={value}
                />
                <span>{value === "Approved" ? "Approve" : "Reject"}</span>
              </label>
            ))}
          </fieldset>
          {errors.decision && <p className="ws-field-error" role="alert">{errors.decision}</p>}

          <div className="ws-field">
            <label htmlFor={`${baseId}-clarification`}>
              Clinical clarification{form.decision === "Rejected" ? " (required)" : " (optional)"}
            </label>
            <textarea
              aria-invalid={Boolean(errors.clarification)}
              disabled={busy}
              id={`${baseId}-clarification`}
              maxLength={MAX_CLARIFICATION}
              onChange={(event) => setForm((current) => ({ ...current, clarification: event.target.value }))}
              rows={4}
              value={form.clarification}
            />
            {errors.clarification && <p className="ws-field-error" role="alert">{errors.clarification}</p>}
          </div>

          {isCorrection && form.decision === "Approved" && (
            <p className="ws-callout" role="note">
              {detail.can_apply_change
                ? "Approving applies this change to the patient's record: the recorded treatment is replaced with the proposed text, and the change is audited."
                : "Approving a correction applies it to the patient's record, which needs the record-update permission your account does not have."}
            </p>
          )}

          {error && <p className="ws-callout ws-callout-error" role="alert">{error}</p>}
          <div className="ws-form-actions">
            <button className="ws-btn ws-btn-primary" disabled={busy} type="submit">{busy ? "Saving…" : "Record decision"}</button>
          </div>
        </form>
      )}
    </div>
  );
}

function Detail({ approvalId, token, onDecided }) {
  const detail = useRemote(() => getApproval(token, approvalId), [token, approvalId]);
  if (detail.status === "loading" && !detail.data) return <LoadingMessage />;
  if (detail.status !== "ready") return <ErrorMessage message={detail.error} onRetry={detail.reload} />;
  return (
    <ReferralDetail
      detail={detail.data}
      key={`${approvalId}-${detail.data.status}`}
      onDecide={async (payload) => {
        const result = await decideApproval(token, approvalId, payload);
        onDecided(describeDecisionResult(result));
        detail.reload();
      }}
    />
  );
}

export default function PhysicianReferralsPage() {
  const { session } = useOutletContext();
  const token = session.access_token;
  const approvals = useRemote(() => listApprovals(token), [token]);
  const [selectedId, setSelectedId] = useState(null);
  const [notice, setNotice] = useState("");

  return (
    <>
      <PageHeader
        actions={<RefreshButton busy={approvals.status === "loading"} label="Refresh" onClick={approvals.reload} />}
        description="Clinical questions a Technician referred to you, and record corrections that need your authorization. Each can be decided once."
        eyebrow="CLINICAL CARE"
        icon="escalate"
        title="Referrals"
      />
      {notice && <p className="ws-callout ws-callout-success" role="status">{notice}</p>}
      <div className="ph-layout">
        <Panel eyebrow="ADDRESSED TO YOU" icon="pending" title="Requests" titleId="ph-approvals-title" tone={2}>
          {approvals.status === "loading" && <LoadingMessage />}
          {approvals.status === "unavailable" && <EmptyMessage>The Physician workspace is not switched on for this environment yet.</EmptyMessage>}
          {approvals.status === "error" && <ErrorMessage message={approvals.error} onRetry={approvals.reload} />}
          {approvals.status === "ready" && approvals.data.length === 0 && <EmptyMessage>Nothing is waiting for your decision.</EmptyMessage>}
          {approvals.status === "ready" && approvals.data.length > 0 && (
            <ul className="ph-list">
              {approvals.data.map((item) => (
                <li key={item.approval_id}>
                  <button
                    aria-pressed={item.approval_id === selectedId}
                    className={`ph-item${item.approval_id === selectedId ? " is-selected" : ""}`}
                    onClick={() => { setSelectedId(item.approval_id); setNotice(""); }}
                    type="button"
                  >
                    <span className="ph-item-top">
                      <strong>{item.title ?? APPROVAL_KIND_LABELS[item.kind]}</strong>
                      <Badge tone={statusTone(item.status)}>{item.status}</Badge>
                    </span>
                    <span className="ph-meta">
                      {APPROVAL_KIND_LABELS[item.kind]} · {item.patient_name ?? `Patient ${item.patient_id}`}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Panel>
        <Panel eyebrow="REVIEW" icon="records" title="Details" titleId="ph-approval-detail-title" tone={4}>
          {!selectedId && <EmptyMessage>Select a request to review it.</EmptyMessage>}
          {selectedId && (
            <Detail
              approvalId={selectedId}
              key={selectedId}
              onDecided={(message) => { setNotice(message); approvals.reload(); }}
              token={token}
            />
          )}
        </Panel>
      </div>
    </>
  );
}
