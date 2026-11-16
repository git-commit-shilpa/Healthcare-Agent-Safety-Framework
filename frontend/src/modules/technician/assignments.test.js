import assert from "node:assert/strict";
import test from "node:test";

import { CONSEQUENCES, assignableDoctors, buildAssignmentRequest, describeOutcome, validateReason } from "./assignments.js";

test("the success message reports what happened to the removed doctor's open work", () => {
  assert.equal(describeOutcome({ status: "reassigned" }), "Doctor reassigned.");
  assert.equal(
    describeOutcome({ status: "revoked", appointments_cancelled: 2, approvals_transferred: 0, approvals_returned: 1 }),
    "Assignment revoked. 2 appointments cancelled; 1 approval returned to you to choose a reviewer.",
  );
  assert.equal(
    describeOutcome({ status: "reassigned", appointments_cancelled: 1, approvals_transferred: 3 }),
    "Doctor reassigned. 1 appointment cancelled; 3 approvals moved to the new doctor.",
  );
  assert.equal(describeOutcome({ status: "revoked", appointments_cancelled: -4, approvals_returned: "x" }), "Assignment revoked.");
});

test("the confirmation explains cancellation, approvals, preserved records and access removal", () => {
  for (const kind of ["reassign", "revoke"]) {
    const text = CONSEQUENCES[kind].join(" ");
    assert.match(text, /cancelled/);
    assert.match(text, /approvals/);
    assert.match(text, /kept/);
    assert.match(text, /immediately/);
  }
  assert.match(CONSEQUENCES.reassign.join(" "), /new doctor/);
  assert.match(CONSEQUENCES.revoke.join(" "), /choose another reviewer/);
});

test("a documented reason of at least 10 characters is required", () => {
  assert.notEqual(validateReason(""), "");
  assert.notEqual(validateReason("   short  "), "");
  assert.equal(validateReason("Specialist referral"), "");
  assert.notEqual(validateReason("x".repeat(501)), "");
});

test("requests carry only ids and a trimmed reason, never an actor", () => {
  const assign = buildAssignmentRequest("assign", { patientId: "7", physicianId: "4", reason: "  Fictional new referral " });
  assert.deepEqual(assign, { path: "assign", body: { patient_id: 7, physician_id: 4, reason: "Fictional new referral" } });
  const move = buildAssignmentRequest("reassign", { patientId: 7, fromId: 4, toId: 5, reason: "Fictional specialist change" });
  assert.deepEqual(move.body, { patient_id: 7, from_physician_id: 4, to_physician_id: 5, reason: "Fictional specialist change" });
  assert.throws(() => buildAssignmentRequest("reassign", { patientId: 7, fromId: 4, toId: 4, reason: "Fictional specialist change" }));
  assert.throws(() => buildAssignmentRequest("revoke", { patientId: 7, physicianId: 4, reason: "no" }));
});

test("only active doctors who are not already linked are offered", () => {
  const doctors = [{ user_id: 4 }, { user_id: 5 }];
  assert.deepEqual(assignableDoctors({ physicians: [{ user_id: 4 }] }, doctors), [{ user_id: 5 }]);
});
