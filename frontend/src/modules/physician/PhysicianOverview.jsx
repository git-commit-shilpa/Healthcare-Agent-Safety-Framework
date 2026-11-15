import { useOutletContext } from "react-router-dom";

import { workspacePages } from "../../app/routeAccess.js";
import { PageHeader } from "../../shared/WorkspaceShell.jsx";
import { useRemote } from "../../shared/useRemote.js";
import { ErrorMessage, ModuleLink, RefreshButton, StatCard } from "../../shared/workspaceUi.jsx";
import { getDashboard } from "./physicianApi.js";

const LINKS = {
  patients: { tone: 1, description: "History, diagnoses, prescriptions, treatment plans and notes for patients assigned to you." },
  referrals: { tone: 2, description: "Technician referrals and patient correction requests waiting for your decision." },
  appointments: { tone: 3, description: "Your confirmed appointments. Mark a consultation completed when it is done." },
  schedule: { tone: 4, description: "Your weekly availability and schedule exceptions." },
  assistant: { tone: 1, description: "Decision support and drafts. Nothing is saved without your authorization." },
};

export default function PhysicianOverviewPage() {
  const { user, session } = useOutletContext();
  const dashboard = useRemote(() => getDashboard(session.access_token), [session.access_token]);
  const firstName = (user.name || "Doctor").trim().split(/\s+/)[0];
  const note = dashboard.status === "loading" ? "Loading…" : dashboard.status === "unavailable" ? "Not ready yet" : dashboard.status === "error" ? "Could not load" : null;
  const value = (pick) => (dashboard.status === "ready" ? pick(dashboard.data) ?? "—" : "—");
  const pages = workspacePages.physician.filter((page) => LINKS[page.path]);

  return (
    <>
      <PageHeader
        actions={<RefreshButton busy={dashboard.status === "loading"} onClick={dashboard.reload} />}
        description="Your assigned patients and the clinical work waiting for you. Technicians confirm or reject appointment requests; you decide clinical questions."
        eyebrow="CLINICAL CARE"
        icon="overview"
        title={`Welcome, ${firstName}.`}
      />

      {dashboard.status === "unavailable" && (
        <p className="ws-callout ws-callout-info" role="status">
          The Physician workspace is not switched on for this environment yet.
        </p>
      )}
      {dashboard.status === "error" && <ErrorMessage message={dashboard.error} onRetry={dashboard.reload} />}

      <div className="ws-stat-grid">
        <StatCard icon="users" label="Assigned patients" note={note ?? "Patients in your care"} tone={1} value={value((d) => d.assigned_patients)} />
        <StatCard icon="escalate" label="Awaiting your decision" note={note ?? "Referrals and corrections"} tone={2} value={value((d) => d.pending_approvals)} />
        <StatCard icon="calendar" label="Confirmed appointments" note={note ?? "Confirmed by the care team"} tone={3} value={value((d) => d.confirmed_appointments)} />
        <StatCard icon="assistant" label="AI drafts to review" note={note ?? "Not saved until you authorize"} tone={4} value={value((d) => d.open_ai_proposals)} />
      </div>

      {pages.length > 0 && (
        <div className="ws-stack">
          {pages.map((page) => (
            <ModuleLink
              description={LINKS[page.path].description}
              icon={page.icon}
              key={page.path}
              title={page.label}
              to={`/dashboard/physician/${page.path}`}
              tone={LINKS[page.path].tone}
            />
          ))}
        </div>
      )}
    </>
  );
}
