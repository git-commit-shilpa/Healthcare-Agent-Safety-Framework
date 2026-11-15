import assert from "node:assert/strict";
import test from "node:test";

import { assignableDoctors, buildAssignmentRequest, validateReason } from "./assignments.js";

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
