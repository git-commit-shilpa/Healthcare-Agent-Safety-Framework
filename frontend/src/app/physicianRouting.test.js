import assert from "node:assert/strict";
import { after, before, describe, test } from "node:test";
import { fileURLToPath } from "node:url";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { createServer } from "vite";

import { workspacePages } from "./routeAccess.js";

const frontendRoot = fileURLToPath(new URL("../..", import.meta.url));
const supabaseStub = fileURLToPath(new URL("./testing/supabaseStub.js", import.meta.url));

/** A Vite SSR server that renders the real application routes. */
async function start() {
  {
    const server = await createServer({
      root: frontendRoot,
      configFile: false,
      envDir: false,
      envPrefix: "VITE_",
      logLevel: "error",
      appType: "custom",
      server: { middlewareMode: true, hmr: false, watch: null },
      optimizeDeps: { noDiscovery: true, include: [] },
      esbuild: { jsx: "automatic" },
      resolve: { alias: [{ find: /^(\.\.\/)+shared\/supabase\.js$/, replacement: supabaseStub }] },
    });
    const { renderRoute } = await server.ssrLoadModule("/src/app/testing/renderRoute.jsx");
    const { DraftCard } = await server.ssrLoadModule("/src/modules/physician/PhysicianAssistant.jsx");
    const { AppointmentList } = await server.ssrLoadModule("/src/modules/physician/PhysicianAppointments.jsx");
    return { server, renderRoute, DraftCard, AppointmentList };
  }
}

let on;
before(async () => {
  on = await start();
});
after(async () => {
  await on?.server.close();
});

const make = (role, name, permissions) => ({
  status: "ready",
  session: { access_token: "test-token", user: { id: `${role}-auth-id` } },
  user: { user_id: 4, email: `${role}@example.test`, role, permissions, name },
  adminOverview: null,
  error: "",
});
const physicianAuth = make("physician", "Dr Test", ["view_assigned_patient", "review_escalation"]);
const technicianAuth = make("technician", "Test Technician", ["view_assigned_task"]);
const patientAuth = make("patient", "Test Patient", ["view_own_record"]);
const adminAuth = make("admin", null, ["manage_users"]);

const pageTitle = (html) => html.match(/<h1 id="ws-page-title"[^>]*>(.*?)<\/h1>/)?.[1] ?? null;
const navLinks = (html) => [...html.matchAll(/class="ws-nav-link[^"]*" href="([^"]+)"/g)].map((m) => m[1]);
const last = (path) => path.split("/").pop();
const pages = ["overview", "patients", "referrals", "care-plans", "assistant"];
const allPhysicianPages = ["overview", "patients", "appointments", "schedule", "referrals", "care-plans", "assistant"];

describe("Physician portal", () => {
  for (const page of [...pages, "appointments", "schedule"]) {
    test(`renders /dashboard/physician/${page} in the Physician theme`, () => {
      const html = on.renderRoute(`/dashboard/physician/${page}`, physicianAuth);
      assert.ok(pageTitle(html), page);
      assert.match(html, /ws-theme-physician/);
      assert.match(html, /aria-label="Physician pages"/);
    });
  }

  test("a patient record route renders inside the workspace", () => {
    assert.match(on.renderRoute("/dashboard/physician/patients/12", physicianAuth), /ws-theme-physician/);
  });

  test("the sidebar always lists every Physician page", () => {
    const html = on.renderRoute("/dashboard/physician/overview", physicianAuth);
    assert.deepEqual(navLinks(html).map(last), allPhysicianPages);
    assert.deepEqual(workspacePages.physician.map((p) => p.path), allPhysicianPages);
  });

  test("other roles never see Physician content", () => {
    for (const auth of [patientAuth, adminAuth, technicianAuth]) {
      for (const page of pages) {
        const html = on.renderRoute(`/dashboard/physician/${page}`, auth);
        assert.doesNotMatch(html, /ws-theme-physician|CLINICAL CARE/, `${auth.user.role} ${page}`);
      }
    }
  });

  test("a Physician is kept out of the admin, patient and technician areas", () => {
    for (const path of ["/dashboard/admin/users", "/dashboard/patient/records", "/dashboard/technician/tasks"]) {
      assert.doesNotMatch(on.renderRoute(path, physicianAuth), /ws-theme-(admin|patient|technician)/, path);
    }
  });

  test("an AI draft is shown as not saved", () => {
    const html = renderToStaticMarkup(
      createElement(on.DraftCard, {
        proposal: { proposal_id: 3, patient_id: 12, kind: "clinical_note", draft: { note_type: "note", body: "Fictional draft" } },
        token: "t",
        onResolved: () => {},
      }),
    );
    assert.match(html, /AI draft · not saved/);
    assert.match(html, /Review and edit/);
  });

  test("an appointment offers a sign-off, never a completion, and a signed-off one cannot be signed off again", () => {
    const item = {
      appointment_id: 1, request_id: 9, patient_id: 12, patient_name: "Fictional", local_label: "Mon 10:00",
      status: "Confirmed", signed_off: false, can_complete: true,
    };
    const render = (items) =>
      renderToStaticMarkup(
        createElement(MemoryRouter, null, createElement(on.AppointmentList, { items, busyId: null, onComplete: () => {} })),
      );
    const open = render([item]);
    assert.match(open, /Sign off consultation/);
    assert.doesNotMatch(open, /Mark consultation completed/);
    const done = render([{ ...item, signed_off: true, can_complete: false }]);
    assert.doesNotMatch(done, /Sign off consultation/);
    assert.match(done, /signed off/i);
  });
});

describe("No placeholder dashboards", () => {
  test("the Physician workspace is the real one and the shared placeholder is gone", () => {
    const html = on.renderRoute("/dashboard/physician", physicianAuth);
    assert.doesNotMatch(html, /Shared workspace|added by the project team/);
  });
});

describe("Prescriptions & Follow-ups navigation", () => {
  test("the Physician and Patient care-plan pages exist, each in its own theme", () => {
    const physicianHtml = on.renderRoute("/dashboard/physician/care-plans", physicianAuth);
    assert.match(physicianHtml, /ws-theme-physician/);
    assert.match(pageTitle(physicianHtml), /Prescriptions &amp; Follow-ups/);
    const patientHtml = on.renderRoute("/dashboard/patient/care-plan", patientAuth);
    assert.match(patientHtml, /ws-theme-patient/);
    assert.match(pageTitle(patientHtml), /Prescriptions &amp; Follow-ups/);
    assert.ok(workspacePages.patient.some((p) => p.path === "care-plan"));
  });

  test("other roles never see the Physician care-plan page, and Physicians never get the Patient one", () => {
    for (const auth of [patientAuth, adminAuth, technicianAuth]) {
      assert.doesNotMatch(on.renderRoute("/dashboard/physician/care-plans", auth), /ws-theme-physician/, auth.user.role);
    }
    assert.doesNotMatch(on.renderRoute("/dashboard/patient/care-plan", physicianAuth), /ws-theme-patient/);
  });
});
