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
