import assert from "node:assert/strict";
import test from "node:test";

import {
  buildCarePlanPayload, consultationOptions, emptyMedication, formFromRevision, latestPerPlan, nextStep, validateCarePlan,
} from "./carePlans.js";

const med = (over = {}) => ({ ...emptyMedication(), medication: "Fictional-Med", dosage: "1 tablet", frequency: "daily", ...over });
const TODAY = "2026-06-01";

test("a plan needs content, and each new medication needs a name, dosage and frequency", () => {
  assert.ok(validateCarePlan({ medications: [] }, TODAY).errors.empty);
  const bad = validateCarePlan({ medications: [emptyMedication()] }, TODAY);
  assert.equal(bad.valid, false);
  assert.ok(bad.errors.medicationRows[0].medication && bad.errors.medicationRows[0].dosage && bad.errors.medicationRows[0].frequency);
  assert.equal(validateCarePlan({ medications: [med()] }, TODAY).valid, true);
  assert.equal(validateCarePlan({ medications: [], recommended_tests: "Blood test" }, TODAY).valid, true);
});

test("the follow-up date cannot be in the past and discontinuing needs a reason", () => {
  assert.ok(validateCarePlan({ medications: [med()], follow_up_date: "2026-05-31" }, TODAY).errors.follow_up_date);
  assert.equal(validateCarePlan({ medications: [med()], follow_up_date: TODAY }, TODAY).valid, true);
  const stop = validateCarePlan({ medications: [med({ prescription_id: 3, discontinue: true, discontinue_reason: "no" })] }, TODAY);
  assert.ok(stop.errors.medicationRows[0].discontinue_reason);
});

test("the payload has only clinical fields: no physician id, status or patient id", () => {
  const body = buildCarePlanPayload({
    plan_key: 4, appointment_id: "9", follow_up_date: "2026-07-01", follow_up_time_pref: "Morning", follow_up_reason: " review ",
    recommended_tests: "", lifestyle_suggestions: "walk", precautions: "", patient_instructions: "x", internal_note: "private",
    medications: [med({ prescription_id: 3, strength: "10 mg", discontinue: true, discontinue_reason: "side effect" }), med()],
  });
  assert.deepEqual(Object.keys(body).sort(), ["appointment_id", "follow_up_date", "follow_up_reason", "follow_up_time_pref",
    "internal_note", "lifestyle_suggestions", "medications", "patient_instructions", "plan_key"]);
  assert.equal(body.appointment_id, 9);
  assert.equal(body.medications[0].prescription_id, 3);
  assert.equal(body.medications[0].discontinue_reason, "side effect");
  assert.equal("prescription_id" in body.medications[1], false);
  for (const forbidden of ["physician_id", "physician_user_id", "status", "patient_id"]) assert.equal(forbidden in body, false);
});

test("editing carries medications forward by id and locks discontinued ones; nothing is deleted", () => {
  const form = formFromRevision({
    plan_key: 2, revision: 3, appointment_id: null, internal_note: "n",
    medications: [{ prescription_id: 5, medication: "Med A", dosage: "1", frequency: "d", status: "Active" },
                  { prescription_id: 6, medication: "Med B", dosage: "1", frequency: "d", status: "Discontinued" }],
  });
  assert.equal(form.plan_key, 2);
  assert.deepEqual(form.medications.map((m) => [m.prescription_id, m._locked]), [[5, false], [6, true]]);
  assert.equal(validateCarePlan(form, TODAY).valid, true);
});

test("review comes before publish, only on the newest revision, and a published one has no next step", () => {
  assert.equal(nextStep({ status: "Draft" }, true).key, "review");
  assert.equal(nextStep({ status: "Reviewed" }, true).key, "publish");
  assert.equal(nextStep({ status: "Published" }, true), null);
  assert.equal(nextStep({ status: "Draft" }, false), null);
});

test("latest revision per plan and consultation options for the chosen patient only", () => {
  const revs = [{ plan_key: 2, revision: 2, care_plan_id: 3 }, { plan_key: 2, revision: 1, care_plan_id: 2 }, { plan_key: 1, revision: 1, care_plan_id: 1 }];
  assert.deepEqual(latestPerPlan(revs).map((r) => r.care_plan_id), [3, 1]);
  const appts = [{ appointment_id: 1, patient_id: 7, local_label: "Mon", status: "Confirmed" }, { appointment_id: 2, patient_id: 8, local_label: "Tue", status: "Completed" }];
  assert.deepEqual(consultationOptions(appts, "7").map((o) => o.id), [1]);
});
