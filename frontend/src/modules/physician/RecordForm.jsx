import { useId, useRef, useState } from "react";

import { describeError, isUnconfirmed } from "../../shared/taskApi.js";
import { KIND_LABELS, buildRecordPayload, optionLabel, recordFields, recordForm, validateRecord } from "./physician.js";

/**
 * One form for every clinical record kind. `save(payload)` performs the request; the form only
 * validates, builds the body and reports the outcome. When `proposalId` is set the form is an AI
 * draft being reviewed: saving it is the Physician's authorization, and nothing is saved before that.
 */
export default function RecordForm({
  kind, mode = "create", source, proposalId = null, appointmentId = null, save, onSaved, onCancel, submitLabel,
}) {
  const baseId = useId();
  const fields = recordFields(kind, mode);
  const [form, setForm] = useState(() => recordForm(kind, mode, source));
  const [touched, setTouched] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [requestError, setRequestError] = useState("");
  const inFlight = useRef(false);
  const errors = validateRecord(kind, mode, form);
  const isDraft = Boolean(proposalId);

  async function handleSubmit(event) {
    event.preventDefault();
    if (inFlight.current) return;
    setTouched(true);
    if (Object.keys(errors).length > 0) return;
    inFlight.current = true;
    setSubmitting(true);
    setRequestError("");
    try {
      await save(buildRecordPayload(kind, mode, form, { proposalId, appointmentId }));
      await onSaved?.();
    } catch (error) {
      setRequestError(
        isUnconfirmed(error) ? `${describeError(error)} Reload the record before trying again.` : describeError(error),
      );
    } finally {
      inFlight.current = false;
      setSubmitting(false);
    }
  }

  return (
    <form aria-busy={submitting} className="ws-form ph-form" noValidate onSubmit={handleSubmit}>
      <h4 className="ws-section-title">
        {mode === "create" ? `New ${KIND_LABELS[kind].toLowerCase()}` : `Update ${KIND_LABELS[kind].toLowerCase()}`}
      </h4>
      {isDraft && (
        <p className="ws-callout ws-callout-warning" role="note">
          <strong>AI draft — not saved.</strong> Check every field and edit it as needed. Saving records it under your
          name and authorization.
        </p>
      )}
      {mode === "update" && (
        <p className="ws-form-note">Saving adds a new revision. Earlier revisions are kept and cannot be changed.</p>
      )}
      <div className="ph-form-grid">
        {fields.map((field) => {
          const fieldId = `${baseId}-${field.name}`;
          const error = touched ? errors[field.name] : "";
          const common = {
            "aria-describedby": error ? `${fieldId}-error` : undefined,
            "aria-invalid": Boolean(error),
            disabled: submitting,
            id: fieldId,
            onChange: (event) => setForm((current) => ({ ...current, [field.name]: event.target.value })),
            value: form[field.name],
          };
          return (
            <div className={`ws-field${field.wide ? " ph-wide" : ""}`} key={field.name}>
              <label htmlFor={fieldId}>{field.label}{field.required ? " (required)" : ""}</label>
              {field.type === "textarea" && <textarea {...common} maxLength={field.max} rows={4} />}
              {field.type === "text" && <input {...common} maxLength={field.max} type="text" />}
              {field.type === "date" && <input {...common} type="date" />}
              {field.type === "select" && (
                <select {...common}>
                  {field.options.map((option) => <option key={option} value={option}>{optionLabel(option)}</option>)}
                </select>
              )}
              {error && <p className="ws-field-error" id={`${fieldId}-error`} role="alert">{error}</p>}
            </div>
          );
        })}
      </div>
      {requestError && <p className="ws-callout ws-callout-error" role="alert">{requestError}</p>}
      <div className="ws-form-actions">
        <button className="ws-btn ws-btn-primary" disabled={submitting} type="submit">
          {submitting ? "Saving…" : submitLabel ?? (isDraft ? "Authorize and save" : "Save")}
        </button>
        {onCancel && (
          <button className="ws-btn ws-btn-secondary" disabled={submitting} onClick={onCancel} type="button">Cancel</button>
        )}
      </div>
    </form>
  );
}
