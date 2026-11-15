import { useState } from "react";

import { describeError } from "../../shared/taskApi.js";
import { useRemote } from "../../shared/useRemote.js";
import { Badge, EmptyMessage, ErrorMessage, LoadingMessage } from "../../shared/workspaceUi.jsx";
import RecordForm from "./RecordForm.jsx";
import {
  KIND_LABELS,
  formatDateTime,
  optionLabel,
  recordActions,
  statusTone,
  validateDiscontinue,
} from "./physician.js";
import { createRecord, discontinuePrescription, getHistory, updateRecord } from "./physicianApi.js";

const TABS = [
  { id: "summary", label: "Summary" },
  { id: "diagnosis", label: "Diagnoses", list: "diagnoses", key: "diagnosis_key" },
  { id: "prescription", label: "Prescriptions", list: "prescriptions", key: "prescription_key" },
  { id: "treatment_plan", label: "Treatment plans", list: "treatment_plans", key: "plan_key" },
  { id: "clinical_note", label: "Notes", list: "notes", key: "note_id" },
];

const TITLES = {
  diagnosis: (r) => r.condition_text,
  prescription: (r) => `${r.medication} · ${r.dosage} · ${r.frequency}`,
  treatment_plan: (r) => r.title,
  clinical_note: (r) => optionLabel(r.note_type),
};
const BODIES = {
  diagnosis: (r) => [r.icd_code && `ICD: ${r.icd_code}`, r.note],
  prescription: (r) => [
    r.instructions,
    [r.start_date && `From ${r.start_date}`, r.end_date && `until ${r.end_date}`].filter(Boolean).join(" "),
    r.discontinue_reason && `Discontinued: ${r.discontinue_reason}`,
  ],
  treatment_plan: (r) => [r.goals && `Goals: ${r.goals}`, r.plan_text, r.review_date && `Review on ${r.review_date}`],
  clinical_note: (r) => [r.body],
};

function Meta({ record }) {
  const parts = [
    record.revisions > 1 ? `Revision ${record.revision} of ${record.revisions}` : null,
    record.recorded_by_me ? "Recorded by you" : "Recorded by another physician",
    record.from_ai_draft ? "From an AI draft you authorized" : null,
    formatDateTime(record.created_at),
  ].filter(Boolean);
  return <p className="ph-meta">{parts.join(" · ")}</p>;
}

function DiscontinueForm({ onCancel, onSubmit }) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function handleSubmit(event) {
    event.preventDefault();
    const problem = validateDiscontinue(reason);
    if (problem) return setError(problem);
    setBusy(true);
    setError("");
    try {
      await onSubmit(reason.trim());
    } catch (requestError) {
      setError(describeError(requestError));
      setBusy(false);
    }
    return undefined;
  }

  return (
    <form className="ws-form ph-form" noValidate onSubmit={handleSubmit}>
      <div className="ws-field">
        <label htmlFor="ph-discontinue-reason">Reason for discontinuing (required)</label>
        <textarea disabled={busy} id="ph-discontinue-reason" maxLength={500} onChange={(e) => setReason(e.target.value)} rows={2} value={reason} />
        {error && <p className="ws-field-error" role="alert">{error}</p>}
      </div>
      <div className="ws-form-actions">
        <button className="ws-btn ws-btn-danger" disabled={busy} type="submit">{busy ? "Saving…" : "Discontinue prescription"}</button>
        <button className="ws-btn ws-btn-secondary" disabled={busy} onClick={onCancel} type="button">Cancel</button>
      </div>
    </form>
  );
}

/** Presentational: renders a loaded history. Kept separate from the fetching wrapper so it can be tested. */
export function PatientRecordView({ history, token, onChanged, initialTab = "summary", appointmentId = null }) {
  const [tab, setTab] = useState(initialTab);
  const [open, setOpen] = useState(appointmentId && initialTab === "clinical_note" ? { mode: "create" } : null);
  const [notice, setNotice] = useState("");
  const { patient } = history;
  const current = TABS.find((item) => item.id === tab) ?? TABS[0];
  const records = current.list ? history[current.list] : [];

  function selectTab(id) {
    setTab(id);
    setOpen(null);
    setNotice("");
  }

  async function done(message) {
    setOpen(null);
    setNotice(message);
    await onChanged?.();
  }

  return (
    <div>
      <dl className="ph-facts">
        <div><dt>Patient</dt><dd>{patient.name ?? `Patient ${patient.patient_id}`}</dd></div>
        <div><dt>Age</dt><dd>{patient.age ?? "Not recorded"}</dd></div>
        <div><dt>Recorded condition</dt><dd>{patient.medical_condition ?? "Not recorded"}</dd></div>
        <div><dt>Recorded treatment</dt><dd>{patient.treatment ?? "Not recorded"}</dd></div>
      </dl>

      <div aria-label="Patient record sections" className="ph-tabs" role="tablist">
        {TABS.map((item) => (
          <button
            aria-selected={tab === item.id}
            className={`ph-tab${tab === item.id ? " is-active" : ""}`}
            key={item.id}
            onClick={() => selectTab(item.id)}
            role="tab"
            type="button"
          >
            {item.label}{item.list ? ` (${history[item.list].length})` : ""}
          </button>
        ))}
      </div>

      {notice && <p className="ws-callout ws-callout-success" role="status">{notice}</p>}

      {tab === "summary" && (
        <div role="tabpanel">
          <h3 className="ws-section-title">Appointments with you</h3>
          {history.appointments.length === 0 && <EmptyMessage>No appointments with you are recorded for this patient.</EmptyMessage>}
          {history.appointments.length > 0 && (
            <ul className="ph-records">
              {history.appointments.map((appointment) => (
                <li className="ph-record" key={appointment.appointment_id}>
                  <div className="ph-record-top">
                    <h4>{appointment.local_label}</h4>
                    <Badge tone={statusTone(appointment.status)}>{appointment.status}</Badge>
                  </div>
                </li>
              ))}
            </ul>
          )}
          <p className="ws-form-note">
            Diagnoses, prescriptions, treatment plans and notes are kept as revisions: nothing is overwritten or deleted.
          </p>
        </div>
      )}

      {current.list && (
        <div role="tabpanel">
          <div className="ph-section-head">
            <h3 className="ws-section-title">{current.label}</h3>
            {!open && (
              <button className="ws-btn ws-btn-primary ws-btn-small" onClick={() => setOpen({ mode: "create" })} type="button">
                Add {KIND_LABELS[tab].toLowerCase()}
              </button>
            )}
          </div>

          {open?.mode === "create" && (
            <RecordForm
              appointmentId={tab === "clinical_note" ? appointmentId : null}
              kind={tab}
              onCancel={() => setOpen(null)}
              onSaved={() => done(`${KIND_LABELS[tab]} saved.`)}
              save={(payload) => createRecord(token, tab, patient.patient_id, payload)}
              source={tab === "clinical_note" && appointmentId ? { note_type: "consultation_observation" } : undefined}
            />
          )}
          {open?.mode === "update" && (
            <RecordForm
              kind={tab}
              mode="update"
              onCancel={() => setOpen(null)}
              onSaved={() => done(`${KIND_LABELS[tab]} updated.`)}
              save={(payload) => updateRecord(token, tab, open.record[current.key], payload)}
              source={open.record}
            />
          )}
          {open?.mode === "discontinue" && (
            <DiscontinueForm
              onCancel={() => setOpen(null)}
              onSubmit={async (reason) => {
                await discontinuePrescription(token, open.record.prescription_key, reason);
                await done("Prescription discontinued.");
              }}
            />
          )}

          {records.length === 0 && <EmptyMessage>Nothing recorded yet.</EmptyMessage>}
          {records.length > 0 && (
            <ul className="ph-records">
              {records.map((record) => {
                const actions = recordActions(tab, record);
                const closed = record.status && !["Active"].includes(record.status);
                return (
                  <li className={`ph-record${closed ? " is-closed" : ""}`} key={record[current.key]}>
                    <div className="ph-record-top">
                      <h4>{TITLES[tab](record)}</h4>
                      {record.status && <Badge tone={statusTone(record.status)}>{record.status}</Badge>}
                    </div>
                    {BODIES[tab](record).filter(Boolean).map((line) => <p key={line}>{line}</p>)}
                    <Meta record={record} />
                    {(actions.edit || actions.discontinue) && !open && (
                      <div className="ph-actions">
                        {actions.edit && (
                          <button className="ws-btn ws-btn-secondary ws-btn-small" onClick={() => setOpen({ mode: "update", record })} type="button">
                            Update
                          </button>
                        )}
                        {actions.discontinue && (
                          <button className="ws-btn ws-btn-danger ws-btn-small" onClick={() => setOpen({ mode: "discontinue", record })} type="button">
                            Discontinue
                          </button>
                        )}
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

export default function PatientRecord({ patientId, token, initialTab, appointmentId }) {
  const history = useRemote(() => getHistory(token, patientId), [token, patientId]);
  if (history.status === "loading" && !history.data) return <LoadingMessage />;
  if (history.status === "unavailable") return <EmptyMessage>The Physician workspace is not switched on for this environment yet.</EmptyMessage>;
  if (history.status === "error") return <ErrorMessage message={history.error} onRetry={history.reload} />;
  return (
    <PatientRecordView
      appointmentId={appointmentId}
      history={history.data}
      initialTab={initialTab}
      onChanged={history.reload}
      token={token}
    />
  );
}
