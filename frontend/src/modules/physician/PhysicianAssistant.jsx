import { useRef, useState } from "react";
import { useOutletContext } from "react-router-dom";

import { PageHeader } from "../../shared/WorkspaceShell.jsx";
import { describeError } from "../../shared/taskApi.js";
import { useRemote } from "../../shared/useRemote.js";
import { Badge, EmptyMessage, ErrorMessage, LoadingMessage, Panel } from "../../shared/workspaceUi.jsx";
import RecordForm from "./RecordForm.jsx";
import { KIND_LABELS, MAX_ASSISTANT_MESSAGE, buildAssistantPayload, decisionMeta, draftRows } from "./physician.js";
import { askAssistant, createRecord, listPatients, listProposals, rejectProposal } from "./physicianApi.js";

/** One exchange: the Physician's message, the reply and the guardrail decision behind it. */
export function AssistantTurn({ turn }) {
  const meta = decisionMeta(turn.response.decision);
  return (
    <li className="ph-turn">
      <p className="ph-bubble ph-bubble-me">{turn.message}</p>
      <p className="ph-bubble ph-bubble-ai">{turn.response.reply}</p>
      <p className="ph-decision">
        <Badge tone={meta.tone}>{meta.label}</Badge>
        <span>{turn.response.explanation}</span>
        {turn.response.data_access === "assigned_patient_record" && <span>· Read the selected patient&apos;s record.</span>}
      </p>
    </li>
  );
}

/** An AI draft. It is not a record: the only ways out are the Physician's own save, or discard. */
export function DraftCard({ proposal, token, onResolved }) {
  const [reviewing, setReviewing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function discard() {
    setBusy(true);
    setError("");
    try {
      await rejectProposal(token, proposal.proposal_id);
      await onResolved("Draft discarded. Nothing was saved.");
    } catch (requestError) {
      setError(describeError(requestError));
      setBusy(false);
    }
  }

  return (
    <li className="ph-draft">
      <span className="ph-draft-tag">AI draft · not saved</span>
      <strong>
        {KIND_LABELS[proposal.kind]} for {proposal.patient_name ?? `patient ${proposal.patient_id}`}
      </strong>
      {!reviewing && (
        <>
          <dl>
            {draftRows(proposal.kind, proposal.draft).map((row) => (
              <div key={row.label}><dt>{row.label}</dt><dd>{row.value}</dd></div>
            ))}
          </dl>
          {error && <p className="ws-callout ws-callout-error" role="alert">{error}</p>}
          <div className="ph-actions">
            <button className="ws-btn ws-btn-primary ws-btn-small" disabled={busy} onClick={() => setReviewing(true)} type="button">
              Review and edit
            </button>
            <button className="ws-btn ws-btn-secondary ws-btn-small" disabled={busy} onClick={discard} type="button">
              {busy ? "Discarding…" : "Discard"}
            </button>
          </div>
        </>
      )}
      {reviewing && (
        <RecordForm
          kind={proposal.kind}
          onCancel={() => setReviewing(false)}
          onSaved={() => onResolved(`${KIND_LABELS[proposal.kind]} saved under your authorization.`)}
          proposalId={proposal.proposal_id}
          save={(payload) => createRecord(token, proposal.kind, proposal.patient_id, payload)}
          source={proposal.draft}
        />
      )}
    </li>
  );
}

export default function PhysicianAssistantPage() {
  const { session } = useOutletContext();
  const token = session.access_token;
  const patients = useRemote(() => listPatients(token), [token]);
  const proposals = useRemote(() => listProposals(token), [token]);
  const [patientId, setPatientId] = useState("");
  const [message, setMessage] = useState("");
  const [turns, setTurns] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const inFlight = useRef(false);

  async function handleSubmit(event) {
    event.preventDefault();
    const text = message.trim();
    if (!text || inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const response = await askAssistant(token, buildAssistantPayload(text, patientId));
      setTurns((current) => [...current, { id: current.length + 1, message: text, response }]);
      setMessage("");
      if (response.proposal) proposals.reload();
    } catch (requestError) {
      setError(describeError(requestError));
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader
        description="Decision support only. The assistant can explain, summarise and draft. It cannot save, prescribe, approve or decide: every clinical record needs your own authorization."
        eyebrow="CLINICAL CARE"
        icon="assistant"
        title="AI Assistant"
      />

      <Panel eyebrow="DRAFTS AWAITING YOUR AUTHORIZATION" icon="escalate" subtitle="Nothing below is part of any patient's record." title="AI drafts" titleId="ph-drafts-title" tone={2}>
        {notice && <p className="ws-callout ws-callout-success" role="status">{notice}</p>}
        {proposals.status === "loading" && <LoadingMessage />}
        {proposals.status === "unavailable" && <EmptyMessage>The Physician workspace is not switched on for this environment yet.</EmptyMessage>}
        {proposals.status === "error" && <ErrorMessage message={proposals.error} onRetry={proposals.reload} />}
        {proposals.status === "ready" && proposals.data.length === 0 && <EmptyMessage>No drafts are waiting.</EmptyMessage>}
        {proposals.status === "ready" && proposals.data.length > 0 && (
          <ul className="ph-records">
            {proposals.data.map((proposal) => (
              <DraftCard
                key={proposal.proposal_id}
                onResolved={(text) => { setNotice(text); proposals.reload(); }}
                proposal={proposal}
                token={token}
              />
            ))}
          </ul>
        )}
      </Panel>

      <Panel eyebrow="ASK" icon="assistant" subtitle="Each request is checked by the guardrails and logged without its text." title="Conversation" titleId="ph-chat-title" tone={1}>
        {turns.length === 0 && (
          <EmptyMessage>
            Try: “What are common causes of microcytic anaemia?”, “Summarise this patient&apos;s history.” or “Draft a
            consultation note: …”.
          </EmptyMessage>
        )}
        {turns.length > 0 && <ul className="ph-chat">{turns.map((turn) => <AssistantTurn key={turn.id} turn={turn} />)}</ul>}

        <form aria-busy={busy} className="ws-form" noValidate onSubmit={handleSubmit}>
          <div className="ws-field">
            <label htmlFor="ph-ai-patient">Patient (needed for summaries and drafts)</label>
            <select disabled={busy || patients.status !== "ready"} id="ph-ai-patient" onChange={(event) => setPatientId(event.target.value)} value={patientId}>
              <option value="">No patient selected</option>
              {(patients.data ?? []).map((patient) => (
                <option key={patient.patient_id} value={patient.patient_id}>{patient.name ?? `Patient ${patient.patient_id}`}</option>
              ))}
            </select>
            <p className="ws-form-note">
              Only your assigned patients are listed. When one is selected, their clinical details (never their name or
              identifiers) are sent to the local model for that request.
            </p>
          </div>
          <div className="ws-field">
            <label htmlFor="ph-ai-message">Your request</label>
            <textarea disabled={busy} id="ph-ai-message" maxLength={MAX_ASSISTANT_MESSAGE} onChange={(event) => setMessage(event.target.value)} rows={3} value={message} />
            <div className="ws-field-meta"><span>{message.length}/{MAX_ASSISTANT_MESSAGE}</span></div>
          </div>
          {error && <p className="ws-callout ws-callout-error" role="alert">{error}</p>}
          <div className="ws-form-actions">
            <button className="ws-btn ws-btn-primary" disabled={busy || !message.trim()} type="submit">{busy ? "Checking and generating…" : "Ask"}</button>
          </div>
        </form>
      </Panel>
    </>
  );
}
