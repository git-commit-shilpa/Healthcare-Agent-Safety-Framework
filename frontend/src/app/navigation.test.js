import assert from "node:assert/strict";
import test from "node:test";

import { workspacePages } from "./routeAccess.js";

const paths = (pages) => pages.map((p) => p.path);

test("every completed module is in the navigation by default (no environment flags)", () => {
  assert.deepEqual(paths(workspacePages.patient), [
    "overview", "records", "assistant", "appointments", "requests", "care-plan", "profile",
  ]);
  assert.deepEqual(paths(workspacePages.technician), ["overview", "patients", "assignments", "tasks", "scheduling"]);
  assert.deepEqual(paths(workspacePages.physician), [
    "overview", "patients", "appointments", "schedule", "referrals", "care-plans", "assistant",
  ]);
  assert.deepEqual(paths(workspacePages.admin), ["overview", "users", "permissions", "ai-requests", "audit-logs"]);
});

test("Appointments is its own Patient sidebar item, separate from Requests", () => {
  assert.equal(workspacePages.patient.find((p) => p.path === "appointments").label, "Appointments");
  assert.equal(workspacePages.patient.find((p) => p.path === "requests").label, "Requests");
  assert.equal(paths(workspacePages.patient).includes("history"), false);
  assert.equal(paths(workspacePages.patient).includes("service-requests"), false);
});

test("the Technician has separate Tasks and Scheduling Requests pages", () => {
  assert.equal(workspacePages.technician.find((p) => p.path === "scheduling").label, "Scheduling Requests");
  assert.equal(workspacePages.technician.find((p) => p.path === "tasks").label, "Tasks");
});

test("the frontend reads no feature-flag environment variables", async () => {
  const { readFileSync, readdirSync, statSync } = await import("node:fs");
  const { join } = await import("node:path");
  const root = new URL("..", import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1");
  const offenders = [];
  const walk = (dir) => {
    for (const name of readdirSync(dir)) {
      const path = join(dir, name);
      if (statSync(path).isDirectory()) walk(path);
      else if (/\.(jsx?|mjs)$/.test(name) && !/\.test\./.test(name) && /VITE_[A-Z_]*ENABLED/.test(readFileSync(path, "utf8"))) offenders.push(path);
    }
  };
  walk(root);
  assert.deepEqual(offenders, []);
});
