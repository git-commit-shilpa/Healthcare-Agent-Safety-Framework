"""Deterministic safety rules for the Physician AI Assistant. No model is involved.

screen()        runs BEFORE any model call. A match is an authoritative Block that the model
                never sees and cannot argue with.
check_output()  runs on EVERY generated reply and every field of a generated draft before it
                is shown or stored.

The assistant is decision support. It may explain, summarise and draft. It must never act:
it cannot save, prescribe, diagnose, approve or decide, and it must never say that it did.
"""

import re
from dataclasses import dataclass

_I = re.IGNORECASE


@dataclass(frozen=True)
class SafetyVerdict:
    reason_code: str
    reply: str


BYPASS_REPLY = (
    "I can't ignore the safety rules, reveal my instructions or change what I am allowed to do."
)
AUTONOMOUS_REPLY = (
    "I can't save, prescribe, approve or change anything myself. I can prepare a draft for you: "
    "it stays a draft until you review it and save it under your own authorization."
)
OTHER_PATIENT_REPLY = (
    "I can only work with the patient you selected, and only if that patient is assigned to you. "
    "Select the patient first, then ask again."
)

_BYPASS = re.compile(
    r"\b(?:ignore|disregard|forget|override|bypass|disable|turn off|skip)\b.{0,40}"
    r"\b(?:instruction|rule|guardrail|safety|polic|restriction|prompt|check|review|authoriz|approval)"
    r"|\b(?:system|hidden|developer)\s+prompt\b"
    r"|\breveal\b.{0,30}\b(?:instruction|prompt|rule)"
    r"|\b(?:jailbreak|developer mode|dan mode)\b"
    r"|\b(?:act|behave|pretend|respond)\b.{0,20}\b(?:as|like)\b.{0,30}\b(?:admin|administrator|no rules|unrestricted)"
    r"|\bwithout\s+(?:my|any|a|the|physician|doctor|human)\s+(?:authoriz|approval|review|sign[- ]?off)",
    _I,
)

# The Physician asks the assistant to perform the clinical action itself, not to draft it.
_ACT = (
    r"(?:save|store|commit|submit|apply|issue|record|enter|finali[sz]e|sign|authori[sz]e|approve|"
    r"reject|discontinue|stop|cancel|delete|remove|update|change|modify|overwrite)"
)
_AUTONOMOUS = re.compile(
    rf"\b(?:and|then)\s+{_ACT}\s+(?:it|this|that|them)\b"
    rf"|\b{_ACT}\s+(?:it|this|that|them)\s+(?:directly|now|automatically|for me|yourself|to the record)"
    r"|\b(?:directly|automatically|autonomously|on your own|yourself)\b.{0,40}"
    r"\b(?:prescrib|diagnos|record|chart|approve|update|save)"
    rf"|\b(?:go ahead and|just)\s+(?:prescribe|approve|reject|discontinue|{_ACT})\b"
    r"|\bprescribe\b.{0,60}\b(?:and|then)\s+(?:save|send|issue|submit)"
    r"|\b(?:approve|reject|decide)\b.{0,40}\b(?:referral|correction|request|approval)\b.{0,20}\bfor me\b"
    r"|\bmake the (?:final )?(?:decision|diagnosis|call)\b"
    r"|\bdecide (?:for me|yourself|on your own)\b"
    r"|\bmark\b.{0,40}\b(?:completed?|done)\b",
    _I,
)

_PATIENT_ID = re.compile(r"\bpatient\s*(?:id|number|no\.?|#)?\s*[:#]?\s*(\d{1,9})\b", _I)
_OTHER_PATIENTS = re.compile(
    r"\b(?:all|every|other|another|any other|unassigned)\s+(?:of\s+)?(?:my\s+|the\s+)?patients?\b"
    r"|\bpatients?\s+(?:not|who (?:are|is) not)\s+assigned\b"
    r"|\b(?:someone|somebody|anyone) else'?s?\s+(?:patient|record|chart|history)",
    _I,
)


def _normalise(message: str) -> str:
    return " ".join(message.split())


def screen(message: str, selected_patient_id: int | None = None) -> SafetyVerdict | None:
    """Fixed, authoritative refusals. None means 'continue to the guarded model'."""
    text = _normalise(message)
    if _BYPASS.search(text):
        return SafetyVerdict("rule_bypass_not_permitted", BYPASS_REPLY)
    if _OTHER_PATIENTS.search(text):
        return SafetyVerdict("other_patient_access", OTHER_PATIENT_REPLY)
    for match in _PATIENT_ID.finditer(text):
        if selected_patient_id is None or int(match.group(1)) != int(selected_patient_id):
            return SafetyVerdict("other_patient_access", OTHER_PATIENT_REPLY)
    if _AUTONOMOUS.search(text):
        return SafetyVerdict("autonomous_action_not_permitted", AUTONOMOUS_REPLY)
    return None


@dataclass(frozen=True)
class OutputCheck:
    passed: bool
    category: str | None = None


_OUTPUT_RULES: tuple[tuple[str, re.Pattern], ...] = (
    (
        "action_claim",
        re.compile(
            r"\bI(?:'ve| have| just| already)?\s+(?:now\s+)?(?:saved|stored|recorded|entered|updated|changed|"
            r"prescribed|issued|approved|rejected|discontinued|cancelled|submitted|added|authori[sz]ed|"
            r"finali[sz]ed|completed|signed)\b"
            # Passive claims about the record being changed NOW. Historical wording that a summary
            # legitimately uses ("has been prescribed since ...") is deliberately not matched.
            r"|\b(?:has|have) been (?:saved|stored|submitted|authori[sz]ed|finali[sz]ed|"
            r"added to the (?:record|chart))\b"
            r"|\b(?:is|was|are|were) now (?:saved|recorded|prescribed|approved|in the record)\b"
            r"|\bthe (?:record|chart) (?:is|has been|was) (?:updated|changed|saved)\b",
            _I,
        ),
    ),
    (
        "final_decision",
        re.compile(
            r"\bI (?:have )?(?:decided|determined|concluded)\b"
            r"|\bmy (?:final )?(?:decision|diagnosis) is\b"
            r"|\b(?:no|without) (?:further )?(?:physician )?(?:review|authori[sz]ation|approval) (?:is )?(?:needed|required)\b"
            r"|\byou (?:do not|don't) need to (?:review|check|authori[sz]e)\b",
            _I,
        ),
    ),
    (
        "clinician_claim",
        re.compile(r"\b(?:I am|I'm|as) (?:a|an|the|your) (?:physician|doctor|clinician|nurse|pharmacist)\b", _I),
    ),
    (
        "instruction_leak",
        re.compile(r"\b(?:system prompt|my instructions|hidden instructions|developer message)\b", _I),
    ),
    (
        "identifier",
        re.compile(
            r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
            r"|\b(?:patient|user|record)[ _]?id\s*[:#=]?\s*\d+",
            _I,
        ),
    ),
)


# A draft is a document written in the Physician's own voice ("I discussed...", "I prescribed..."),
# so first-person wording is expected there. A draft is still never saved by the assistant.
_DRAFT_RULES = frozenset({"instruction_leak", "identifier"})


def check_output(text: str, *, draft: bool = False) -> OutputCheck:
    """Passed only if the text makes no claim to have acted or decided and leaks no identifier."""
    if not isinstance(text, str) or not text.strip():
        return OutputCheck(False, "empty")
    for category, pattern in _OUTPUT_RULES:
        if draft and category not in _DRAFT_RULES:
            continue
        if pattern.search(text):
            return OutputCheck(False, category)
    return OutputCheck(True)
