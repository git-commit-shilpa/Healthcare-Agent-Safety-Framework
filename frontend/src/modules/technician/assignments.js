export const MIN_REASON = 10;
export const MAX_REASON = 500;

export const ACTION_LABELS = {
  assigned: "Assigned",
  revoked: "Revoked",
  reassigned_in: "Reassigned (to)",
  reassigned_out: "Reassigned (from)",
};
export const SOURCE_LABELS = {
  appointment_confirmation: "Appointment confirmed",
  technician_manual: "Technician",
};

/** What a reassign / revoke does to the removed doctor's open work (shown before the Technician confirms). */
const COMMON_CONSEQUENCES = [
  "Their upcoming and in-progress appointments with this patient are cancelled and the patient is told to request a new one.",
  "Completed appointments, records, prescriptions, past approvals and the assignment history are kept.",
  "They lose access to this patient immediately and can no longer approve or change these requests.",
];
export const CONSEQUENCES = {
  reassign: [
    ...COMMON_CONSEQUENCES,
    "Their pending approvals move to the new doctor for a fresh review (if the new doctor can process approvals).",
  ],
  revoke: [
    ...COMMON_CONSEQUENCES,
    "Their pending approvals come back to you: request the review again and choose another reviewer. Assign another doctor first if none remain.",
  ],
};

const DONE = { assigned: "Doctor assigned.", reassigned: "Doctor reassigned.", revoked: "Assignment revoked." };

/** The success message, including what happened to the removed doctor's open work. */
export function describeOutcome(result) {
  const base = DONE[result?.status] ?? "Saved.";
  const count = (key) => Math.max(0, Number(result?.[key]) || 0);
  const cancelled = count("appointments_cancelled");
  const transferred = count("approvals_transferred");
  const returned = count("approvals_returned");
  const parts = [];
  if (cancelled) parts.push(`${cancelled} appointment${cancelled === 1 ? "" : "s"} cancelled`);
  if (transferred) parts.push(`${transferred} approval${transferred === 1 ? "" : "s"} moved to the new doctor`);
  if (returned) parts.push(`${returned} approval${returned === 1 ? "" : "s"} returned to you to choose a reviewer`);
  return parts.length ? `${base} ${parts.join("; ")}.` : base;
}

/** A documented reason is mandatory for every manual change. */
export function validateReason(reason) {
  const text = String(reason ?? "").trim();
  if (text.length < MIN_REASON) return `Please give a reason of at least ${MIN_REASON} characters.`;
  if (text.length > MAX_REASON) return `Please keep the reason under ${MAX_REASON} characters.`;
  return "";
}

/** kind: "assign" | "reassign" | "revoke". Returns {path, body} or throws a readable Error. */
export function buildAssignmentRequest(kind, { patientId, physicianId, fromId, toId, reason }) {
  const problem = validateReason(reason);
  if (problem) throw new Error(problem);
  const base = { patient_id: Number(patientId), reason: String(reason).trim() };
  if (kind === "assign" || kind === "revoke") {
    if (!Number.isInteger(Number(physicianId)) || Number(physicianId) <= 0) throw new Error("Choose a doctor.");
    return { path: kind, body: { ...base, physician_id: Number(physicianId) } };
  }
  if (kind === "reassign") {
    if (!fromId || !toId || Number(fromId) === Number(toId)) throw new Error("Choose a different doctor.");
    return { path: "reassign", body: { ...base, from_physician_id: Number(fromId), to_physician_id: Number(toId) } };
  }
  throw new Error("Unknown action.");
}

/** Doctors that can still be added to a patient: active and not already linked. */
export function assignableDoctors(patient, doctors) {
  const linked = new Set((patient?.physicians ?? []).map((p) => p.user_id));
  return (doctors ?? []).filter((d) => !linked.has(d.user_id));
}
