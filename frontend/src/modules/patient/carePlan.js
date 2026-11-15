/** Pure logic for the Patient's read-only Prescriptions & Follow-ups page. */

import { BOOKING_HORIZON_DAYS, earliestBookableDate, latestBookableDate } from "./appointments.js";

/**
 * What "Schedule Follow-up" hands to the existing appointment request flow. It only PRE-FILLS the form: the patient still
 * picks a time and sends the request, and a Technician still confirms it. Nothing here books anything.
 */
export function followUpPrefill(plan, now = new Date()) {
  if (!plan) return null;
  const date = plan.follow_up_date && plan.follow_up_date >= earliestBookableDate(now) && plan.follow_up_date <= latestBookableDate(now)
    ? plan.follow_up_date
    : "";
  const parts = [];
  if (plan.follow_up_reason) parts.push(`Follow-up: ${plan.follow_up_reason}`);
  else parts.push("Follow-up visit recommended by my doctor");
  if (plan.follow_up_time_pref && plan.follow_up_time_pref !== "Any") parts.push(`Preferred time: ${plan.follow_up_time_pref.toLowerCase()}`);
  return { physicianId: plan.physician_id, date, reason: parts.join(". ").slice(0, 500) };
}

export function hasFollowUp(plan) {
  return Boolean(plan && (plan.follow_up_date || plan.follow_up_reason || plan.follow_up_time_pref));
}

export { BOOKING_HORIZON_DAYS };

export function activeMedications(plan) {
  return (plan?.medications ?? []).filter((m) => m.status === "Active");
}

export function discontinuedMedications(plan) {
  return (plan?.medications ?? []).filter((m) => m.status === "Discontinued");
}
