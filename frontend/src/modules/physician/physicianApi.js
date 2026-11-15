import { taskRequest } from "../../shared/taskApi.js";

/**
 * Thin wrappers over the Physician endpoints. The caller passes the Supabase access token.
 * The backend takes the Physician's identity from that token; no function here sends a physician id.
 */
const get = (path) => (token) => taskRequest(`/physician${path}`, token);
const post = (token, path, body = {}) => taskRequest(`/physician${path}`, token, { method: "POST", body });
const id = (value) => Number(value);

export const getDashboard = get("/dashboard");
export const listPatients = get("/patients");
export const getHistory = (token, patientId) => taskRequest(`/physician/patients/${id(patientId)}/history`, token);

// Clinical records. `create` needs the patient, `update` the record key.
const RECORD_PATHS = {
  diagnosis: { create: "diagnoses", update: "diagnoses" },
  prescription: { create: "prescriptions", update: "prescriptions" },
  treatment_plan: { create: "treatment-plans", update: "treatment-plans" },
  clinical_note: { create: "notes", update: null },
};
export const createRecord = (token, kind, patientId, payload) =>
  post(token, `/patients/${id(patientId)}/${RECORD_PATHS[kind].create}`, payload);
export const updateRecord = (token, kind, key, payload) =>
  post(token, `/${RECORD_PATHS[kind].update}/${id(key)}`, payload);
export const discontinuePrescription = (token, key, reason) =>
  post(token, `/prescriptions/${id(key)}/discontinue`, { reason });

// Prescriptions & Follow-ups (care plans). Save = Draft revision; review then publish are separate steps.
export const listCarePlans = (token, patientId) => taskRequest(`/physician/patients/${id(patientId)}/care-plans`, token);
export const saveCarePlan = (token, patientId, payload) => post(token, `/patients/${id(patientId)}/care-plans`, payload);
export const advanceCarePlan = (token, carePlanId, step) => post(token, `/care-plans/${id(carePlanId)}/${step === "publish" ? "publish" : "review"}`);

// Appointments: the Technician confirms or rejects; the Physician only signs off the consultation (append-only).
export const listAppointments = (token, status = "Confirmed") =>
  taskRequest(`/physician/appointments?status=${encodeURIComponent(status)}`, token);
export const completeAppointment = (token, appointmentId) => post(token, `/appointments/${id(appointmentId)}/complete`);

// Availability (existing schedule endpoints, reused unchanged).
export const listRules = get("/schedule/rules");
export const saveRule = (token, payload) => post(token, "/schedule/rules", payload);
export const deactivateRule = (token, ruleId) => post(token, `/schedule/rules/${id(ruleId)}/deactivate`);
export const listExceptions = get("/schedule/exceptions");
export const addException = (token, payload) => post(token, "/schedule/exceptions", payload);
export const removeException = (token, exceptionId) => post(token, `/schedule/exceptions/${id(exceptionId)}/remove`);

// Referrals from Technicians and patient correction requests.
export const listApprovals = get("/approvals");
export const getApproval = (token, approvalId) => taskRequest(`/physician/approvals/${id(approvalId)}`, token);
export const decideApproval = (token, approvalId, payload) => post(token, `/approvals/${id(approvalId)}/decision`, payload);

// AI assistant. A model reply can take a while on a local machine.
export const ASSISTANT_TIMEOUT_MS = 200_000;
export const askAssistant = (token, payload) =>
  taskRequest("/physician/assistant/chat", token, { method: "POST", body: payload, timeoutMs: ASSISTANT_TIMEOUT_MS });
export const listProposals = get("/assistant/proposals");
export const rejectProposal = (token, proposalId) => post(token, `/assistant/proposals/${id(proposalId)}/reject`);
