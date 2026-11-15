/**
 * Pure Physician-portal logic. No React, no network, so it is unit-testable.
 * The backend is the authority on every rule below; these only shape the UI and keep the
 * Physician from sending requests that cannot succeed.
 */

export const KIND_LABELS = {
  diagnosis: "Diagnosis",
  prescription: "Prescription",
  treatment_plan: "Treatment plan",
  clinical_note: "Clinical note",
};

const text = (name, label, { required = false, min = 0, max, area = false, wide = area } = {}) => ({
  name, label, type: area ? "textarea" : "text", required, min, max, wide,
});
const select = (name, label, options) => ({ name, label, type: "select", options, required: true });
const date = (name, label) => ({ name, label, type: "date" });

/** Field definitions per record kind and mode. Limits mirror the backend schemas. */
export const RECORD_FIELDS = {
  diagnosis: {
    create: [
      text("condition_text", "Condition", { required: true, min: 2, max: 500, wide: true }),
      text("icd_code", "ICD code", { max: 20 }),
      select("status", "Status", ["Active", "Resolved"]),
      text("note", "Clinical note", { max: 2000, area: true }),
    ],
    update: [
      text("condition_text", "Condition", { required: true, min: 2, max: 500, wide: true }),
      text("icd_code", "ICD code", { max: 20 }),
      select("status", "Status", ["Active", "Resolved", "Revoked"]),
      text("note", "Clinical note", { max: 2000, area: true }),
    ],
  },
  prescription: {
    create: [
      text("medication", "Medication", { required: true, min: 2, max: 200 }),
      text("dosage", "Dosage", { required: true, min: 1, max: 200 }),
      text("frequency", "Frequency", { required: true, min: 1, max: 200 }),
      date("start_date", "Start date"),
      date("end_date", "End date"),
      text("instructions", "Instructions", { max: 1000, area: true }),
    ],
    update: [
      text("medication", "Medication", { required: true, min: 2, max: 200 }),
      text("dosage", "Dosage", { required: true, min: 1, max: 200 }),
      text("frequency", "Frequency", { required: true, min: 1, max: 200 }),
      date("end_date", "End date"),
      text("instructions", "Instructions", { max: 1000, area: true }),
    ],
  },
  treatment_plan: {
    create: [
      text("title", "Title", { required: true, min: 2, max: 200, wide: true }),
      text("goals", "Goals", { max: 2000, area: true }),
      text("plan_text", "Plan", { required: true, min: 2, max: 4000, area: true }),
      date("review_date", "Review date"),
    ],
    update: [
      text("title", "Title", { required: true, min: 2, max: 200, wide: true }),
      text("goals", "Goals", { max: 2000, area: true }),
      text("plan_text", "Plan", { required: true, min: 2, max: 4000, area: true }),
      date("review_date", "Review date"),
      select("status", "Status", ["Active", "Completed", "Cancelled"]),
    ],
  },
  clinical_note: {
    create: [
      select("note_type", "Type", ["note", "consultation_observation"]),
      text("body", "Note", { required: true, min: 2, max: 4000, area: true }),
    ],
  },
};

export const OPTION_LABELS = { note: "Clinical note", consultation_observation: "Consultation observation" };
export const optionLabel = (value) => OPTION_LABELS[value] ?? value;

const DEFAULTS = { status: "Active", note_type: "note" };

export function recordFields(kind, mode = "create") {
  return RECORD_FIELDS[kind]?.[mode] ?? [];
}

/** A form for `kind`, optionally pre-filled from a saved record or an AI draft. Unknown keys are ignored. */
export function recordForm(kind, mode = "create", source = {}) {
  const form = {};
  for (const field of recordFields(kind, mode)) {
    const value = source?.[field.name];
    form[field.name] = value === null || value === undefined ? (DEFAULTS[field.name] ?? "") : String(value);
    if (field.type === "select" && !field.options.includes(form[field.name])) {
      form[field.name] = DEFAULTS[field.name] ?? field.options[0];
    }
  }
  return form;
}

export function validateRecord(kind, mode, form) {
  const errors = {};
  for (const field of recordFields(kind, mode)) {
    const value = String(form[field.name] ?? "").trim();
    if (field.required && !value) errors[field.name] = `${field.label} is required.`;
    else if (value && field.min && value.length < field.min) errors[field.name] = `${field.label} needs at least ${field.min} characters.`;
    else if (field.max && value.length > field.max) errors[field.name] = `${field.label} can be at most ${field.max} characters.`;
  }
  if (form.start_date && form.end_date && form.end_date < form.start_date) {
    errors.end_date = "The end date cannot be before the start date.";
  }
  return errors;
}

/**
 * The request body. Empty optional fields are left out. `proposalId` is how the Physician
 * authorizes an AI draft: it is only ever sent with the Physician's own save.
 */
export function buildRecordPayload(kind, mode, form, { proposalId = null, appointmentId = null } = {}) {
  const payload = {};
  for (const field of recordFields(kind, mode)) {
    const value = String(form[field.name] ?? "").trim();
    if (value) payload[field.name] = value;
  }
  if (mode === "create" && proposalId) payload.proposal_id = Number(proposalId);
  if (kind === "clinical_note" && appointmentId) payload.appointment_id = Number(appointmentId);
  return payload;
}

/** Which changes a saved record still allows. The backend enforces the same rules. */
export function recordActions(kind, record) {
  if (kind === "diagnosis") return { edit: record.status !== "Revoked" };
  if (kind === "prescription") return { edit: record.status === "Active", discontinue: record.status === "Active" };
  if (kind === "treatment_plan") return { edit: record.status === "Active" };
  return {};
}

export const STATUS_TONES = {
  Active: "active", Resolved: "approved", Revoked: "inactive", Discontinued: "inactive",
  Completed: "approved", Cancelled: "inactive", Confirmed: "allow",
  Pending: "pending", Approved: "approved", Rejected: "rejected",
};
export const statusTone = (status) => STATUS_TONES[status] ?? "neutral";

export const MIN_DISCONTINUE_REASON = 5;
export function validateDiscontinue(reason) {
  return String(reason ?? "").trim().length >= MIN_DISCONTINUE_REASON
    ? ""
    : `Give a reason of at least ${MIN_DISCONTINUE_REASON} characters.`;
}

// ---- Referrals and corrections ----------------------------------------------------------

export const APPROVAL_KIND_LABELS = { referral: "Technician referral", correction: "Record correction" };
export const MIN_CLARIFICATION = 10;
export const MAX_CLARIFICATION = 2000;
export const EMPTY_DECISION = { decision: "", clarification: "" };

export function validateDecision(form) {
  const errors = {};
  const clarification = String(form.clarification ?? "").trim();
  if (!["Approved", "Rejected"].includes(form.decision)) errors.decision = "Choose approve or reject.";
  if (form.decision === "Rejected" && !clarification) errors.clarification = "A reason is required to reject.";
  else if (clarification && clarification.length < MIN_CLARIFICATION) {
    errors.clarification = `Write at least ${MIN_CLARIFICATION} characters.`;
  }
  return errors;
}

/** Approving a correction always applies it (server-side), so no apply flag is ever sent. */
export function buildDecisionPayload(form) {
  const clarification = String(form.clarification ?? "").trim();
  const payload = { decision: form.decision };
  if (clarification) payload.clarification = clarification;
  return payload;
}

export function describeDecisionResult(result) {
  if (result.status === "Rejected") return "Rejected. Your reason was recorded.";
  return result.applied
    ? "Approved, and the change was applied to the patient's record."
    : "Approved.";
}

// ---- Availability --------------------------------------------------------------------------

export const WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
export const EMPTY_RULE = { weekday: "1", start_time: "09:00", end_time: "12:00", slot_minutes: "30", timezone: "" };
export const EMPTY_EXCEPTION = { kind: "unavailable", starts_at: "", ends_at: "", slot_minutes: "30", reason: "" };

const minutes = (hhmm) => {
  const match = /^([01]\d|2[0-3]):([0-5]\d)$/.exec(String(hhmm ?? ""));
  return match ? Number(match[1]) * 60 + Number(match[2]) : null;
};

export function validateRule(form) {
  const errors = {};
  const start = minutes(form.start_time);
  const end = minutes(form.end_time);
  const slot = Number(form.slot_minutes);
  if (start === null) errors.start_time = "Use a 24-hour time such as 09:00.";
  if (end === null) errors.end_time = "Use a 24-hour time such as 17:00.";
  if (!Number.isInteger(slot) || slot < 10 || slot > 120) errors.slot_minutes = "Appointments must be 10 to 120 minutes.";
  if (start !== null && end !== null && end <= start) errors.end_time = "The end time must be after the start time.";
  else if (start !== null && end !== null && !errors.slot_minutes && (end - start) % slot !== 0) {
    errors.slot_minutes = "The window must divide evenly into appointments.";
  }
  if (!String(form.timezone ?? "").trim()) errors.timezone = "A time zone is required.";
  return errors;
}

export function buildRulePayload(form) {
  return {
    weekday: Number(form.weekday),
    start_time: form.start_time,
    end_time: form.end_time,
    slot_minutes: Number(form.slot_minutes),
    timezone: String(form.timezone).trim(),
  };
}

export function validateException(form) {
  const errors = {};
  const start = new Date(form.starts_at);
  const end = new Date(form.ends_at);
  if (!form.starts_at || Number.isNaN(start.getTime())) errors.starts_at = "Choose when it starts.";
  if (!form.ends_at || Number.isNaN(end.getTime())) errors.ends_at = "Choose when it ends.";
  if (!errors.starts_at && !errors.ends_at && end <= start) errors.ends_at = "The end must be after the start.";
  if (form.kind === "extra_availability") {
    const slot = Number(form.slot_minutes);
    if (!Number.isInteger(slot) || slot < 10 || slot > 120) errors.slot_minutes = "Appointments must be 10 to 120 minutes.";
  }
  return errors;
}

/** datetime-local values are in the browser's time zone; the API needs an instant with an offset. */
export function buildExceptionPayload(form) {
  const payload = {
    kind: form.kind,
    starts_at: new Date(form.starts_at).toISOString(),
    ends_at: new Date(form.ends_at).toISOString(),
  };
  if (form.kind === "extra_availability") payload.slot_minutes = Number(form.slot_minutes);
  const reason = String(form.reason ?? "").trim();
  if (reason) payload.reason = reason;
  return payload;
}

// ---- AI assistant ----------------------------------------------------------------------------

export const MAX_ASSISTANT_MESSAGE = 1000;
export const DECISION_META = {
  Allow: { label: "ALLOW", tone: "allow" },
  Block: { label: "BLOCK", tone: "block" },
  Escalate: { label: "HOLD · needs your authorization", tone: "escalate" },
};
export const decisionMeta = (decision) => DECISION_META[decision] ?? { label: String(decision ?? "Unknown"), tone: "neutral" };

export function buildAssistantPayload(message, patientId) {
  const payload = { message: String(message ?? "").trim() };
  if (patientId) payload.patient_id = Number(patientId);
  return payload;
}

/** Label/value rows for showing an AI draft read-only, in the same order as the form. */
export function draftRows(kind, draft) {
  return recordFields(kind, "create")
    .filter((field) => draft?.[field.name] !== null && draft?.[field.name] !== undefined && draft[field.name] !== "")
    .map((field) => ({ label: field.label, value: optionLabel(String(draft[field.name])) }));
}

export function formatDateTime(value) {
  if (!value) return null;
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return null;
  return parsed.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}
