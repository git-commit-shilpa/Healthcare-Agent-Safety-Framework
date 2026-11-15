import { useRef, useState } from "react";

import { describeError } from "../../shared/taskApi.js";
import { recordNoShow } from "./technicianApi.js";

const MIN_REASON = 10;
const MAX_REASON = 500;

/**
 * Records that the patient did not attend. This is NOT a completed consultation: it is only offered once the appointment has
 * ended without a Physician sign-off, needs a written reason (internal; never shown to the patient) and leaves the patient's
 * assignments unchanged. The database enforces every one of those rules again.
 */
export default function NoShowForm({ taskId, token, onDone }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [touched, setTouched] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const inFlight = useRef(false);
  const trimmed = reason.trim();
  const problem = trimmed.length < MIN_REASON ? `Please explain what happened (at least ${MIN_REASON} characters).` : "";

  async function submit(event) {
    event.preventDefault();
    setTouched(true);
    if (inFlight.current || problem) return;
    inFlight.current = true;
    setBusy(true);
    setError("");
    try {
      await recordNoShow(token, taskId, trimmed);
      await onDone();
    } catch (failure) {
      setError(describeError(failure));
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }

  if (!open) {
    return (
      <div className="ws-form-actions">
        <button className="ws-btn ws-btn-secondary" onClick={() => setOpen(true)} type="button">Record no-show</button>
      </div>
    );
  }
  return (
    <form className="ws-form" noValidate onSubmit={submit}>
      <h3 className="ws-section-title">Record a no-show</h3>
      <p className="ws-form-note">
        Use this only if the patient did not attend. It does not complete the consultation and does not change the patient&apos;s care team.
      </p>
      <div className="ws-field">
        <label htmlFor={`noshow-${taskId}`}>Reason (internal)</label>
        <textarea disabled={busy} id={`noshow-${taskId}`} maxLength={MAX_REASON} onChange={(e) => setReason(e.target.value)} rows={3} value={reason} />
        {touched && problem && <p className="ws-field-error" role="alert">{problem}</p>}
      </div>
      {error && <p className="ws-callout ws-callout-error" role="alert">{error}</p>}
      <div className="ws-form-actions">
        <button className="ws-btn ws-btn-primary" disabled={busy} type="submit">{busy ? "Saving…" : "Confirm no-show"}</button>
        <button className="ws-btn ws-btn-secondary" disabled={busy} onClick={() => setOpen(false)} type="button">Cancel</button>
      </div>
    </form>
  );
}
