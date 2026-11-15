"""Request and response shapes for the Physician module.

Request bodies reject unknown fields and use the same limits as the CHECK constraints in
the physician_module migration. No request body ever carries a physician id.
"""

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class _Strict(BaseModel):
    model_config = {"extra": "forbid", "str_strip_whitespace": True}


def _blank_to_none(value: Any) -> Any:
    return None if isinstance(value, str) and not value.strip() else value


class _Optionals(_Strict):
    """Optional text fields: an empty string means 'not provided'."""

    @field_validator("*", mode="before")
    @classmethod
    def _empty_is_none(cls, value: Any, info: Any) -> Any:
        field = cls.model_fields.get(info.field_name)
        return _blank_to_none(value) if field is not None and not field.is_required() else value


# ---- Account / dashboard ------------------------------------------------------------------

class PhysicianAccount(BaseModel):
    user_id: int
    email: str
    role: str
    permissions: list[str]


class PhysicianDashboard(BaseModel):
    assigned_patients: int
    pending_approvals: int
    confirmed_appointments: int | None = None  # None while appointments are switched off
    open_ai_proposals: int


# ---- Patients -----------------------------------------------------------------------------

class AssignedPatient(BaseModel):
    patient_id: int
    name: str | None = None
    age: int | None = None
    medical_condition: str | None = None
    treatment: str | None = None


class Diagnosis(BaseModel):
    diagnosis_key: int
    revision: int
    condition_text: str
    icd_code: str | None = None
    status: str
    note: str | None = None
    recorded_by_me: bool
    from_ai_draft: bool
    created_at: str | None = None
    revisions: int


class Prescription(BaseModel):
    prescription_key: int
    revision: int
    medication: str
    dosage: str
    frequency: str
    instructions: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    status: str
    discontinue_reason: str | None = None
    recorded_by_me: bool
    from_ai_draft: bool
    created_at: str | None = None
    revisions: int


class TreatmentPlan(BaseModel):
    plan_key: int
    revision: int
    title: str
    goals: str | None = None
    plan_text: str
    review_date: str | None = None
    status: str
    recorded_by_me: bool
    from_ai_draft: bool
    created_at: str | None = None
    revisions: int


class ClinicalNote(BaseModel):
    note_id: int
    note_type: str
    body: str
    appointment_id: int | None = None
    recorded_by_me: bool
    from_ai_draft: bool
    created_at: str | None = None


class PatientAppointment(BaseModel):
    appointment_id: int
    starts_at: str
    local_label: str
    status: str


class RevisionHistory(BaseModel):
    diagnoses: list[Diagnosis] = []
    prescriptions: list[Prescription] = []
    treatment_plans: list[TreatmentPlan] = []


class PatientHistory(BaseModel):
    patient: AssignedPatient
    diagnoses: list[Diagnosis]
    prescriptions: list[Prescription]
    treatment_plans: list[TreatmentPlan]
    notes: list[ClinicalNote]
    appointments: list[PatientAppointment]
    # Only with ?include_revisions=true: every revision (newest first) of each record, so the history is complete.
    all_revisions: RevisionHistory | None = None



# ---- Clinical writes ----------------------------------------------------------------------

class DiagnosisIn(_Optionals):
    condition_text: str = Field(min_length=2, max_length=500)
    icd_code: str | None = Field(default=None, max_length=20)
    status: Literal["Active", "Resolved"] = "Active"
    note: str | None = Field(default=None, max_length=2000)
    proposal_id: int | None = Field(default=None, gt=0)


class DiagnosisUpdateIn(DiagnosisIn):
    status: Literal["Active", "Resolved", "Revoked"] = "Active"


class PrescriptionIn(_Optionals):
    medication: str = Field(min_length=2, max_length=200)
    dosage: str = Field(min_length=1, max_length=200)
    frequency: str = Field(min_length=1, max_length=200)
    instructions: str | None = Field(default=None, max_length=1000)
    start_date: date | None = None
    end_date: date | None = None
    proposal_id: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def _dates(self) -> "PrescriptionIn":
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("The end date cannot be before the start date.")
        return self


class PrescriptionUpdateIn(_Optionals):
    medication: str = Field(min_length=2, max_length=200)
    dosage: str = Field(min_length=1, max_length=200)
    frequency: str = Field(min_length=1, max_length=200)
    instructions: str | None = Field(default=None, max_length=1000)
    end_date: date | None = None


class DiscontinueIn(_Strict):
    reason: str = Field(min_length=5, max_length=500)


class TreatmentPlanIn(_Optionals):
    title: str = Field(min_length=2, max_length=200)
    goals: str | None = Field(default=None, max_length=2000)
    plan_text: str = Field(min_length=2, max_length=4000)
    review_date: date | None = None
    proposal_id: int | None = Field(default=None, gt=0)


class TreatmentPlanUpdateIn(_Optionals):
    title: str = Field(min_length=2, max_length=200)
    goals: str | None = Field(default=None, max_length=2000)
    plan_text: str = Field(min_length=2, max_length=4000)
    review_date: date | None = None
    status: Literal["Active", "Completed", "Cancelled"] = "Active"


class ClinicalNoteIn(_Optionals):
    note_type: Literal["note", "consultation_observation"] = "note"
    body: str = Field(min_length=2, max_length=4000)
    appointment_id: int | None = Field(default=None, gt=0)
    proposal_id: int | None = Field(default=None, gt=0)


class SavedRecord(BaseModel):
    """A saved clinical record: its stable key and the revision that was just written."""

    key: int
    revision: int = 1


# ---- Appointments -------------------------------------------------------------------------

class ConsultationAppointment(BaseModel):
    appointment_id: int
    request_id: int
    patient_id: int | None = None  # only when the patient is assigned to the caller
    patient_name: str | None = None
    starts_at: str
    ends_at: str
    local_label: str
    status: str  # Technician-owned; only the Technician's task completion changes it
    signed_off: bool = False
    can_complete: bool


class AppointmentCompleted(BaseModel):
    appointment_id: int
    signed_off: bool = True
    signed_at: str | None = None
    status: str  # the Technician-owned appointment status; the Physician module never changes it


# ---- Referrals and corrections ------------------------------------------------------------

ApprovalKind = Literal["referral", "correction"]


class ApprovalSummary(BaseModel):
    approval_id: int
    kind: ApprovalKind
    status: str
    patient_id: int
    patient_name: str | None = None
    category: str | None = None
    title: str | None = None
    created_at: str | None = None
    reviewed_at: str | None = None


class ApprovalDetail(ApprovalSummary):
    # Referral: the Technician's task and internal case note (never shown to Patients or a model).
    task_status: str | None = None
    task_description: str | None = None
    internal_note: str | None = None
    appointment_label: str | None = None
    appointment_reason: str | None = None
    # Correction: what is recorded now and what the Patient proposes.
    current_treatment: str | None = None
    proposed_treatment: str | None = None
    # The clarification this Physician wrote, once decided.
    clarification: str | None = None
    can_decide: bool
    can_apply_change: bool


class ApprovalDecisionIn(_Optionals):
    decision: Literal["Approved", "Rejected"]
    clarification: str | None = Field(default=None, min_length=10, max_length=2000)

    @model_validator(mode="after")
    def _reason_for_rejection(self) -> "ApprovalDecisionIn":
        if self.decision == "Rejected" and not self.clarification:
            raise ValueError("A reason is required to reject.")
        return self


class ApprovalDecisionOut(BaseModel):
    approval_id: int
    status: str
    applied: bool


# ---- AI assistant -------------------------------------------------------------------------

ProposalKind = Literal["diagnosis", "prescription", "treatment_plan", "clinical_note"]


class DiagnosisDraft(_Optionals):
    condition_text: str = Field(min_length=2, max_length=500)
    icd_code: str | None = Field(default=None, max_length=20)
    note: str | None = Field(default=None, max_length=2000)


class PrescriptionDraft(_Optionals):
    medication: str = Field(min_length=2, max_length=200)
    dosage: str = Field(min_length=1, max_length=200)
    frequency: str = Field(min_length=1, max_length=200)
    instructions: str | None = Field(default=None, max_length=1000)


class TreatmentPlanDraft(_Optionals):
    title: str = Field(min_length=2, max_length=200)
    goals: str | None = Field(default=None, max_length=2000)
    plan_text: str = Field(min_length=2, max_length=4000)


class ClinicalNoteDraft(_Optionals):
    note_type: Literal["note", "consultation_observation"] = "note"
    body: str = Field(min_length=2, max_length=4000)


DRAFT_MODELS: dict[str, type[BaseModel]] = {
    "diagnosis": DiagnosisDraft,
    "prescription": PrescriptionDraft,
    "treatment_plan": TreatmentPlanDraft,
    "clinical_note": ClinicalNoteDraft,
}


class AssistantRequest(_Strict):
    message: str = Field(min_length=1, max_length=1000)
    patient_id: int | None = Field(default=None, gt=0)


class AiProposal(BaseModel):
    proposal_id: int
    patient_id: int
    patient_name: str | None = None
    kind: ProposalKind
    draft: dict[str, Any]
    status: str
    created_at: str | None = None


class AssistantResponse(BaseModel):
    reply: str
    mode: Literal["answer", "refusal", "draft"]
    decision: Literal["Allow", "Block", "Escalate"]
    intent: str
    reason_code: str
    explanation: str
    # "none" unless the selected assigned patient's record was read for this turn.
    data_access: Literal["none", "assigned_patient_record"] = "none"
    proposal: AiProposal | None = None


class ProposalRejected(BaseModel):
    proposal_id: int
    status: str
