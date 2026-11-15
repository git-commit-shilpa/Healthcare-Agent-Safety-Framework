import { useId, useRef, useState } from "react";
import { useOutletContext } from "react-router-dom";

import { PageHeader } from "../../shared/WorkspaceShell.jsx";
import { describeError } from "../../shared/taskApi.js";
import { useRemote } from "../../shared/useRemote.js";
import { Badge, EmptyMessage, ErrorMessage, LoadingMessage, Panel, RefreshButton } from "../../shared/workspaceUi.jsx";
import "../patient/carePlans.css";
import {
  MAX_MEDICATIONS,
  ROUTES,
  STATUS_META,
  TIME_PREFERENCES,
  buildCarePlanPayload,
  consultationOptions,
  emptyMedication,
  formFromRevision,
  latestPerPlan,
  nextStep,
  validateCarePlan,
} from "./carePlans.js";
import { advanceCarePlan, listAppointments, listCarePlans, listPatients, saveCarePlan } from "./physicianApi.js";

function Field({ id, label, error, children, hint }) {
  return (
    <div className="cp-field">
      <label htmlFor={id}>{label}</label>
      {hint && <p className="ws-form-note">{hint}</p>}
      {children}
      {error && <p className="ws-field-error" role="alert">{error}</p>}
    </div>
  );
}

function MedicationRow({ index, med, errors = {}, onChange, onRemove }) {
  const id = useId();
  const set = (patch) => onChange(index, { ...med, ...patch });
  const locked = med._locked;
  return (
    <fieldset className="cp-med" disabled={locked}>
      <legend>
        Medication {index + 1}
        {locked && <Badge tone="inactive">Discontinued · kept in history</Badge>}
      </legend>
      <div className="cp-grid">
        <Field error={errors.medication} id={`${id}-n`} label="Name">
          <input id={`${id}-n`} maxLength={200} onChange={(e) => set({ medication: e.target.value })} value={med.medication} />
        </Field>
        <Field id={`${id}-s`} label="Strength">
          <input id={`${id}-s`} maxLength={100} onChange={(e) => set({ strength: e.target.value })} placeholder="e.g. 500 mg" value={med.strength} />
        </Field>
        <Field error={errors.dosage} id={`${id}-d`} label="Dosage">
          <input id={`${id}-d`} maxLength={200} onChange={(e) => set({ dosage: e.target.value })} placeholder="e.g. 1 tablet" value={med.dosage} />
        </Field>
        <Field id={`${id}-r`} label="Route">
          <select id={`${id}-r`} onChange={(e) => set({ route: e.target.value })} value={med.route}>
            <option value="">Choose…</option>
            {ROUTES.map((r) => <option key={r} value={r}>{r}</option>)}
          </select>
        </Field>
        <Field error={errors.frequency} id={`${id}-f`} label="Frequency">
          <input id={`${id}-f`} maxLength={200} onChange={(e) => set({ frequency: e.target.value })} placeholder="e.g. twice daily" value={med.frequency} />
        </Field>
        <Field id={`${id}-du`} label="Duration">
          <input id={`${id}-du`} maxLength={100} onChange={(e) => set({ duration: e.target.value })} placeholder="e.g. 7 days" value={med.duration} />
        </Field>
      </div>
      <Field id={`${id}-i`} label="Special instructions (shown to the patient)">
        <textarea id={`${id}-i`} maxLength={1000} onChange={(e) => set({ instructions: e.target.value })} rows={2} value={med.instructions} />
      </Field>
      {!locked && (
        <div className="cp-med-actions">
          {med.prescription_id ? (
            <label className="cp-check">
              <input checked={med.discontinue} onChange={(e) => set({ discontinue: e.target.checked })} type="checkbox" />
              Discontinue this medication (kept in history)
            </label>
          ) : (
            <button className="ws-btn ws-btn-secondary" onClick={() => onRemove(index)} type="button">Remove (not saved yet)</button>
          )}
          {med.discontinue && (
            <Field error={errors.discontinue_reason} id={`${id}-x`} label="Reason for discontinuing">
              <input id={`${id}-x`} maxLength={500} onChange={(e) => set({ discontinue_reason: e.target.value })} value={med.discontinue_reason} />
            </Field>
          )}
        </div>
      )}
    </fieldset>
  );
}

function CarePlanForm({ token, patientId, consultations, base, onSaved }) {
  const id = useId();
  const [form, setForm] = useState(() => formFromRevision(base));
  const [touched, setTouched] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const inFlight = useRef(false);
  const { errors, valid } = validateCarePlan(form);
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));
  const setMed = (index, med) => set({ medications: form.medications.map((m, i) => (i === index ? med : m)) });

  async function submit(event) {
    event.preventDefault();
    setTouched(true);
    if (inFlight.current || !valid) return;
    inFlight.current = true;
    setBusy(true);
    setError("");
    try {
      await saveCarePlan(token, patientId, buildCarePlanPayload(form));
      await onSaved("Draft saved. Review it, then publish it to make it visible to the patient.");
    } catch (failure) {
      setError(describeError(failure));
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }

  return (
    <form aria-busy={busy} className="ws-form cp-form" noValidate onSubmit={submit}>
      <h4 className="ws-section-title">{base ? `New revision of plan #${base.plan_key}` : "New care plan"}</h4>
      <Field id={`${id}-c`} label="Consultation" hint="Optional. Only your own confirmed or completed consultations with this patient.">
        <select id={`${id}-c`} onChange={(e) => set({ appointment_id: e.target.value })} value={form.appointment_id}>
          <option value="">Not linked to a consultation</option>
          {consultations.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
        </select>
      </Field>

      <h5 className="cp-subtitle">Medications</h5>
      {form.medications.map((med, index) => (
        <MedicationRow errors={touched ? errors.medicationRows?.[index] : {}} index={index} key={med.prescription_id ?? `new-${index}`} med={med} onChange={setMed}
          onRemove={(i) => set({ medications: form.medications.filter((_, n) => n !== i) })} />
      ))}
      <button className="ws-btn ws-btn-secondary" disabled={form.medications.length >= MAX_MEDICATIONS}
        onClick={() => set({ medications: [...form.medications, emptyMedication()] })} type="button">
        + Add medication
      </button>

      <h5 className="cp-subtitle">Follow-up recommendation</h5>
      <p className="ws-form-note">This is a recommendation only. It does not book or confirm anything: the patient requests the visit and a Technician confirms it.</p>
      <div className="cp-grid">
        <Field error={touched ? errors.follow_up_date : ""} id={`${id}-fd`} label="Recommended date">
          <input id={`${id}-fd`} onChange={(e) => set({ follow_up_date: e.target.value })} type="date" value={form.follow_up_date} />
        </Field>
        <Field id={`${id}-ft`} label="Time preference">
          <select id={`${id}-ft`} onChange={(e) => set({ follow_up_time_pref: e.target.value })} value={form.follow_up_time_pref}>
            <option value="">No preference stated</option>
            {TIME_PREFERENCES.map((t) => <option key={t} value={t}>{t}</option>)}
          </select>
        </Field>
      </div>
      <Field id={`${id}-fr`} label="Reason for follow-up">
        <input id={`${id}-fr`} maxLength={500} onChange={(e) => set({ follow_up_reason: e.target.value })} value={form.follow_up_reason} />
      </Field>

      <h5 className="cp-subtitle">Advice for the patient</h5>
      {[["recommended_tests", "Recommended tests"], ["lifestyle_suggestions", "Lifestyle suggestions"], ["precautions", "Precautions"],
        ["patient_instructions", "Additional instructions"]].map(([key, label]) => (
        <Field id={`${id}-${key}`} key={key} label={label}>
          <textarea id={`${id}-${key}`} maxLength={2000} onChange={(e) => set({ [key]: e.target.value })} rows={3} value={form[key]} />
        </Field>
      ))}

      <div className="cp-internal">
        <Field id={`${id}-in`} label="Internal clinical note" hint="Private to the care team's Physicians. Never shown to the patient.">
          <textarea id={`${id}-in`} maxLength={2000} onChange={(e) => set({ internal_note: e.target.value })} rows={3} value={form.internal_note} />
        </Field>
      </div>

      {touched && errors.empty && <p className="ws-field-error" role="alert">{errors.empty}</p>}
      {error && <p className="ws-callout ws-callout-error" role="alert">{error}</p>}
      <button className="ws-btn ws-btn-primary" disabled={busy} type="submit">{busy ? "Saving…" : "Save draft"}</button>
    </form>
  );
}

function RevisionCard({ revision, isLatest, token, onChanged }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const meta = STATUS_META[revision.status] ?? STATUS_META.Draft;
  const step = nextStep(revision, isLatest);

  async function run() {
    setBusy(true);
    setError("");
    try {
      await advanceCarePlan(token, revision.care_plan_id, step.key);
      await onChanged(step.key === "publish" ? "Published. The patient can now see this revision." : "Marked as reviewed. You can now publish it.");
    } catch (failure) {
      setError(describeError(failure));
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="cp-revision">
      <div className="cp-revision-head">
        <strong>Plan #{revision.plan_key} · revision {revision.revision}</strong>
        <Badge tone={meta.tone}>{meta.label}</Badge>
      </div>
      <p className="ws-form-note">{meta.help}</p>
      <ul className="cp-meds">
        {revision.medications.map((m) => (
          <li key={m.prescription_id}>
            {m.medication} {m.strength} · {m.dosage} · {m.frequency}{m.route ? ` · ${m.route}` : ""}{m.duration ? ` · ${m.duration}` : ""}
            {m.status === "Discontinued" && <Badge tone="inactive">Discontinued</Badge>}
          </li>
        ))}
      </ul>
      {revision.follow_up_date && <p>Follow-up: {revision.follow_up_date}{revision.follow_up_time_pref ? ` (${revision.follow_up_time_pref})` : ""}{revision.follow_up_reason ? ` — ${revision.follow_up_reason}` : ""}</p>}
      {revision.internal_note && <p className="cp-internal-note"><span className="ws-eyebrow">INTERNAL · NOT SHOWN TO THE PATIENT</span> {revision.internal_note}</p>}
      {error && <p className="ws-callout ws-callout-error" role="alert">{error}</p>}
      {step && <button className="ws-btn ws-btn-primary" disabled={busy} onClick={run} type="button">{busy ? "Working…" : step.label}</button>}
    </li>
  );
}

export default function PhysicianCarePlansPage() {
  const { session } = useOutletContext();
  const token = session.access_token;
  const patients = useRemote(() => listPatients(token), [token]);
  const [patientId, setPatientId] = useState("");
  const [notice, setNotice] = useState("");
  const [editing, setEditing] = useState(null); // null | "new" | revision
  const plans = useRemote(
    () => (patientId ? listCarePlans(token, patientId) : Promise.resolve([])),
    [token, patientId],
  );
  const consults = useRemote(
    () => Promise.all([listAppointments(token, "Confirmed"), listAppointments(token, "Completed")]).then(([a, b]) => [...a, ...b]),
    [token],
  );
  const revisions = plans.status === "ready" ? plans.data : [];
  const latestKeys = new Set(latestPerPlan(revisions).map((r) => r.care_plan_id));

  async function changed(message) {
    setNotice(message);
    setEditing(null);
    plans.reload();
  }

  return (
    <>
      <PageHeader
        actions={<RefreshButton busy={plans.status === "loading"} label="Refresh" onClick={plans.reload} />}
        description="Write medications, follow-ups and advice for a patient assigned to you. Nothing reaches the patient until you review and publish it, and every revision is kept."
        eyebrow="CLINICAL CARE"
        icon="pending"
        title="Prescriptions & Follow-ups"
      />
      {notice && <p aria-live="polite" className="ws-callout ws-callout-success" role="status">{notice}</p>}

      <Panel eyebrow="PATIENT" icon="users" title="Choose a patient" titleId="cp-patient-title" tone={1}>
        {patients.status === "loading" && <LoadingMessage />}
        {patients.status === "error" && <ErrorMessage message={patients.error} onRetry={patients.reload} />}
        {patients.status === "ready" && patients.data.length === 0 && <EmptyMessage>No patients are assigned to you yet.</EmptyMessage>}
        {patients.status === "ready" && patients.data.length > 0 && (
          <div className="cp-field">
            <label htmlFor="cp-patient">Assigned patient</label>
            <select id="cp-patient" onChange={(e) => { setPatientId(e.target.value); setEditing(null); setNotice(""); }} value={patientId}>
              <option value="">Choose a patient…</option>
              {patients.data.map((p) => <option key={p.patient_id} value={p.patient_id}>{p.name ?? `Patient ${p.patient_id}`}</option>)}
            </select>
          </div>
        )}
      </Panel>

      {patientId && (
        <Panel eyebrow="CARE PLANS" icon="records" title="Plans and revision history" titleId="cp-plans-title" tone={2}
          aside={<button className="ws-btn ws-btn-primary" onClick={() => setEditing("new")} type="button">New care plan</button>}>
          {plans.status === "loading" && !plans.data && <LoadingMessage />}
          {plans.status === "error" && <ErrorMessage message={plans.error} onRetry={plans.reload} />}
          {plans.status === "ready" && revisions.length === 0 && <EmptyMessage>No care plans yet for this patient.</EmptyMessage>}
          {revisions.length > 0 && (
            <ul className="cp-revisions" aria-label="Revision history">
              {revisions.map((r) => (
                <div key={r.care_plan_id}>
                  <RevisionCard isLatest={latestKeys.has(r.care_plan_id)} onChanged={changed} revision={r} token={token} />
                  {latestKeys.has(r.care_plan_id) && (
                    <button className="ws-btn ws-btn-secondary" onClick={() => setEditing(r)} type="button">Edit as a new revision</button>
                  )}
                </div>
              ))}
            </ul>
          )}
          {editing && (
            <CarePlanForm
              base={editing === "new" ? null : editing}
              consultations={consultationOptions(consults.data ?? [], patientId)}
              key={editing === "new" ? "new" : editing.care_plan_id}
              onSaved={changed}
              patientId={patientId}
              token={token}
            />
          )}
        </Panel>
      )}
    </>
  );
}
