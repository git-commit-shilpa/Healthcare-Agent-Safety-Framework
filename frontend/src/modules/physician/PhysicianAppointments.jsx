import { useState } from "react";
import { Link, useOutletContext } from "react-router-dom";

import { PageHeader } from "../../shared/WorkspaceShell.jsx";
import { describeError } from "../../shared/taskApi.js";
import { useRemote } from "../../shared/useRemote.js";
import { Badge, EmptyMessage, ErrorMessage, LoadingMessage, Panel, RefreshButton } from "../../shared/workspaceUi.jsx";
import { statusTone } from "./physician.js";
import { completeAppointment, listAppointments } from "./physicianApi.js";

/** Presentational list, separate from the fetching page so it can be tested. */
export function AppointmentList({ items, busyId, onComplete }) {
  if (items.length === 0) return <EmptyMessage>No appointments here.</EmptyMessage>;
  return (
    <ul className="ph-records">
      {items.map((appointment) => (
        <li className={`ph-record${appointment.status === "Completed" ? " is-closed" : ""}`} key={appointment.appointment_id}>
          <div className="ph-record-top">
            <h4>{appointment.local_label}</h4>
            <Badge tone={statusTone(appointment.status)}>{appointment.status}</Badge>
          </div>
          <p>{appointment.patient_name ?? "Patient"} · Request #{appointment.request_id}</p>
          <p className="ph-meta">
            {appointment.signed_off ? "Consultation signed off by you." : "Not signed off yet."}
            {" "}Appointment status is managed by the care team.
          </p>
          {appointment.status === "Confirmed" && (
            <div className="ph-actions">
              {appointment.can_complete ? (
                <button
                  className="ws-btn ws-btn-primary ws-btn-small"
                  disabled={busyId !== null}
                  onClick={() => onComplete(appointment)}
                  type="button"
                >
                  {busyId === appointment.appointment_id ? "Saving…" : "Sign off consultation"}
                </button>
              ) : (
                <span className="ph-meta">{appointment.signed_off ? "Already signed off." : "Can be signed off once it has started."}</span>
              )}
              {appointment.patient_id ? (
                <Link
                  className="ws-btn ws-btn-secondary ws-btn-small"
                  to={`/dashboard/physician/patients?patient=${appointment.patient_id}&appointment=${appointment.appointment_id}`}
                >
                  Add consultation observation
                </Link>
              ) : (
                <span className="ph-meta">This patient is not assigned to you, so their record is not available.</span>
              )}
            </div>
          )}
        </li>
      ))}
    </ul>
  );
}

export default function PhysicianAppointmentsPage() {
  const { session } = useOutletContext();
  const token = session.access_token;
  const [status, setStatus] = useState("Confirmed");
  const [busyId, setBusyId] = useState(null);
  const [notice, setNotice] = useState({ tone: "", text: "" });
  const appointments = useRemote(() => listAppointments(token, status), [token, status]);

  async function handleComplete(appointment) {
    setBusyId(appointment.appointment_id);
    setNotice({ tone: "", text: "" });
    try {
      await completeAppointment(token, appointment.appointment_id);
      setNotice({ tone: "success", text: "Consultation signed off." });
    } catch (error) {
      setNotice({ tone: "error", text: describeError(error) });
    } finally {
      setBusyId(null);
      appointments.reload();
    }
  }

  return (
    <>
      <PageHeader
        actions={<RefreshButton busy={appointments.status === "loading"} label="Refresh" onClick={appointments.reload} />}
        description="Appointments the care team has confirmed with you. Appointment requests are approved or rejected by the Technician, not here."
        eyebrow="CLINICAL CARE"
        icon="calendar"
        title="Appointments"
      />
      <Panel eyebrow="YOUR APPOINTMENTS" icon="calendar" title={status === "Confirmed" ? "Confirmed" : "Completed"} titleId="ph-appointments-title" tone={3}>
        <div aria-label="Appointment status" className="ph-tabs" role="tablist">
          {["Confirmed", "Completed"].map((value) => (
            <button aria-selected={status === value} className={`ph-tab${status === value ? " is-active" : ""}`} key={value} onClick={() => setStatus(value)} role="tab" type="button">
              {value}
            </button>
          ))}
        </div>
        {notice.text && <p className={`ws-callout ws-callout-${notice.tone}`} role={notice.tone === "error" ? "alert" : "status"}>{notice.text}</p>}
        {appointments.status === "loading" && <LoadingMessage />}
        {appointments.status === "unavailable" && <EmptyMessage>Appointments are not switched on for this environment yet.</EmptyMessage>}
        {appointments.status === "error" && <ErrorMessage message={appointments.error} onRetry={appointments.reload} />}
        {appointments.status === "ready" && <AppointmentList busyId={busyId} items={appointments.data} onComplete={handleComplete} />}
      </Panel>
    </>
  );
}
