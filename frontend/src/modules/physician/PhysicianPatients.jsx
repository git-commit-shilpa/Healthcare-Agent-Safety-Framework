import { useOutletContext, useSearchParams } from "react-router-dom";

import { PageHeader } from "../../shared/WorkspaceShell.jsx";
import { useRemote } from "../../shared/useRemote.js";
import { EmptyMessage, ErrorMessage, LoadingMessage, Panel, RefreshButton } from "../../shared/workspaceUi.jsx";
import PatientRecord from "./PatientRecord.jsx";
import { listPatients } from "./physicianApi.js";

export default function PhysicianPatientsPage() {
  const { session } = useOutletContext();
  const token = session.access_token;
  const patients = useRemote(() => listPatients(token), [token]);
  const [params, setParams] = useSearchParams();
  const selectedId = Number(params.get("patient")) || null;
  const appointmentId = Number(params.get("appointment")) || null;
  const selected = patients.status === "ready" ? patients.data.find((p) => p.patient_id === selectedId) : null;

  return (
    <>
      <PageHeader
        actions={<RefreshButton busy={patients.status === "loading"} label="Refresh" onClick={patients.reload} />}
        description="Only patients assigned to you are shown. Opening a record is logged."
        eyebrow="CLINICAL CARE"
        icon="users"
        title="My Patients"
      />

      <div className="ph-layout">
        <Panel eyebrow="ASSIGNED TO YOU" icon="users" title="Patients" titleId="ph-patients-title" tone={1}>
          {patients.status === "loading" && <LoadingMessage />}
          {patients.status === "unavailable" && <EmptyMessage>The Physician workspace is not switched on for this environment yet.</EmptyMessage>}
          {patients.status === "error" && <ErrorMessage message={patients.error} onRetry={patients.reload} />}
          {patients.status === "ready" && patients.data.length === 0 && <EmptyMessage>No patients are assigned to you yet.</EmptyMessage>}
          {patients.status === "ready" && patients.data.length > 0 && (
            <ul className="ph-list">
              {patients.data.map((patient) => (
                <li key={patient.patient_id}>
                  <button
                    aria-pressed={patient.patient_id === selectedId}
                    className={`ph-item${patient.patient_id === selectedId ? " is-selected" : ""}`}
                    onClick={() => setParams({ patient: String(patient.patient_id) })}
                    type="button"
                  >
                    <strong>{patient.name ?? `Patient ${patient.patient_id}`}</strong>
                    <span className="ph-meta">
                      {patient.age ?? "Age not recorded"}{patient.medical_condition ? ` · ${patient.medical_condition}` : ""}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Panel>

        <Panel
          eyebrow="MEDICAL RECORD"
          icon="records"
          subtitle="History, diagnoses, prescriptions, treatment plans and notes."
          title={selected ? selected.name ?? `Patient ${selected.patient_id}` : "Patient record"}
          titleId="ph-record-title"
          tone={4}
        >
          {!selected && <EmptyMessage>Select a patient to open their record.</EmptyMessage>}
          {selected && (
            <PatientRecord
              appointmentId={appointmentId}
              initialTab={appointmentId ? "clinical_note" : "summary"}
              key={`${selected.patient_id}-${appointmentId ?? ""}`}
              patientId={selected.patient_id}
              token={token}
            />
          )}
        </Panel>
      </div>
    </>
  );
}
