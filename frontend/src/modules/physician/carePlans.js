/**
 * Pure logic for the Physician's Prescriptions & Follow-ups page. No React, no network.
 * The database enforces every rule again (assignment, permissions, append-only revisions, review before publish).
 */

export const TIME_PREFERENCES = ["Any", "Morning", "Afternoon", "Evening"];
export const ROUTES = ["Oral", "Topical", "Injection", "Inhaled", "Eye/ear drops", "Other"];
export const MAX_MEDICATIONS = 20;

export const STATUS_META = {
  Draft: { label: "Draft", tone: "pending", help: "Only you can see this. Review it, then publish it to the patient." },
  Reviewed: { label: "Reviewed", tone: "escalate", help: "Reviewed but not yet visible to the patient. Publish it when ready." },
  Published: { label: "Published", tone: "approved", help: "The patient can see this revision." },
};

export const emptyMedication = () => ({
  prescription_id: null, medication: "", strength: "", dosage: "", route: "", frequency: "", duration: "",
  instructions: "", discontinue: false, discontinue_reason: "", _locked: false,
});

export const EMPTY_CARE_PLAN_FORM = Object.freeze({
  appointment_id: "", plan_key: null, follow_up_date: "", follow_up_time_pref: "", follow_up_reason: "",
  recommended_tests: "", lifestyle_suggestions: "", precautions: "", patient_instructions: "", internal_note: "",
  medications: [],
});

/** Start a new revision from an existing one (medications are carried forward by id, never re-typed or deleted). */
export function formFromRevision(revision) {
  if (!revision) return { ...EMPTY_CARE_PLAN_FORM, medications: [] };
  return {
    appointment_id: revision.appointment_id ?? "",
    plan_key: revision.plan_key,
    follow_up_date: revision.follow_up_date ?? "",
    follow_up_time_pref: revision.follow_up_time_pref ?? "",
    follow_up_reason: revision.follow_up_reason ?? "",
    recommended_tests: revision.recommended_tests ?? "",
    lifestyle_suggestions: revision.lifestyle_suggestions ?? "",
    precautions: revision.precautions ?? "",
    patient_instructions: revision.patient_instructions ?? "",
    internal_note: revision.internal_note ?? "",
    medications: (revision.medications ?? []).map((m) => ({
      prescription_id: m.prescription_id, medication: m.medication, strength: m.strength ?? "", dosage: m.dosage,
      route: m.route ?? "", frequency: m.frequency, duration: m.duration ?? "", instructions: m.instructions ?? "",
      discontinue: false, discontinue_reason: "", _locked: m.status === "Discontinued",
    })),
  };
}

const text = (value) => String(value ?? "").trim();

export function validateCarePlan(form, today = new Date().toISOString().slice(0, 10)) {
  const errors = {};
  const meds = form.medications ?? [];
  if (meds.length > MAX_MEDICATIONS) errors.medications = `At most ${MAX_MEDICATIONS} medications per plan.`;
  const medErrors = meds.map((m) => {
    if (m._locked) return {};
    const e = {};
    if (text(m.medication).length < 2) e.medication = "Enter the medication name.";
    if (!text(m.dosage)) e.dosage = "Enter the dosage.";
    if (!text(m.frequency)) e.frequency = "Enter how often.";
    if (m.discontinue && text(m.discontinue_reason).length < 5) e.discontinue_reason = "Give a reason (at least 5 characters).";
    return e;
  });
  if (medErrors.some((e) => Object.keys(e).length > 0)) errors.medicationRows = medErrors;
  if (form.follow_up_date && form.follow_up_date < today) errors.follow_up_date = "The follow-up date cannot be in the past.";
  const hasContent =
    meds.length > 0 || form.follow_up_date || ["recommended_tests", "lifestyle_suggestions", "precautions", "patient_instructions"].some((k) => text(form[k]));
  if (!hasContent) errors.empty = "Add at least one medication, a follow-up or some advice.";
  return { errors, valid: Object.keys(errors).length === 0 };
}

/** The exact request body. No physician id, no status: the server decides both. */
export function buildCarePlanPayload(form) {
  const body = {};
  if (form.plan_key) body.plan_key = Number(form.plan_key);
  if (form.appointment_id) body.appointment_id = Number(form.appointment_id);
  for (const key of ["follow_up_date", "follow_up_time_pref", "follow_up_reason", "recommended_tests", "lifestyle_suggestions", "precautions", "patient_instructions", "internal_note"]) {
    if (text(form[key])) body[key] = text(form[key]);
  }
  body.medications = (form.medications ?? []).map((m) => {
    const item = { medication: text(m.medication), dosage: text(m.dosage), frequency: text(m.frequency) };
    if (m.prescription_id) item.prescription_id = Number(m.prescription_id);
    for (const key of ["strength", "route", "duration", "instructions"]) if (text(m[key])) item[key] = text(m[key]);
    if (m.discontinue && text(m.discontinue_reason)) item.discontinue_reason = text(m.discontinue_reason);
    return item;
  });
  return body;
}

/** Which step is next for a revision. Only the newest revision of a plan can move forward. */
export function nextStep(revision, isLatest) {
  if (!isLatest) return null;
  if (revision.status === "Draft") return { key: "review", label: "Mark as reviewed" };
  if (revision.status === "Reviewed") return { key: "publish", label: "Publish to patient" };
  return null;
}

/** Latest revision per plan, newest plan first (the list endpoint is already newest first). */
export function latestPerPlan(revisions = []) {
  const seen = new Set();
  return revisions.filter((r) => (seen.has(r.plan_key) ? false : (seen.add(r.plan_key), true)));
}

/** Consultations of this patient that the Physician may attach a plan to. */
export function consultationOptions(appointments = [], patientId) {
  return appointments.filter((a) => a.patient_id === Number(patientId)).map((a) => ({ id: a.appointment_id, label: `${a.local_label} (${a.status})` }));
}
