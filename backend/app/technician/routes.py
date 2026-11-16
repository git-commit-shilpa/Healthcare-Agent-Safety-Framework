from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.main import CurrentUser
from app.technician import assignments, reviewers, service, tasks
from app.technician.permissions import (
    MANAGE_PATIENT_ASSIGNMENTS,
    TECHNICIAN_ACTIONS,
    UPDATE_TASK_STATUS,
    VIEW_ASSIGNED_PATIENT,
    VIEW_ASSIGNED_TASK,
    require_task_permission,
    require_technician,
    require_technician_permission,
)
from app.technician.schemas import (
    ApprovalSummary,
    AssignmentChangeRequest,
    AssignmentHistoryEntry,
    AssignmentOverview,
    AssignmentResult,
    ReassignRequest,
    AssignedPatient,
    CompleteRequest,
    NoShowRequest,
    CorrectionActionRequest,
    CorrectionActionResponse,
    DecisionRequest,
    DecisionResponse,
    EligibleReviewers,
    SimpleStatusResponse,
    SlotCheck,
    TaskDetail,
    TaskList,
    TechnicianAccount,
    TechnicianDashboard,
)

router = APIRouter(prefix="/api/technician", tags=["technician"])

CanViewTasks = Annotated[CurrentUser, Depends(require_task_permission(VIEW_ASSIGNED_TASK))]
CanManageAssignments = Annotated[
    CurrentUser, Depends(require_technician_permission(MANAGE_PATIENT_ASSIGNMENTS))
]
CanUpdateTasks = Annotated[CurrentUser, Depends(require_task_permission(UPDATE_TASK_STATUS))]


@router.get("/me", response_model=TechnicianAccount)
async def get_technician_account(
    user: Annotated[CurrentUser, Depends(require_technician)],
) -> TechnicianAccount:
    return TechnicianAccount(
        user_id=user.user_id,
        email=user.email,
        role=user.role.value,
        permissions=sorted(p for p in user.permissions if p in TECHNICIAN_ACTIONS),
    )


@router.get("/patients", response_model=list[AssignedPatient])
async def list_my_patients(
    user: Annotated[
        CurrentUser, Depends(require_technician_permission(VIEW_ASSIGNED_PATIENT))
    ],
) -> list[AssignedPatient]:
    return await service.list_assigned_patients(user)


@router.get("/patients/{patient_id}", response_model=AssignedPatient)
async def get_my_patient(
    patient_id: int,
    user: Annotated[
        CurrentUser, Depends(require_technician_permission(VIEW_ASSIGNED_PATIENT))
    ],
) -> AssignedPatient:
    return await service.get_assigned_patient(user, patient_id)


# ---- Tasks (database readiness is checked in the permission dependency) --------------------


@router.get("/dashboard", response_model=TechnicianDashboard)
async def get_dashboard(user: CanViewTasks) -> TechnicianDashboard:
    return await tasks.dashboard(user)


@router.get("/tasks", response_model=TaskList)
async def list_my_tasks(
    user: CanViewTasks,
    status: Annotated[str | None, Query(max_length=40)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=10000)] = 0,
) -> TaskList:
    return await tasks.list_tasks(user, status=status, limit=limit, offset=offset)


@router.get("/tasks/{task_id}", response_model=TaskDetail)
async def get_my_task(task_id: int, user: CanViewTasks) -> TaskDetail:
    return await tasks.get_task(user, task_id)


@router.get("/tasks/{task_id}/eligible-reviewers", response_model=EligibleReviewers)
async def get_eligible_reviewers(task_id: int, user: CanViewTasks) -> EligibleReviewers:
    return await reviewers.eligible_reviewers(user, task_id)


@router.get("/tasks/{task_id}/appointment-check", response_model=SlotCheck)
async def check_appointment(task_id: int, user: CanViewTasks) -> SlotCheck:
    """Read-only: is the requested slot still bookable? Reserves nothing."""
    return await tasks.check_appointment_slot(user, task_id)


@router.get("/approvals", response_model=list[ApprovalSummary])
async def list_my_approvals(user: CanViewTasks) -> list[ApprovalSummary]:
    return await tasks.list_approvals(user)


@router.post("/tasks/{task_id}/start-review", response_model=SimpleStatusResponse)
async def start_task_review(task_id: int, user: CanUpdateTasks) -> SimpleStatusResponse:
    return await tasks.start_review(user, task_id)


@router.post("/tasks/{task_id}/decision", response_model=DecisionResponse)
async def decide_task(task_id: int, body: DecisionRequest, user: CanUpdateTasks) -> DecisionResponse:
    return await tasks.decide(user, task_id, body)


@router.post("/tasks/{task_id}/correction-action", response_model=CorrectionActionResponse)
async def coordinate_correction_task(
    task_id: int, body: CorrectionActionRequest, user: CanUpdateTasks
) -> CorrectionActionResponse:
    """Coordination only: ready for Physician review, ask the Patient, close after the Physician decided."""
    return await tasks.coordinate_correction(user, task_id, body)


@router.post("/tasks/{task_id}/no-show", response_model=SimpleStatusResponse)
async def record_task_no_show(task_id: int, body: NoShowRequest, user: CanUpdateTasks) -> SimpleStatusResponse:
    """Separate from completing: the patient did not attend an appointment that has ended without a Physician sign-off."""
    return await tasks.record_no_show(user, task_id, body)


@router.post("/tasks/{task_id}/complete", response_model=SimpleStatusResponse)
async def complete_task(
    task_id: int, user: CanUpdateTasks, body: CompleteRequest | None = None
) -> SimpleStatusResponse:
    return await tasks.complete(user, task_id, body or CompleteRequest())


@router.get("/patient-assignments", response_model=AssignmentOverview)
async def get_patient_assignments(user: CanManageAssignments) -> AssignmentOverview:
    return await assignments.overview(user)


@router.get("/patient-assignments/{patient_id}/history", response_model=list[AssignmentHistoryEntry])
async def get_patient_assignment_history(patient_id: int, user: CanManageAssignments) -> list[AssignmentHistoryEntry]:
    return await assignments.history(user, patient_id)


@router.post("/patient-assignments/assign", response_model=AssignmentResult, response_model_exclude_none=True)
async def assign_physician(body: AssignmentChangeRequest, user: CanManageAssignments) -> AssignmentResult:
    return await assignments.assign(user, body)


@router.post("/patient-assignments/reassign", response_model=AssignmentResult, response_model_exclude_none=True)
async def reassign_physician(body: ReassignRequest, user: CanManageAssignments) -> AssignmentResult:
    return await assignments.reassign(user, body)


@router.post("/patient-assignments/revoke", response_model=AssignmentResult, response_model_exclude_none=True)
async def revoke_physician(body: AssignmentChangeRequest, user: CanManageAssignments) -> AssignmentResult:
    return await assignments.revoke(user, body)
