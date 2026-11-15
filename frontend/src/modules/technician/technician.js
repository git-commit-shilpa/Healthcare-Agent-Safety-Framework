/**
 * Pure Technician-portal logic. No React, no network, so it is unit-testable.
 * The backend is the authority on every rule below; these only shape the UI and
 * keep the Technician from sending requests that cannot succeed.
 */

export const MAX_INTERNAL_NOTE = 2000;
export const MAX_PATIENT_MESSAGE = 500;

export const CATEGORY_LABELS = {
  appointment_scheduling: "Appointment scheduling",
  test_result_upload: "Test result upload",
  sample_collection: "Sample collection",
  supplies_equipment: "Supplies or equipment",
  documentation_request: "Documentation request",
  general_inquiry: "General question",
  medication_request: "Medication request",
  treatment_change_request: "Treatment change request",
  diagnosis_inquiry: "Diagnosis question",
  record_correction: "Record correction",
};

export const STATUS_META = {
  Submitted: { label: "New", tone: "pending" },
  "In Review": { label: "In review", tone: "pending" },
  "On Hold": { label: "On hold", tone: "neutral" },
  "Awaiting Physician": { label: "Awaiting physician", tone: "escalate" },
  "Physician Approved": { label: "Physician approved", tone: "approved" },
  "Physician Rejected": { label: "Physician rejected", tone: "rejected" },
  "In Progress": { label: "In progress", tone: "allow" },
  Completed: { label: "Completed", tone: "approved" },
  Declined: { label: "Declined", tone: "block" },
  Cancelled: { label: "Cancelled", tone: "inactive" },
};

export const APPROVAL_META = {
  none: { label: "No approval needed", tone: "neutral" },
  not_requested: { label: "Not sent to the Physician yet", tone: "neutral" },
  pending: { label: "Physician approval pending", tone: "pending" },
  approved: { label: "Approved by physician", tone: "approved" },
  rejected: { label: "Rejected by physician", tone: "rejected" },
  invalid: { label: "Approval not valid", tone: "block" },
};

export const TASK_GROUPS = [
  // A decided Physician referral is back with the Technician to finish.
  { id: "needs_review", label: "Needs review", statuses: ["Submitted", "In Review", "Physician Approved", "Physician Rejected"] },
  { id: "in_progress", label: "In progress", statuses: ["In Progress"] },
  { id: "waiting", label: "On hold / awaiting", statuses: ["On Hold", "Awaiting Physician"] },
  { id: "closed", label: "Closed", statuses: ["Completed", "Declined", "Cancelled"] },
  { id: "all", label: "All", statuses: null },
];

export function statusMeta(status) {
  return STATUS_META[status] ?? { label: String(status ?? "Unknown"), tone: "neutral" };
}

export function categoryLabel(category) {
  return CATEGORY_LABELS[category] ?? String(category ?? "Request");
}

export function filterTasks(items, groupId) {
  const group = TASK_GROUPS.find((g) => g.id === groupId) ?? TASK_GROUPS[0];
  return group.statuses === null ? items : items.filter((t) => group.statuses.includes(effectiveStatus(t)));
}

export function groupCounts(items) {
  return Object.fromEntries(TASK_GROUPS.map((g) => [g.id, filterTasks(items, g.id).length]));
}

/**
 * The workflow status shown to the Technician. The database keeps "Awaiting Physician" until the Technician
 * finishes the request; the Physician's decision lives on the approval, so it is derived from it and can never
 * be stale. (The backend sends the same value as `workflow_status`.)
 */
export function effectiveStatus(task) {
  if (task?.workflow_status) return task.workflow_status;
  if (task?.status === "Awaiting Physician") {
    if (task.approval_status === "approved") return "Physician Approved";
    if (task.approval_status === "rejected") return "Physician Rejected";
  }
  return task?.status;
}

/** What the Technician may do next while a Physician referral is open (the database enforces the same rules). */
export function referralNotice(task) {
  if (task?.status !== "Awaiting Physician") return null;
  if (task.approval_status === "approved") return "The Physician approved this request. You can now confirm it, subject to the doctor's availability.";
  if (task.approval_status === "rejected") return "The Physician rejected this request. You can only reject it: explain the reason to the patient.";
  return "Waiting for the Physician's response. You cannot confirm or reject this request until they answer.";
}

/** A task that must not proceed without a granted physician approval. */
export function needsPhysician(task) {
  return Boolean(task.requires_physician_approval) || task.status === "Awaiting Physician";
}

export function canStartReview(task) {
  return task.status === "Submitted" || task.status === "On Hold";
}

/**
 * An appointment can only be completed after the Physician has signed off the consultation (the database enforces it too);
 * other requests complete as before.
 */
export function canComplete(task) {
  if (task.status !== "In Progress") return false;
  return task.appointment ? Boolean(task.appointment.consultation_signed_off_at) : true;
}

/** No-show: only for an appointment that has ended without a sign-off (separate from completing it). */
export function canRecordNoShow(task, now = new Date()) {
  if (task.status !== "In Progress" || !task.appointment || task.appointment.consultation_signed_off_at) return false;
  const ends = new Date(task.appointment.ends_at);
  return !Number.isNaN(ends.getTime()) && ends <= now;
}

export function completionHint(task, now = new Date()) {
  if (task.status !== "In Progress" || !task.appointment || canComplete(task)) return null;
  return canRecordNoShow(task, now)
    ? "Waiting for the Physician to sign off the consultation. If the patient did not attend, record a no-show instead."
    : "Waiting for the Physician to sign off the consultation. This can only be completed after the sign-off.";
}

/** Decisions the backend would accept from the task's current status. */
export function availableDecisions(task) {
  const decisions = [];
  const awaiting = task.status === "Awaiting Physician";
  // Confirming needs the Physician's approval; while the Physician has not answered, or has rejected, it is not offered.
  if (task.status === "In Review" || (awaiting && task.approval_status === "approved")) decisions.push("ALLOW");
  if (["In Review", "On Hold", "Awaiting Physician"].includes(task.status)) {
    // Neither confirm nor reject while the Physician's answer is pending. After a rejection only reject remains.
    const blocked = awaiting && task.approval_status !== "approved" && task.approval_status !== "rejected";
    if (!blocked) decisions.push("BLOCK");
  }
  if (task.status === "In Review") decisions.push("HOLD");
  return decisions;
}

/** Why ALLOW would not take effect right now (the backend decides; this only warns). */
export function allowWarning(task) {
  if (!needsPhysician(task) || task.approval_status === "approved") return null;
  if (task.approval_status === "rejected") {
    return "The physician rejected this request. It can only be declined.";
  }
  if (task.approval_status === "invalid") {
    return "The linked approval is not valid, so this request cannot proceed.";
  }
  return "This request needs a physician approval before it can proceed. Choose HOLD and request physician approval.";
}

export const EMPTY_DECISION_FORM = Object.freeze({
  decision: "",
  holdReason: "",
  internalNote: "",
  patientMessage: "",
});

export function validateDecisionForm(form) {
  const errors = {};
  const note = form.internalNote.trim();
  const message = form.patientMessage.trim();
  if (!["ALLOW", "BLOCK", "HOLD"].includes(form.decision)) errors.decision = "Choose ALLOW, BLOCK or HOLD.";
  if (form.decision === "HOLD" && !["needs_information", "physician_approval"].includes(form.holdReason)) {
    errors.holdReason = "Choose why the request is on hold.";
  }
  if (form.decision === "BLOCK" || form.decision === "HOLD") {
    if (!note) errors.internalNote = "An internal reason is required.";
    if (!message) errors.patientMessage = "A message for the patient is required.";
  }
  if (note.length > MAX_INTERNAL_NOTE) errors.internalNote = `Keep this under ${MAX_INTERNAL_NOTE} characters.`;
  if (message.length > MAX_PATIENT_MESSAGE) errors.patientMessage = `Keep this under ${MAX_PATIENT_MESSAGE} characters.`;
  return { errors, valid: Object.keys(errors).length === 0 };
}

/** The exact request body: only the fields the backend accepts, trimmed, no extras. */
export function buildDecisionPayload(form, reviewerId = null) {
  const payload = { decision: form.decision };
  if (form.decision === "HOLD") payload.hold_reason = form.holdReason;
  if (form.decision === "HOLD" && form.holdReason === "physician_approval" && reviewerId) payload.reviewer_id = Number(reviewerId);
  const note = form.internalNote.trim();
  const message = form.patientMessage.trim();
  if (note) payload.internal_note = note;
  if (message) payload.patient_message = message;
  return payload;
}

/**
 * Reviewer selection for a referral or correction authorization. Automatic only when exactly one Physician is eligible;
 * with several the Technician must choose (the database requires it and validates the choice again).
 * `info` is the eligible-reviewers answer, or null while it loads.
 */
export function reviewerNeedsChoice(info) {
  return Boolean(info) && !info.appointment_fixed && (info.reviewers ?? []).length > 1;
}

export function reviewerProblem(info, chosen) {
  if (!info) return "Checking which Physicians can review this request…";
  const reviewers = info.reviewers ?? [];
  if (reviewers.length === 0) return "No eligible Physician is available for this patient. Ask an administrator to assign one.";
  if (!reviewerNeedsChoice(info)) return "";
  if (!chosen) return "Choose which Physician should review this request.";
  return reviewers.some((r) => String(r.user_id) === String(chosen)) ? "" : "Choose a Physician from the list.";
}

/** Turns the backend decision response into something the Technician can read. */
export function describeDecisionResult(result) {
  switch (result?.outcome) {
    case "executed":
    case "recorded":
      return { tone: "success", title: "Decision recorded", message: result.explanation };
    case "approval_requested":
      return {
        tone: "info",
        title: "Physician approval requested",
        message: "The request is waiting for the assigned physician. You will see the result here.",
      };
    case "approval_reused":
      return {
        tone: "info",
        title: "Approval already requested",
        message: "A physician approval is already pending for this request.",
      };
    case "escalated":
      return {
        tone: "warning",
        title: "Not applied: physician approval needed",
        message: result.explanation,
      };
    case "rejected":
      return { tone: "error", title: "Not applied", message: result.explanation };
    default:
      return { tone: "error", title: "Unexpected response", message: "Please refresh and check the request." };
  }
}

export function formatDateTime(value) {
  if (!value) return null;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return null;
  return date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

const EVENT_LABELS = {
  created: "Request submitted",
  review_started: "Review started",
  review_resumed: "Review resumed",
  decision: "Decision",
  decision_rejected: "Decision not applied",
  approval_requested: "Physician approval requested",
  completed: "Completed",
  cancelled: "Cancelled by patient",
  info_provided: "Patient added information",
  coordination_ready: "Marked ready for Physician review",
  coordination_info_requested: "More information requested from the patient",
  coordination_closed: "Coordination task closed",
  physician_approved: "Physician approved",
  physician_rejected: "Physician rejected",
  no_show: "No-show recorded",
};

export function eventLabel(event) {
  if (event.event_type === "decision" || event.event_type === "decision_rejected") {
    const base = EVENT_LABELS[event.event_type];
    const reason = event.hold_reason ? ` (${event.hold_reason.replace("_", " ")})` : "";
    return `${base}: ${event.decision}${reason}`;
  }
  return EVENT_LABELS[event.event_type] ?? "Update";
}

export function actorLabel(event) {
  if (event.by_me) return "You";
  return event.actor_role ?? "System";
}

export const APPOINTMENT_CATEGORY = "appointment_scheduling";

/**
 * Splits the queue so appointment requests live only under "Scheduling Requests". With the
 * appointments feature off there is no Scheduling page, so Tasks keeps showing everything.
 * This only organizes the view; the backend still decides who may read or act on each task.
 */
export function scopeTasks(items, scope) {
  return items.filter((t) => (t.category === APPOINTMENT_CATEGORY) === (scope === "scheduling"));
}
