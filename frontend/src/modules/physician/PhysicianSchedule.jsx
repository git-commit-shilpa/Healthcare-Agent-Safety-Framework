import { useState } from "react";
import { useOutletContext } from "react-router-dom";

import { PageHeader } from "../../shared/WorkspaceShell.jsx";
import { describeError } from "../../shared/taskApi.js";
import { useRemote } from "../../shared/useRemote.js";
import { Badge, EmptyMessage, ErrorMessage, LoadingMessage, Panel } from "../../shared/workspaceUi.jsx";
import {
  EMPTY_EXCEPTION,
  EMPTY_RULE,
  WEEKDAYS,
  buildExceptionPayload,
  buildRulePayload,
  formatDateTime,
  validateException,
  validateRule,
} from "./physician.js";
import { addException, deactivateRule, listExceptions, listRules, removeException, saveRule } from "./physicianApi.js";

const browserZone = () => {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
};

function Field({ id, label, error, children }) {
  return (
    <div className="ws-field">
      <label htmlFor={id}>{label}</label>
      {children}
      {error && <p className="ws-field-error" role="alert">{error}</p>}
    </div>
  );
}

/** A small form: validates, builds the body, runs `submit`, then calls `onDone`. */
function useSubmit(validate, build, submit, onDone, empty) {
  const [form, setForm] = useState(empty);
  const [touched, setTouched] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const errors = validate(form);
  const set = (name) => (event) => setForm((current) => ({ ...current, [name]: event.target.value }));

  async function handleSubmit(event) {
    event.preventDefault();
    setTouched(true);
    if (busy || Object.keys(errors).length > 0) return;
    setBusy(true);
    setError("");
    try {
      await submit(build(form));
      setForm(empty);
      setTouched(false);
      onDone();
    } catch (requestError) {
      setError(describeError(requestError));
    } finally {
      setBusy(false);
    }
  }
  return { form, set, busy, error, errors: touched ? errors : {}, handleSubmit };
}

function ListState({ remote, empty, children }) {
  if (remote.status === "loading") return <LoadingMessage />;
  if (remote.status === "unavailable") return <EmptyMessage>Scheduling is not switched on for this environment yet.</EmptyMessage>;
  if (remote.status === "error") return <ErrorMessage message={remote.error} onRetry={remote.reload} />;
  if (remote.data.length === 0) return <EmptyMessage>{empty}</EmptyMessage>;
  return children;
}

export default function PhysicianSchedulePage() {
  const { session } = useOutletContext();
  const token = session.access_token;
  const rules = useRemote(() => listRules(token), [token]);
  const exceptions = useRemote(() => listExceptions(token), [token]);
  const [actionError, setActionError] = useState("");
  const rule = useSubmit(validateRule, buildRulePayload, (body) => saveRule(token, body), rules.reload, { ...EMPTY_RULE, timezone: browserZone() });
  const exception = useSubmit(validateException, buildExceptionPayload, (body) => addException(token, body), exceptions.reload, EMPTY_EXCEPTION);

  async function run(action, reload) {
    setActionError("");
    try {
      await action();
    } catch (error) {
      setActionError(describeError(error));
    }
    reload();
  }

  return (
    <>
      <PageHeader
        description="When patients can request an appointment with you. Changing your schedule never cancels an appointment that is already confirmed."
        eyebrow="CLINICAL CARE"
        icon="calendar"
        title="Schedule"
      />
      {actionError && <p className="ws-callout ws-callout-error" role="alert">{actionError}</p>}

      <Panel eyebrow="WEEKLY AVAILABILITY" icon="calendar" subtitle="Recurring working windows, in your local time." title="Working hours" titleId="ph-rules-title" tone={1}>
        <ListState empty="You have no working hours yet, so patients cannot book you." remote={rules}>
          <ul className="ph-records">
            {(rules.data ?? []).map((item) => (
              <li className={`ph-record${item.is_active ? "" : " is-closed"}`} key={item.rule_id}>
                <div className="ph-record-top">
                  <h4>{WEEKDAYS[item.weekday]} · {item.start_time}–{item.end_time}</h4>
                  <Badge tone={item.is_active ? "active" : "inactive"}>{item.is_active ? "Active" : "Stopped"}</Badge>
                </div>
                <p className="ph-meta">{item.slot_minutes}-minute appointments · {item.timezone}</p>
                {item.is_active && (
                  <div className="ph-actions">
                    <button className="ws-btn ws-btn-secondary ws-btn-small" onClick={() => run(() => deactivateRule(token, item.rule_id), rules.reload)} type="button">
                      Stop using this window
                    </button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        </ListState>

        <form aria-busy={rule.busy} className="ws-form ph-form" noValidate onSubmit={rule.handleSubmit}>
          <h4 className="ws-section-title">Add working hours</h4>
          <div className="ph-form-grid">
            <Field id="ph-rule-day" label="Day">
              <select id="ph-rule-day" onChange={rule.set("weekday")} value={rule.form.weekday}>
                {WEEKDAYS.map((day, index) => <option key={day} value={index}>{day}</option>)}
              </select>
            </Field>
            <Field error={rule.errors.start_time} id="ph-rule-start" label="From">
              <input id="ph-rule-start" onChange={rule.set("start_time")} type="time" value={rule.form.start_time} />
            </Field>
            <Field error={rule.errors.end_time} id="ph-rule-end" label="Until">
              <input id="ph-rule-end" onChange={rule.set("end_time")} type="time" value={rule.form.end_time} />
            </Field>
            <Field error={rule.errors.slot_minutes} id="ph-rule-slot" label="Appointment length (minutes)">
              <input id="ph-rule-slot" max={120} min={10} onChange={rule.set("slot_minutes")} type="number" value={rule.form.slot_minutes} />
            </Field>
            <Field error={rule.errors.timezone} id="ph-rule-zone" label="Time zone">
              <input id="ph-rule-zone" maxLength={64} onChange={rule.set("timezone")} type="text" value={rule.form.timezone} />
            </Field>
          </div>
          {rule.error && <p className="ws-callout ws-callout-error" role="alert">{rule.error}</p>}
          <div className="ws-form-actions">
            <button className="ws-btn ws-btn-primary" disabled={rule.busy} type="submit">{rule.busy ? "Saving…" : "Add working hours"}</button>
          </div>
        </form>
      </Panel>

      <Panel eyebrow="SCHEDULE EXCEPTIONS" icon="pending" subtitle="Time off, or a one-off extra opening." title="Exceptions" titleId="ph-exceptions-title" tone={4}>
        <ListState empty="No schedule exceptions." remote={exceptions}>
          <ul className="ph-records">
            {(exceptions.data ?? []).map((item) => (
              <li className="ph-record" key={item.exception_id}>
                <div className="ph-record-top">
                  <h4>{formatDateTime(item.starts_at)} – {formatDateTime(item.ends_at)}</h4>
                  <Badge tone={item.kind === "unavailable" ? "block" : "allow"}>{item.kind === "unavailable" ? "Unavailable" : "Extra availability"}</Badge>
                </div>
                {item.reason && <p>{item.reason}</p>}
                <div className="ph-actions">
                  <button className="ws-btn ws-btn-secondary ws-btn-small" onClick={() => run(() => removeException(token, item.exception_id), exceptions.reload)} type="button">
                    Remove
                  </button>
                </div>
              </li>
            ))}
          </ul>
        </ListState>

        <form aria-busy={exception.busy} className="ws-form ph-form" noValidate onSubmit={exception.handleSubmit}>
          <h4 className="ws-section-title">Add an exception</h4>
          <div className="ph-form-grid">
            <Field id="ph-exc-kind" label="Type">
              <select id="ph-exc-kind" onChange={exception.set("kind")} value={exception.form.kind}>
                <option value="unavailable">Unavailable (time off)</option>
                <option value="extra_availability">Extra availability</option>
              </select>
            </Field>
            <Field error={exception.errors.starts_at} id="ph-exc-start" label="Starts">
              <input id="ph-exc-start" onChange={exception.set("starts_at")} type="datetime-local" value={exception.form.starts_at} />
            </Field>
            <Field error={exception.errors.ends_at} id="ph-exc-end" label="Ends">
              <input id="ph-exc-end" onChange={exception.set("ends_at")} type="datetime-local" value={exception.form.ends_at} />
            </Field>
            {exception.form.kind === "extra_availability" && (
              <Field error={exception.errors.slot_minutes} id="ph-exc-slot" label="Appointment length (minutes)">
                <input id="ph-exc-slot" max={120} min={10} onChange={exception.set("slot_minutes")} type="number" value={exception.form.slot_minutes} />
              </Field>
            )}
            <Field id="ph-exc-reason" label="Reason (optional, not shown to patients)">
              <input id="ph-exc-reason" maxLength={200} onChange={exception.set("reason")} type="text" value={exception.form.reason} />
            </Field>
          </div>
          {exception.error && <p className="ws-callout ws-callout-error" role="alert">{exception.error}</p>}
          <div className="ws-form-actions">
            <button className="ws-btn ws-btn-primary" disabled={exception.busy} type="submit">{exception.busy ? "Saving…" : "Add exception"}</button>
          </div>
        </form>
      </Panel>
    </>
  );
}
