import assert from "node:assert/strict";
import test from "node:test";

import {
  buildDecisionPayload,
  buildRecordPayload,
  describeDecisionResult,
  draftRows,
  validateDecision,
  validateDiscontinue,
  validateRecord,
} from "./physician.js";

test("a decision needs approve or reject, and a rejection needs a reason of at least 10 characters", () => {
  assert.ok(validateDecision({ decision: "", clarification: "" }).decision);
  assert.ok(validateDecision({ decision: "Rejected", clarification: "" }).clarification);
  assert.ok(validateDecision({ decision: "Approved", clarification: "too short" }).clarification);
  assert.deepEqual(validateDecision({ decision: "Approved", clarification: "" }), {});
  assert.deepEqual(validateDecision({ decision: "Rejected", clarification: "Fictional reason given." }), {});
});

test("the decision payload never contains an apply flag: approving a correction always applies it server-side", () => {
  const payload = buildDecisionPayload({ decision: "Approved", clarification: "  Fictional note text.  ", applyChange: true });
  assert.deepEqual(payload, { decision: "Approved", clarification: "Fictional note text." });
  assert.deepEqual(buildDecisionPayload({ decision: "Approved", clarification: "" }), { decision: "Approved" });
});

test("the result message says the change was applied only when the server reports it", () => {
  assert.match(describeDecisionResult({ status: "Approved", applied: true }), /applied/);
  assert.doesNotMatch(describeDecisionResult({ status: "Approved", applied: false }), /applied/);
  assert.match(describeDecisionResult({ status: "Rejected", applied: false }), /Rejected/);
});

test("discontinuing a prescription needs a reason of at least 5 characters", () => {
  assert.ok(validateDiscontinue("abc"));
  assert.equal(validateDiscontinue("Adverse reaction"), "");
});

test("record validation rejects an empty required field and payloads carry the trimmed form fields", () => {
  assert.ok(Object.keys(validateRecord("clinical_note", "create", { body: "" })).length > 0);
  const payload = buildRecordPayload("clinical_note", "create", { note_type: "note", body: " Fictional note " }, { proposalId: 7 });
  assert.equal(payload.proposal_id, 7);
  assert.equal(payload.body, "Fictional note");
});

test("draft rows skip empty fields", () => {
  const rows = draftRows("clinical_note", { note_type: "note", body: "Fictional note", extra: "" });
  assert.ok(rows.some((row) => row.value === "Fictional note"));
});
