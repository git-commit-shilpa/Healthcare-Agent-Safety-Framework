import assert from "node:assert/strict";
import test from "node:test";

import {
  CATEGORY_LABELS,
  EMPTY_DECISION_FORM,
  allowWarning,
  availableDecisions,
  buildDecisionPayload,
  canComplete,
  canStartReview,
  describeDecisionResult,
  eventLabel,
  filterTasks,
  groupCounts,
  needsPhysician,
  statusMeta,
  validateDecisionForm,
} from "./technician.js";

const form = (overrides) => ({ ...EMPTY_DECISION_FORM, ...overrides });

test("every backend category and status has a label", () => {
  assert.equal(Object.keys(CATEGORY_LABELS).length, 10); // nine request categories + record_correction (migration 014)
  for (const status of ["Submitted", "In Review", "On Hold", "Awaiting Physician", "In Progress", "Completed", "Declined", "Cancelled"]) {
    const meta = statusMeta(status);
    assert.ok(meta.label.length > 0 && meta.tone.length > 0, status);
    assert.notEqual(meta.label, "Unknown", status);
  }
  assert.deepEqual(statusMeta("Mystery"), { label: "Mystery", tone: "neutral" });
});

test("task groups filter by status and count correctly", () => {
  const items = [
    { status: "Submitted" }, { status: "In Review" }, { status: "In Progress" },
    { status: "On Hold" }, { status: "Awaiting Physician" }, { status: "Completed" }, { status: "Declined" },
  ];
  assert.equal(filterTasks(items, "needs_review").length, 2);
  assert.equal(filterTasks(items, "waiting").length, 2);
  assert.equal(filterTasks(items, "closed").length, 2);
  assert.equal(filterTasks(items, "all").length, 7);
  assert.deepEqual(groupCounts(items), { needs_review: 2, in_progress: 1, waiting: 2, closed: 2, all: 7 });
});

test("available decisions mirror the backend state machine", () => {
  assert.deepEqual(availableDecisions({ status: "Submitted" }), []);
  assert.deepEqual(availableDecisions({ status: "In Review" }), ["ALLOW", "BLOCK", "HOLD"]);
  assert.deepEqual(availableDecisions({ status: "On Hold" }), ["BLOCK"]);
  assert.deepEqual(availableDecisions({ status: "In Progress" }), []);
  assert.deepEqual(availableDecisions({ status: "Completed" }), []);
  assert.deepEqual(availableDecisions({ status: "Awaiting Physician", approval_status: "pending" }), []);
  assert.deepEqual(availableDecisions({ status: "Awaiting Physician", approval_status: "approved" }), ["ALLOW", "BLOCK"]);
  assert.deepEqual(availableDecisions({ status: "Awaiting Physician", approval_status: "rejected" }), ["BLOCK"]);
});

test("review, complete and physician-need helpers", () => {
  assert.equal(canStartReview({ status: "Submitted" }), true);
  assert.equal(canStartReview({ status: "On Hold" }), true);
  assert.equal(canStartReview({ status: "In Review" }), false);
  assert.equal(canComplete({ status: "In Progress" }), true);
  assert.equal(canComplete({ status: "In Review" }), false);
  assert.equal(needsPhysician({ requires_physician_approval: true, status: "In Review" }), true);
  assert.equal(needsPhysician({ requires_physician_approval: false, status: "Awaiting Physician" }), true);
  assert.equal(needsPhysician({ requires_physician_approval: false, status: "In Review" }), false);
});

test("the ALLOW warning appears whenever a granted physician approval is missing", () => {
  assert.equal(allowWarning({ requires_physician_approval: false, status: "In Review", approval_status: "none" }), null);
  assert.match(allowWarning({ requires_physician_approval: true, status: "In Review", approval_status: "none" }), /HOLD/);
  assert.match(allowWarning({ requires_physician_approval: true, status: "Awaiting Physician", approval_status: "pending" }), /approval/);
  assert.match(allowWarning({ requires_physician_approval: true, status: "Awaiting Physician", approval_status: "rejected" }), /declined/);
  assert.match(allowWarning({ requires_physician_approval: true, status: "Awaiting Physician", approval_status: "invalid" }), /not valid/);
  assert.equal(allowWarning({ requires_physician_approval: true, status: "Awaiting Physician", approval_status: "approved" }), null);
});

test("BLOCK and HOLD require an internal reason and a patient message; ALLOW does not", () => {
  assert.equal(validateDecisionForm(form({ decision: "ALLOW" })).valid, true);
  assert.equal(validateDecisionForm(form({})).errors.decision !== undefined, true);
  const block = validateDecisionForm(form({ decision: "BLOCK" }));
  assert.deepEqual(Object.keys(block.errors).sort(), ["internalNote", "patientMessage"]);
  assert.equal(validateDecisionForm(form({ decision: "BLOCK", internalNote: "  ", patientMessage: "m" })).errors.internalNote !== undefined, true);
  assert.equal(validateDecisionForm(form({ decision: "BLOCK", internalNote: "n", patientMessage: "m" })).valid, true);
  const hold = validateDecisionForm(form({ decision: "HOLD", internalNote: "n", patientMessage: "m" }));
  assert.deepEqual(Object.keys(hold.errors), ["holdReason"]);
  assert.equal(validateDecisionForm(form({ decision: "HOLD", holdReason: "physician_approval", internalNote: "n", patientMessage: "m" })).valid, true);
  assert.equal(validateDecisionForm(form({ decision: "ALLOW", internalNote: "x".repeat(2001) })).errors.internalNote !== undefined, true);
  assert.equal(validateDecisionForm(form({ decision: "ALLOW", patientMessage: "x".repeat(501) })).errors.patientMessage !== undefined, true);
});

test("the payload contains only accepted fields, trimmed, and no actor or status", () => {
  assert.deepEqual(buildDecisionPayload(form({ decision: "ALLOW" })), { decision: "ALLOW" });
  assert.deepEqual(
    buildDecisionPayload(form({ decision: "HOLD", holdReason: "needs_information", internalNote: " why ", patientMessage: " tell us " })),
    { decision: "HOLD", hold_reason: "needs_information", internal_note: "why", patient_message: "tell us" },
  );
  // A stale hold reason must not leak into a BLOCK.
  assert.deepEqual(
    buildDecisionPayload(form({ decision: "BLOCK", holdReason: "physician_approval", internalNote: "n", patientMessage: "m" })),
    { decision: "BLOCK", internal_note: "n", patient_message: "m" },
  );
});

test("decision results are explained, and an override is never shown as success", () => {
  assert.equal(describeDecisionResult({ outcome: "executed", explanation: "ok" }).tone, "success");
  assert.equal(describeDecisionResult({ outcome: "approval_requested" }).tone, "info");
  const escalated = describeDecisionResult({ outcome: "escalated", explanation: "needs approval" });
  assert.deepEqual([escalated.tone, escalated.message], ["warning", "needs approval"]);
  assert.equal(describeDecisionResult({ outcome: "rejected", explanation: "no" }).tone, "error");
  assert.equal(describeDecisionResult({}).tone, "error");
});

test("history labels", () => {
  assert.equal(eventLabel({ event_type: "decision", decision: "HOLD", hold_reason: "needs_information" }), "Decision: HOLD (needs information)");
  assert.equal(eventLabel({ event_type: "decision_rejected", decision: "ALLOW" }), "Decision not applied: ALLOW");
  assert.equal(eventLabel({ event_type: "info_provided" }), "Patient added information");
  assert.equal(eventLabel({ event_type: "whatever" }), "Update");
});

test("scopeTasks keeps appointment requests out of Tasks and out of the way of everything else", async () => {
  const { scopeTasks } = await import("./technician.js");
  const items = [
    { task_id: 1, category: "appointment_scheduling" },
    { task_id: 2, category: "general_inquiry" },
    { task_id: 3, category: "medication_request" },
  ];
  assert.deepEqual(scopeTasks(items, "tasks").map((t) => t.task_id), [2, 3]);
  assert.deepEqual(scopeTasks(items, "scheduling").map((t) => t.task_id), [1]);
});

// ---- consultation completion and no-show (the database enforces the same rules) -----------------------------------
import { canComplete as completeAllowed, canRecordNoShow, completionHint } from "./technician.js";

const ended = new Date("2030-01-01T12:00:00Z");
const appt = (over = {}) => ({ status: "In Progress", appointment: { ends_at: "2030-01-01T10:00:00Z", consultation_signed_off_at: null, ...over } });

test("an appointment can be completed only after the Physician's sign-off; other requests complete as before", () => {
  assert.equal(completeAllowed({ status: "In Progress" }), true);
  assert.equal(completeAllowed(appt()), false);
  assert.equal(completeAllowed(appt({ consultation_signed_off_at: "2030-01-01T11:00:00Z" })), true);
  assert.equal(completeAllowed({ ...appt({ consultation_signed_off_at: "x" }), status: "Completed" }), false);
});

test("no-show is offered only for an ended, un-signed-off, in-progress appointment", () => {
  assert.equal(canRecordNoShow(appt(), ended), true);
  assert.equal(canRecordNoShow(appt({ ends_at: "2030-01-02T10:00:00Z" }), ended), false); // not ended yet
  assert.equal(canRecordNoShow(appt({ consultation_signed_off_at: "x" }), ended), false);  // signed off
  assert.equal(canRecordNoShow({ status: "In Progress" }, ended), false);                   // not an appointment
  assert.equal(canRecordNoShow({ ...appt(), status: "Completed" }, ended), false);
});

test("the hint explains why completion is unavailable and points to no-show only when it is possible", () => {
  assert.match(completionHint(appt(), ended), /record a no-show/);
  assert.doesNotMatch(completionHint(appt({ ends_at: "2030-01-02T10:00:00Z" }), ended), /no-show/);
  assert.equal(completionHint(appt({ consultation_signed_off_at: "x" }), ended), null);
  assert.equal(completionHint({ status: "In Progress" }, ended), null);
});

// ---- reviewer selection ------------------------------------------------------------------------------------------
import { reviewerNeedsChoice, reviewerProblem } from "./technician.js";
import { buildCorrectionPayload } from "./correctionCoordination.js";

const two = { reviewers: [{ user_id: 4, name: "Dr Four" }, { user_id: 5, name: "Dr Five" }], appointment_fixed: false };
const one = { reviewers: [{ user_id: 4, name: "Dr Four" }], appointment_fixed: false };

test("a reviewer is chosen explicitly only when several are eligible; exactly one is automatic", () => {
  assert.equal(reviewerNeedsChoice(two), true);
  assert.equal(reviewerNeedsChoice(one), false);
  assert.equal(reviewerNeedsChoice({ ...two, appointment_fixed: true }), false); // the appointment's own Physician
  assert.equal(reviewerNeedsChoice(null), false);
});

test("submission is blocked until the situation is resolved, and never picks a reviewer for the Technician", () => {
  assert.match(reviewerProblem(null, ""), /Checking/);
  assert.match(reviewerProblem({ reviewers: [] }, ""), /No eligible Physician/);
  assert.match(reviewerProblem(two, ""), /Choose which Physician/);
  assert.match(reviewerProblem(two, "99"), /from the list/);
  assert.equal(reviewerProblem(two, "5"), "");
  assert.equal(reviewerProblem(one, ""), "");
});

test("the chosen reviewer is sent only with a physician referral or an authorization request", () => {
  const hold = { decision: "HOLD", holdReason: "physician_approval", internalNote: "n", patientMessage: "m" };
  assert.equal(buildDecisionPayload(hold, "5").reviewer_id, 5);
  assert.equal("reviewer_id" in buildDecisionPayload(hold), false);
  assert.equal("reviewer_id" in buildDecisionPayload({ ...hold, holdReason: "needs_information" }, "5"), false);
  assert.equal("reviewer_id" in buildDecisionPayload({ ...hold, decision: "BLOCK", holdReason: "" }, "5"), false);
  const auth = { action: "request_physician_authorization", internalNote: "n", patientMessage: "" };
  assert.equal(buildCorrectionPayload(auth, "5").reviewer_id, 5);
  assert.equal("reviewer_id" in buildCorrectionPayload({ ...auth, action: "close" }, "5"), false);
});
