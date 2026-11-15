import { useRemote } from "../../shared/useRemote.js";
import { getEligibleReviewers } from "./technicianApi.js";
import { reviewerNeedsChoice } from "./technician.js";

/** Loads the eligible reviewers only while `active` (the Technician is actually referring or requesting authorization). */
export function useEligibleReviewers(token, taskId, active) {
  const remote = useRemote(() => (active ? getEligibleReviewers(token, taskId) : Promise.resolve(null)), [token, taskId, active]);
  return { info: active && remote.status === "ready" ? remote.data : null, status: remote.status, error: remote.error };
}

/**
 * One Physician: shown as information (the database selects automatically). Several: an explicit, required choice.
 * Never picks for the Technician.
 */
export default function ReviewerPicker({ id, remote, value, onChange, problem, disabled }) {
  if (remote.status === "error") return <p className="ws-callout ws-callout-error" role="alert">{remote.error}</p>;
  const info = remote.info;
  if (!info) return <p className="ws-form-note">Checking which Physicians can review this request…</p>;
  const reviewers = info.reviewers ?? [];
  if (reviewers.length === 0) return <p className="ws-callout ws-callout-warning" role="alert">{problem}</p>;
  if (!reviewerNeedsChoice(info)) {
    return <p className="ws-form-note">This will be sent to {reviewers[0].name ?? `Physician ${reviewers[0].user_id}`}.</p>;
  }
  return (
    <div className="ws-field">
      <label htmlFor={id}>Physician to review this request</label>
      <select disabled={disabled} id={id} onChange={(e) => onChange(e.target.value)} value={value}>
        <option value="">Choose a Physician…</option>
        {reviewers.map((r) => <option key={r.user_id} value={r.user_id}>{r.name ?? `Physician ${r.user_id}`}</option>)}
      </select>
      {problem && <p className="ws-field-error" role="alert">{problem}</p>}
    </div>
  );
}
