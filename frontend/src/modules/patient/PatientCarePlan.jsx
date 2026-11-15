import { Link, useNavigate, useOutletContext } from "react-router-dom";

import { dashboardPath } from "../../app/routeAccess.js";
import { PageHeader } from "../../shared/WorkspaceShell.jsx";
import { taskRequest } from "../../shared/taskApi.js";
import { useRemote } from "../../shared/useRemote.js";
import { Badge, EmptyMessage, ErrorMessage, LoadingMessage, Panel, RefreshButton } from "../../shared/workspaceUi.jsx";
import { activeMedications, discontinuedMedications, followUpPrefill, hasFollowUp } from "./carePlan.js";
import "./carePlans.css";

const getCarePlan = (token) => taskRequest("/patient/care-plan", token);

function Advice({ title, children }) {
  if (!children) return null;
  return (
    <div className="cp-advice">
      <h5>{title}</h5>
      <p>{children}</p>
    </div>
  );
}

function MedicationList({ items, label }) {
  if (items.length === 0) return null;
  return (
    <ul aria-label={label} className="cp-meds">
      {items.map((m, i) => (
        <li key={`${m.medication}-${i}`}>
          <strong>{m.medication}</strong> {m.strength} · {m.dosage} · {m.frequency}
          {m.route ? ` · ${m.route}` : ""}{m.duration ? ` · ${m.duration}` : ""}
          {m.instructions && <span className="cp-med-note"> — {m.instructions}</span>}
        </li>
      ))}
    </ul>
  );
}

export default function PatientCarePlanPage() {
  const { session } = useOutletContext();
  const token = session.access_token;
  const navigate = useNavigate();
  const care = useRemote(() => getCarePlan(token), [token]);
  const plans = care.status === "ready" ? care.data.plans : [];
  const history = care.status === "ready" ? care.data.medication_history : [];

  // Opens the existing appointment request form with the doctor and details filled in. Nothing is booked from here.
  function scheduleFollowUp(plan) {
    navigate(dashboardPath("patient", "appointments"), { state: { followUp: followUpPrefill(plan) } });
  }

  return (
    <>
      <PageHeader
        actions={<RefreshButton busy={care.status === "loading"} label="Refresh" onClick={care.reload} />}
        description="Prescriptions, follow-up recommendations and care instructions your doctor has published for you. This page is read-only."
        eyebrow="YOUR CARE"
        icon="pending"
        title="Prescriptions & Follow-ups"
      />
      {care.status === "unavailable" && (
        <p className="ws-callout ws-callout-info" role="status">This section is not available yet. Please check back soon.</p>
      )}
      {care.status === "loading" && !care.data && <LoadingMessage />}
      {care.status === "error" && <ErrorMessage message={care.error} onRetry={care.reload} />}
      {care.status === "ready" && plans.length === 0 && (
        <Panel eyebrow="NOTHING YET" icon="records" title="No published care plan" titleId="cp-none" tone={1}>
          <EmptyMessage>Your doctor has not published a care plan for you yet. Drafts are never shown here.</EmptyMessage>
        </Panel>
      )}

      {plans.map((plan) => (
        <Panel
          eyebrow={`FROM ${plan.physician_name ?? "YOUR DOCTOR"}`.toUpperCase()}
          icon="records"
          key={plan.plan_key}
          subtitle={plan.published_at ? `Published ${new Date(plan.published_at).toLocaleDateString()}` : undefined}
          title="Your care plan"
          titleId={`cp-plan-${plan.plan_key}`}
          tone={1}
        >
          <h4 className="ws-section-title">Current medications</h4>
          {activeMedications(plan).length === 0 ? <p>No current medications.</p> : <MedicationList items={activeMedications(plan)} label="Current medications" />}
          {discontinuedMedications(plan).length > 0 && (
            <>
              <h4 className="ws-section-title">Stopped medications</h4>
              <MedicationList items={discontinuedMedications(plan)} label="Stopped medications" />
            </>
          )}

          {hasFollowUp(plan) && (
            <div className="cp-followup">
              <h4 className="ws-section-title">Recommended follow-up</h4>
              <p>
                {plan.follow_up_date ? `Around ${plan.follow_up_date}` : "When convenient"}
                {plan.follow_up_time_pref && plan.follow_up_time_pref !== "Any" ? ` · ${plan.follow_up_time_pref.toLowerCase()} preferred` : ""}
                {plan.follow_up_reason ? ` — ${plan.follow_up_reason}` : ""}
              </p>
              <p className="ws-form-note">This is a recommendation. Scheduling sends a request that a care team member confirms; it is not a booking.</p>
              <button className="ws-btn ws-btn-primary" onClick={() => scheduleFollowUp(plan)} type="button">Schedule follow-up</button>
            </div>
          )}

          <Advice title="Recommended tests">{plan.recommended_tests}</Advice>
          <Advice title="Lifestyle suggestions">{plan.lifestyle_suggestions}</Advice>
          <Advice title="Precautions">{plan.precautions}</Advice>
          <Advice title="Additional instructions">{plan.patient_instructions}</Advice>
        </Panel>
      ))}

      {history.length > 0 && (
        <Panel eyebrow="HISTORY" icon="history" subtitle="Every medication your doctor has published, newest first." title="Medication history" titleId="cp-history" tone={2}>
          <div className="ws-table-wrap">
            <table className="ws-table">
              <caption className="ws-visually-hidden">Medication history</caption>
              <thead><tr><th scope="col">Medication</th><th scope="col">Dosage</th><th scope="col">Status</th><th scope="col">Published</th></tr></thead>
              <tbody>
                {history.map((h) => (
                  <tr key={`${h.prescription_key}-${h.revision}`}>
                    <td>{h.medication} {h.strength}</td>
                    <td>{h.dosage} · {h.frequency}</td>
                    <td><Badge tone={h.status === "Active" ? "approved" : "inactive"}>{h.status === "Active" ? "Current" : "Stopped"}</Badge></td>
                    <td>{h.published_at ? new Date(h.published_at).toLocaleDateString() : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}
      <p className="ws-form-note">Questions about your medicines? <Link to={dashboardPath("patient", "assistant")}>Ask the assistant</Link> or contact your care team. The assistant cannot change your prescriptions.</p>
    </>
  );
}
