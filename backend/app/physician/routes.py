"""Physician API. Every route: authenticated -> Physician role -> feature flag -> permission row.

The Physician's id always comes from the verified user and is never read from a request body.
Schedule management stays at /api/physician/schedule (app/scheduling/physician_routes.py).
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from app.main import CurrentUser
from app.physician import appointments, approvals, assistant, care_plans, clinical, patients
from app.physician.patient_care import router as patient_care_router  # noqa: F401  (included by app.main)
from app.physician.permissions import (
    ADD_CLINICAL_NOTE,
    AUTHORIZE_AI_ACTION,
    COMPLETE_CONSULTATION,
    MANAGE_DIAGNOSES,
    MANAGE_PRESCRIPTIONS,
    MANAGE_TREATMENT_PLANS,
    PHYSICIAN_ACTIONS,
    REQUEST_AI_ASSISTANCE,
    REVIEW_ESCALATION,
    VIEW_ASSIGNED_PATIENT,
    VIEW_PATIENT_HISTORY,
    require_physician,
    require_physician_permission,
)
from app.physician.schemas import (
    AiProposal,
    AppointmentCompleted,
    ApprovalDecisionIn,
    ApprovalDecisionOut,
    ApprovalDetail,
    ApprovalSummary,
    AssignedPatient,
    AssistantRequest,
    AssistantResponse,
    ClinicalNoteIn,
    ConsultationAppointment,
    DiagnosisIn,
    DiagnosisUpdateIn,
    DiscontinueIn,
    PatientHistory,
    PhysicianAccount,
    PhysicianDashboard,
    PrescriptionIn,
    PrescriptionUpdateIn,
    ProposalRejected,
    SavedRecord,
    TreatmentPlanIn,
    TreatmentPlanUpdateIn,
)
from app.readiness import is_ready, require_ready

router = APIRouter(prefix="/api/physician", tags=["physician"])


def _can(action: str):
    return Annotated[CurrentUser, Depends(require_physician_permission(action))]


Physician = Annotated[CurrentUser, Depends(require_physician)]
CanViewPatients = _can(VIEW_ASSIGNED_PATIENT)
CanViewHistory = _can(VIEW_PATIENT_HISTORY)
CanManageDiagnoses = _can(MANAGE_DIAGNOSES)
CanManagePrescriptions = _can(MANAGE_PRESCRIPTIONS)
CanManagePlans = _can(MANAGE_TREATMENT_PLANS)
CanAddNotes = _can(ADD_CLINICAL_NOTE)
CanComplete = _can(COMPLETE_CONSULTATION)
CanReview = _can(REVIEW_ESCALATION)
CanUseAssistant = _can(REQUEST_AI_ASSISTANCE)
CanAuthorizeAi = _can(AUTHORIZE_AI_ACTION)


@router.get("/me", response_model=PhysicianAccount)
async def get_physician_account(user: Physician) -> PhysicianAccount:
    return PhysicianAccount(
        user_id=user.user_id,
        email=user.email,
        role=user.role.value,
        permissions=sorted(p for p in user.permissions if p in PHYSICIAN_ACTIONS),
    )


@router.get("/dashboard", response_model=PhysicianDashboard)
async def get_dashboard(user: CanViewPatients) -> PhysicianDashboard:
    assigned = await patients.assigned_patient_ids(user)
    pending = (
        await approvals.list_approvals(user, "Pending") if REVIEW_ESCALATION in user.permissions else []
    )
    confirmed = len(await appointments.own_rows(user, "Confirmed")) if await is_ready("appointments") else None
    drafts = await assistant.list_proposals(user) if AUTHORIZE_AI_ACTION in user.permissions else []
    return PhysicianDashboard(
        assigned_patients=len(assigned),
        pending_approvals=len(pending),
        confirmed_appointments=confirmed,
        open_ai_proposals=len(drafts),
    )


# ---- Patients and history -------------------------------------------------------------------

@router.get("/patients", response_model=list[AssignedPatient])
async def list_my_patients(user: CanViewPatients) -> list[AssignedPatient]:
    return await patients.list_patients(user)


@router.get("/patients/{patient_id}", response_model=AssignedPatient)
async def get_my_patient(patient_id: int, user: CanViewPatients) -> AssignedPatient:
    return await patients.get_patient(user, patient_id)


@router.get("/patients/{patient_id}/history", response_model=PatientHistory)
async def get_my_patient_history(
    patient_id: int, user: CanViewHistory, include_revisions: bool = False
) -> PatientHistory:
    return await patients.get_history(user, patient_id, include_revisions)


# ---- Prescriptions & Follow-ups (care plans) --------------------------------------------------

@router.get("/patients/{patient_id}/care-plans", response_model=list[care_plans.CarePlanRevision])
async def list_care_plans(patient_id: int, user: CanViewHistory) -> list[care_plans.CarePlanRevision]:
    return await care_plans.list_for_patient(user, patient_id)


@router.post("/patients/{patient_id}/care-plans", response_model=care_plans.CarePlanSaved, status_code=201)
async def save_care_plan(
    patient_id: int, body: care_plans.CarePlanIn, user: CanManagePlans
) -> care_plans.CarePlanSaved:
    """Save a Draft revision (new plan, or a new revision of plan_key). Never visible to the patient."""
    return await care_plans.save(user, patient_id, body)


@router.post("/care-plans/{care_plan_id}/review", response_model=care_plans.CarePlanStep)
async def review_care_plan(care_plan_id: int, user: CanManagePlans) -> care_plans.CarePlanStep:
    return await care_plans.advance(user, care_plan_id, "reviewed")


@router.post("/care-plans/{care_plan_id}/publish", response_model=care_plans.CarePlanStep)
async def publish_care_plan(care_plan_id: int, user: CanManagePlans) -> care_plans.CarePlanStep:
    return await care_plans.advance(user, care_plan_id, "published")


# ---- Clinical records -----------------------------------------------------------------------

@router.post("/patients/{patient_id}/diagnoses", response_model=SavedRecord, status_code=201)
async def add_diagnosis(patient_id: int, body: DiagnosisIn, user: CanManageDiagnoses) -> SavedRecord:
    return await clinical.add_diagnosis(user, patient_id, body)


@router.post("/diagnoses/{diagnosis_key}", response_model=SavedRecord)
async def update_diagnosis(diagnosis_key: int, body: DiagnosisUpdateIn, user: CanManageDiagnoses) -> SavedRecord:
    return await clinical.update_diagnosis(user, diagnosis_key, body)


@router.post("/patients/{patient_id}/prescriptions", response_model=SavedRecord, status_code=201)
async def create_prescription(patient_id: int, body: PrescriptionIn, user: CanManagePrescriptions) -> SavedRecord:
    return await clinical.create_prescription(user, patient_id, body)


@router.post("/prescriptions/{prescription_key}", response_model=SavedRecord)
async def update_prescription(
    prescription_key: int, body: PrescriptionUpdateIn, user: CanManagePrescriptions
) -> SavedRecord:
    return await clinical.update_prescription(user, prescription_key, body)


@router.post("/prescriptions/{prescription_key}/discontinue", response_model=SavedRecord)
async def discontinue_prescription(
    prescription_key: int, body: DiscontinueIn, user: CanManagePrescriptions
) -> SavedRecord:
    return await clinical.discontinue_prescription(user, prescription_key, body)


@router.post("/patients/{patient_id}/treatment-plans", response_model=SavedRecord, status_code=201)
async def create_treatment_plan(patient_id: int, body: TreatmentPlanIn, user: CanManagePlans) -> SavedRecord:
    return await clinical.create_treatment_plan(user, patient_id, body)


@router.post("/treatment-plans/{plan_key}", response_model=SavedRecord)
async def update_treatment_plan(plan_key: int, body: TreatmentPlanUpdateIn, user: CanManagePlans) -> SavedRecord:
    return await clinical.update_treatment_plan(user, plan_key, body)


@router.post("/patients/{patient_id}/notes", response_model=SavedRecord, status_code=201)
async def add_clinical_note(patient_id: int, body: ClinicalNoteIn, user: CanAddNotes) -> SavedRecord:
    return await clinical.add_clinical_note(user, patient_id, body)


# ---- Appointments (confirmation stays with the Technician) -----------------------------------

@router.get("/appointments", response_model=list[ConsultationAppointment])
async def list_my_appointments(
    user: CanViewPatients,
    status: Annotated[Literal["Confirmed", "Completed"], Query()] = "Confirmed",
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[ConsultationAppointment]:
    await require_ready("appointments")
    return await appointments.list_appointments(user, status, limit)


@router.post("/appointments/{appointment_id}/complete", response_model=AppointmentCompleted)
async def complete_consultation(appointment_id: int, user: CanComplete) -> AppointmentCompleted:
    await require_ready("appointments")
    return await appointments.complete(user, appointment_id)


# ---- Referrals and correction requests -------------------------------------------------------

@router.get("/approvals", response_model=list[ApprovalSummary])
async def list_my_approvals(
    user: CanReview,
    status: Annotated[Literal["Pending", "Approved", "Rejected"] | None, Query()] = None,
) -> list[ApprovalSummary]:
    return await approvals.list_approvals(user, status)


@router.get("/approvals/{approval_id}", response_model=ApprovalDetail)
async def get_my_approval(approval_id: int, user: CanReview) -> ApprovalDetail:
    return await approvals.get_approval(user, approval_id)


@router.post("/approvals/{approval_id}/decision", response_model=ApprovalDecisionOut)
async def decide_my_approval(approval_id: int, body: ApprovalDecisionIn, user: CanReview) -> ApprovalDecisionOut:
    return await approvals.decide(user, approval_id, body)


# ---- AI assistant (decision support; never writes a clinical record) --------------------------

@router.post("/assistant/chat", response_model=AssistantResponse)
async def chat_with_physician_assistant(body: AssistantRequest, user: CanUseAssistant) -> AssistantResponse:
    return await assistant.run_turn(user, body)


@router.get("/assistant/proposals", response_model=list[AiProposal])
async def list_my_ai_proposals(user: CanAuthorizeAi) -> list[AiProposal]:
    return await assistant.list_proposals(user)


@router.post("/assistant/proposals/{proposal_id}/reject", response_model=ProposalRejected)
async def reject_my_ai_proposal(proposal_id: int, user: CanAuthorizeAi) -> ProposalRejected:
    return await assistant.reject_proposal(user, proposal_id)
