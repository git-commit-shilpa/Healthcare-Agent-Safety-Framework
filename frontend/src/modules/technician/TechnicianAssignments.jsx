import { useId, useRef, useState } from "react";
import { useOutletContext } from "react-router-dom";

import { PageHeader } from "../../shared/WorkspaceShell.jsx";
import { describeError } from "../../shared/taskApi.js";
import { useRemote } from "../../shared/useRemote.js";
import {
  Badge,
  EmptyMessage,
  ErrorMessage,
  LoadingMessage,
  Panel,
  RefreshButton,
} from "../../shared/workspaceUi.jsx";
import {
  ACTION_LABELS,
  CONSEQUENCES,
  MAX_REASON,
  SOURCE_LABELS,
  assignableDoctors,
  buildAssignmentRequest,
  describeOutcome,
  validateReason,
} from "./assignments.js";
import { changeAssignment, getAssignmentHistory, getAssignments } from "./technicianApi.js";


function ChangeForm({ kind, patient, doctors, physician, token, onDone, onCancel }) {
  const id = useId();
  const [target, setTarget] = useState("");
  const [reason, setReason] = useState("");
  const [touched, setTouched] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const inFlight = useRef(false);
  const options = assignableDoctors(patient, doctors);
  const problem = validateReason(reason);
  const needsTarget = kind !== "revoke";
  const title = { assign: "Assign a doctor", reassign: `Reassign ${physician?.name ?? "doctor"}`, revoke: `Revoke ${physician?.name ?? "doctor"}` }[kind];

  async function submit(event) {
    event.preventDefault();
    setTouched(true);
    if (inFlight.current || problem || (needsTarget && !target)) return;
    inFlight.current = true;
    setBusy(true);
    setError("");
    try {
      const { path, body } = buildAssignmentRequest(kind, {
        patientId: patient.patient_id,
        physicianId: kind === "assign" ? target : physician?.user_id,
        fromId: physician?.user_id,
        toId: target,
        reason,
      });
      const result = await changeAssignment(token, path, body);
      onDone(describeOutcome(result));
    } catch (failure) {
      setError(describeError(failure));
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }

  return (
    <form className="ws-form" onSubmit={submit} noValidate>
      <h4>{title} · {patient.name ?? `Patient ${patient.patient_id}`}</h4>
      {needsTarget && (
        <label htmlFor={`${id}-doctor`}>
          Doctor
          <select id={`${id}-doctor`} onChange={(e) => setTarget(e.target.value)} value={target}>
            <option value="">Choose a doctor…</option>
            {options
              .filter((d) => d.user_id !== physician?.user_id)
              .map((d) => (
                <option key={d.user_id} value={d.user_id}>{d.name ?? `Doctor ${d.user_id}`}</option>
              ))}
          </select>
          {touched && !target && <span role="alert">Choose a doctor.</span>}
        </label>
      )}
      <label htmlFor={`${id}-reason`}>
        Reason (kept in the assignment history and audit log)
        <textarea
          id={`${id}-reason`}
          maxLength={MAX_REASON}
          onChange={(e) => setReason(e.target.value)}
          rows={3}
          value={reason}
        />
        {touched && problem && <span role="alert">{problem}</span>}
      </label>
      {kind === "revoke" && (
        <div className="ws-note" role="note">
          <p>Only this doctor&apos;s link is removed. Other doctors and care-team members keep their access. This takes effect immediately and is not blocked by active requests:</p>
          <ul>
            {CONSEQUENCES.revoke.map((line) => <li key={line}>{line}</li>)}
          </ul>
        </div>
      )}
      {kind === "reassign" && (
        <div className="ws-note" role="note">
          <p>The new doctor is assigned and {physician?.name ?? "the current doctor"} is removed in one step. This takes effect immediately and is not blocked by active requests:</p>
          <ul>
            {CONSEQUENCES.reassign.map((line) => <li key={line}>{line}</li>)}
          </ul>
        </div>
      )}
      {error && <p role="alert">{error}</p>}
      <div className="ws-actions">
        <button className="ws-button" disabled={busy} type="submit">{busy ? "Saving…" : "Confirm"}</button>
        <button className="ws-button ws-button-secondary" disabled={busy} onClick={onCancel} type="button">Cancel</button>
      </div>
    </form>
  );
}

function History({ patient, token, version }) {
  const history = useRemote(() => getAssignmentHistory(token, patient.patient_id), [token, patient.patient_id, version]);
  if (history.status === "loading") return <LoadingMessage />;
  if (history.status === "error") return <ErrorMessage message={history.error} onRetry={history.reload} />;
  if (!history.data?.length) return <EmptyMessage>No assignment changes recorded yet.</EmptyMessage>;
  return (
    <div className="ws-table-wrap">
      <table className="ws-table">
        <caption className="ws-visually-hidden">Assignment history for {patient.name ?? patient.patient_id}</caption>
        <thead>
          <tr><th scope="col">When</th><th scope="col">Change</th><th scope="col">Doctor</th><th scope="col">By</th><th scope="col">Reason</th></tr>
        </thead>
        <tbody>
          {history.data.map((h) => (
            <tr key={h.history_id}>
              <td>{h.created_at ? new Date(h.created_at).toLocaleString() : "—"}</td>
              <td>{ACTION_LABELS[h.action] ?? h.action} <small>({SOURCE_LABELS[h.source] ?? h.source})</small></td>
              <td>{h.physician_name ?? "—"}</td>
              <td>{h.actor_name ?? "—"}</td>
              <td>{h.reason ?? "Automatic: appointment confirmed"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function TechnicianAssignmentsPage() {
  const { session } = useOutletContext();
  const token = session.access_token;
  const data = useRemote(() => getAssignments(token), [token]);
  const [form, setForm] = useState(null); // {kind, patientId, physician?}
  const [showHistory, setShowHistory] = useState(null);
  const [version, setVersion] = useState(0);
  const [notice, setNotice] = useState("");

  function done(message) {
    setForm(null);
    setNotice(message);
    setVersion((v) => v + 1);
    data.reload();
  }

  return (
    <>
      <PageHeader
        actions={<RefreshButton busy={data.status === "loading"} label="Refresh" onClick={data.reload} />}
        description="Appointment confirmations assign the doctor automatically. Use this page to add, move or end a doctor's access to one of your patients. Every manual change needs a reason and is recorded."
        eyebrow="CARE TEAM"
        icon="users"
        title="Patient Assignments"
      />
      {notice && <p aria-live="polite" role="status">{notice}</p>}
      <Panel eyebrow="ASSIGNMENTS" icon="records" title="Your patients and their doctors" titleId="assignments-title" tone={1}>
        {data.status === "loading" && !data.data && <LoadingMessage />}
        {data.status === "error" && <ErrorMessage message={data.error} onRetry={data.reload} />}
        {data.status === "ready" && data.data.patients.length === 0 && <EmptyMessage>No patients are assigned to you yet.</EmptyMessage>}
        {data.data?.patients.map((patient) => (
          <section aria-label={patient.name ?? `Patient ${patient.patient_id}`} key={patient.patient_id}>
            <h3>{patient.name ?? `Patient ${patient.patient_id}`}</h3>
            {patient.physicians.length === 0 ? (
              <p>No doctor assigned.</p>
            ) : (
              <ul>
                {patient.physicians.map((doctor) => (
                  <li key={doctor.user_id}>
                    {doctor.name ?? `Doctor ${doctor.user_id}`} {!doctor.is_active && <Badge tone="warning">Inactive</Badge>}{" "}
                    <button className="ws-button ws-button-secondary" onClick={() => setForm({ kind: "reassign", patientId: patient.patient_id, physician: doctor })} type="button">Reassign</button>{" "}
                    <button className="ws-button ws-button-secondary" onClick={() => setForm({ kind: "revoke", patientId: patient.patient_id, physician: doctor })} type="button">Revoke</button>
                  </li>
                ))}
              </ul>
            )}
            <button className="ws-button" onClick={() => setForm({ kind: "assign", patientId: patient.patient_id })} type="button">Assign a doctor</button>{" "}
            <button
              aria-expanded={showHistory === patient.patient_id}
              className="ws-button ws-button-secondary"
              onClick={() => setShowHistory(showHistory === patient.patient_id ? null : patient.patient_id)}
              type="button"
            >
              History
            </button>
            {form?.patientId === patient.patient_id && (
              <ChangeForm
                doctors={data.data.physicians}
                key={`${form.kind}-${form.physician?.user_id ?? "new"}`}
                kind={form.kind}
                onCancel={() => setForm(null)}
                onDone={done}
                patient={patient}
                physician={form.physician}
                token={token}
              />
            )}
            {showHistory === patient.patient_id && <History patient={patient} token={token} version={version} />}
          </section>
        ))}
      </Panel>
    </>
  );
}
