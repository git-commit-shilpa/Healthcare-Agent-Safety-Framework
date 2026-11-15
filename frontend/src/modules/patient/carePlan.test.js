import assert from "node:assert/strict";
import test from "node:test";

import { activeMedications, discontinuedMedications, followUpPrefill, hasFollowUp } from "./carePlan.js";

const NOW = new Date(2026, 5, 1); // 1 June 2026

test("Schedule Follow-up pre-fills the doctor, a bookable date and the reason, and nothing else", () => {
  const prefill = followUpPrefill({ physician_id: 4, follow_up_date: "2026-06-20", follow_up_reason: "Review progress", follow_up_time_pref: "Morning" }, NOW);
  assert.deepEqual(prefill, { physicianId: 4, date: "2026-06-20", reason: "Follow-up: Review progress. Preferred time: morning" });
  assert.deepEqual(Object.keys(prefill).sort(), ["date", "physicianId", "reason"]); // no slot, no status: it never books
});

test("a past or too-distant recommended date is left for the patient to choose", () => {
  assert.equal(followUpPrefill({ physician_id: 4, follow_up_date: "2026-05-01" }, NOW).date, "");
  assert.equal(followUpPrefill({ physician_id: 4, follow_up_date: "2027-01-01" }, NOW).date, "");
  assert.equal(followUpPrefill({ physician_id: 4 }, NOW).reason, "Follow-up visit recommended by my doctor");
  assert.equal(followUpPrefill(null, NOW), null);
});

test("the reason stays within the appointment limit", () => {
  assert.ok(followUpPrefill({ physician_id: 4, follow_up_reason: "x".repeat(600) }, NOW).reason.length <= 500);
});

test("follow-up and medication helpers", () => {
  assert.equal(hasFollowUp({ follow_up_date: "2026-06-20" }), true);
  assert.equal(hasFollowUp({}), false);
  const plan = { medications: [{ medication: "A", status: "Active" }, { medication: "B", status: "Discontinued" }] };
  assert.deepEqual(activeMedications(plan).map((m) => m.medication), ["A"]);
  assert.deepEqual(discontinuedMedications(plan).map((m) => m.medication), ["B"]);
});
