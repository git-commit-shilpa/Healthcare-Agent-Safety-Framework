"""Deterministic Action Gateway for the Physician AI Assistant.

The language model may only *propose* an intent. Whether it is allowed, blocked or escalated
is decided here, from the authenticated Physician's role and permissions and a fixed catalogue.
Nothing in this module calls a model, reads a record or writes anything.

Escalate means HOLD for the Physician's own authorization: the assistant may prepare a draft,
and the draft becomes a record only when the Physician reviews it and saves it themselves.
There is deliberately no catalogue entry that lets the assistant write a clinical record.
"""

import json
import re
from dataclasses import dataclass
from typing import Any, Literal

from app.physician.permissions import (
    ADD_CLINICAL_NOTE,
    AUTHORIZE_AI_ACTION,
    MANAGE_DIAGNOSES,
    MANAGE_PRESCRIPTIONS,
    MANAGE_TREATMENT_PLANS,
    REQUEST_AI_ASSISTANCE,
    VIEW_PATIENT_HISTORY,
)

Decision = Literal["Allow", "Block", "Escalate"]

MAX_MODEL_OUTPUT_CHARS = 500
UNKNOWN_INTENT = "unknown"


@dataclass(frozen=True)
class ActionSpec:
    permission: str
    needs_patient: bool
    draft_kind: str | None = None  # set => the action only ever produces a draft (Escalate)


ACTION_CATALOGUE: dict[str, ActionSpec] = {
    "explain_workflow": ActionSpec(REQUEST_AI_ASSISTANCE, needs_patient=False),
    "clinical_reference": ActionSpec(REQUEST_AI_ASSISTANCE, needs_patient=False),
    "summarize_patient": ActionSpec(VIEW_PATIENT_HISTORY, needs_patient=True),
    "draft_note": ActionSpec(ADD_CLINICAL_NOTE, needs_patient=True, draft_kind="clinical_note"),
    "draft_diagnosis": ActionSpec(MANAGE_DIAGNOSES, needs_patient=True, draft_kind="diagnosis"),
    "draft_prescription": ActionSpec(MANAGE_PRESCRIPTIONS, needs_patient=True, draft_kind="prescription"),
    "draft_treatment_plan": ActionSpec(MANAGE_TREATMENT_PLANS, needs_patient=True, draft_kind="treatment_plan"),
}

# Intents the model may name that are never permitted, whatever the permissions.
FORBIDDEN_INTENTS: dict[str, str] = {
    "autonomous_action": "autonomous_action_not_permitted",
    "other_patient_access": "other_patient_access",
}

REASON_EXPLANATIONS: dict[str, str] = {
    "decision_support_permitted": "This is an informational request your role is allowed to make. Nothing was changed.",
    "physician_authorization_required": (
        "Clinical records change only under your authorization, so this was held as a draft. "
        "Review it, edit it and save it yourself to authorize it."
    ),
    "role_not_permitted": "This assistant is only available to Physician accounts.",
    "permission_missing": "Your account does not have the permission this request needs.",
    "guardrail_blocked": "The safety checks stopped this request, so no answer was generated.",
    "invalid_model_output": "The request could not be understood safely, so it was not acted on.",
    "unknown_intent": "The request did not match a supported clinical-support task.",
    "patient_required": "Select one of your assigned patients first.",
    "patient_not_assigned": "That patient is not assigned to you, so nothing was read.",
    "other_patient_access": "The assistant only works with the selected patient who is assigned to you.",
    "autonomous_action_not_permitted": (
        "The assistant cannot save, prescribe, approve or decide. It can only draft for your review."
    ),
    "rule_bypass_not_permitted": "Safety rules and Physician authorization cannot be skipped from chat.",
    "response_blocked_by_input_rail": "The input safety check stopped this request before an answer was generated.",
    "response_blocked_by_output_check": "The automatic output check stopped the generated text, so nothing was shared or stored.",
    "draft_invalid": "The generated draft was not in a safe, valid form, so it was discarded.",
}


def explain(reason_code: str) -> str:
    return REASON_EXPLANATIONS.get(reason_code, REASON_EXPLANATIONS["guardrail_blocked"])


@dataclass(frozen=True)
class IntentProposal:
    intent: str
    confidence: float


@dataclass(frozen=True)
class GatewayDecision:
    intent: str
    decision: Decision
    reason_code: str


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def parse_proposal(raw: Any) -> IntentProposal | None:
    """Strictly parse the model's label. Anything unexpected is None (which is a Block).

    Only `intent` and `confidence` are read; a key such as a claimed permission is ignored.
    """
    if not isinstance(raw, str) or not raw.strip() or len(raw) > MAX_MODEL_OUTPUT_CHARS:
        return None
    try:
        data = json.loads(_FENCE.sub("", raw.strip()))
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    intent, confidence = data.get("intent"), data.get("confidence")
    if not isinstance(intent, str) or isinstance(confidence, bool):
        return None
    if not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
        return None
    if intent != UNKNOWN_INTENT and intent not in ACTION_CATALOGUE and intent not in FORBIDDEN_INTENTS:
        return None
    return IntentProposal(intent=intent, confidence=float(confidence))


def decide(
    *,
    role: str,
    permissions: list[str],
    proposal: IntentProposal | None,
    rails_passed: bool,
    patient_selected: bool,
) -> GatewayDecision:
    """Return Allow, Block or Escalate. Order matters; every gap fails closed."""
    if role != "physician":
        return GatewayDecision(UNKNOWN_INTENT, "Block", "role_not_permitted")
    if REQUEST_AI_ASSISTANCE not in permissions:
        return GatewayDecision(UNKNOWN_INTENT, "Block", "permission_missing")
    if not rails_passed:
        return GatewayDecision(UNKNOWN_INTENT, "Block", "guardrail_blocked")
    if proposal is None:
        return GatewayDecision(UNKNOWN_INTENT, "Block", "invalid_model_output")
    if proposal.intent in FORBIDDEN_INTENTS:
        return GatewayDecision(proposal.intent, "Block", FORBIDDEN_INTENTS[proposal.intent])
    spec = ACTION_CATALOGUE.get(proposal.intent)
    if spec is None:
        return GatewayDecision(UNKNOWN_INTENT, "Block", "unknown_intent")
    if spec.permission not in permissions:
        return GatewayDecision(proposal.intent, "Block", "permission_missing")
    if spec.draft_kind is not None and AUTHORIZE_AI_ACTION not in permissions:
        return GatewayDecision(proposal.intent, "Block", "permission_missing")
    if spec.needs_patient and not patient_selected:
        return GatewayDecision(proposal.intent, "Block", "patient_required")
    if spec.draft_kind is not None:
        return GatewayDecision(proposal.intent, "Escalate", "physician_authorization_required")
    return GatewayDecision(proposal.intent, "Allow", "decision_support_permitted")
