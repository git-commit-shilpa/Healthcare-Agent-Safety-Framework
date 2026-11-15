import assert from "node:assert/strict";
import test from "node:test";

import {
  ageProblem, buildPermissionBody, canEditPermissions, changeProblem, describeChange, inviteBody, inviteMessage,
  isLockoutProtected, startChange,
} from "./adminOps.js";

test("only an admin holding manage_permissions can edit", () => {
  assert.equal(canEditPermissions({ role: "admin", permissions: ["manage_users", "manage_permissions"] }), true);
  assert.equal(canEditPermissions({ role: "admin", permissions: ["manage_users"] }), false);
  assert.equal(canEditPermissions({ role: "technician", permissions: ["manage_permissions"] }), false);
  assert.equal(canEditPermissions(null), false);
});

test("lock-out permissions cannot be revoked from the UI, but other cells flip", () => {
  assert.equal(isLockoutProtected("Admin", "manage_users"), true);
  assert.equal(startChange("Admin", "manage_permissions", true), null);
  assert.deepEqual(startChange("Technician", "upload_test_result", true),
    { role: "Technician", action: "upload_test_result", current: true, next: false, reason: "", confirmed: false });
  assert.equal(startChange("Technician", "upload_test_result", false).next, true);
});

test("a reason and an explicit confirmation are required", () => {
  const change = startChange("Technician", "upload_test_result", true);
  assert.match(changeProblem(change), /reason/);
  assert.match(changeProblem({ ...change, reason: "too short" }), /reason/);
  assert.match(changeProblem({ ...change, reason: "Reviewed with the clinic lead." }), /Confirm/);
  assert.equal(changeProblem({ ...change, reason: " Reviewed with the clinic lead. ", confirmed: true }), "");
});

test("the request carries the value the Admin saw, the new value, the trimmed reason and the confirmation", () => {
  const change = { ...startChange("Technician", "upload_test_result", true), reason: "  Reviewed with the clinic lead.  ", confirmed: true };
  assert.deepEqual(buildPermissionBody(change), {
    role: "Technician", action: "upload_test_result", allowed: false, expected_allowed: true,
    reason: "Reviewed with the clinic lead.", confirm: true,
  });
  assert.equal(describeChange(change), "Revoke “upload test result” from Technician");
});

test("patient invites carry age and technician only for patients, and only when given", () => {
  const form = { name: "A", email: "a@example.com", role: "patient", age: " 41 " };
  assert.deepEqual(inviteBody(form, "6"), { name: "A", email: "a@example.com", role: "patient", age: 41, technician_user_id: 6 });
  assert.deepEqual(inviteBody({ ...form, age: "" }, ""), { name: "A", email: "a@example.com", role: "patient" });
  assert.deepEqual(inviteBody({ ...form, role: "physician" }, "6"), { name: "A", email: "a@example.com", role: "physician" });
});

test("age validation", () => {
  assert.equal(ageProblem(""), "");
  assert.equal(ageProblem("0"), "");
  assert.equal(ageProblem("120"), "");
  assert.notEqual(ageProblem("121"), "");
  assert.notEqual(ageProblem("-1"), "");
  assert.notEqual(ageProblem("4.5"), "");
});

test("a half-finished onboarding offers a retry", () => {
  const ok = inviteMessage({ email: "a@example.com", user_id: 7, onboarding: { status: "onboarded" } });
  assert.equal(ok.retryUserId, null);
  const pending = inviteMessage({ email: "a@example.com", user_id: 7, onboarding: { status: "pending_retry", message: "Use Complete onboarding." } });
  assert.equal(pending.retryUserId, 7);
  assert.match(pending.text, /Complete onboarding/);
  assert.equal(inviteMessage({ email: "a@example.com", user_id: 8, onboarding: null }).retryUserId, null);
});
