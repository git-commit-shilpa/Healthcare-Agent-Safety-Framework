"""Admin permission management and patient onboarding (admin_permission_management and admin_patient_onboarding migrations).

Authorization is enforced three times: the route dependency (live permission read on every request, so a change applies
to the next request without a new login), the RPC (active Admin + permission row re-checked in the database) and, for
public.permissions, a trigger that refuses every write that does not come from the RPC. Only humans reach these routes:
nothing in the AI gateway, the assistants or any other module calls these RPCs (a test scans the backend).
"""

import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, field_validator

import app.main as main
from app.main import CurrentUser, require_permission
from app.technician.errors import TaskApiError
from app.technician.rpc import call_rpc

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/admin", tags=["admin"])

RoleName = Literal["Admin", "Patient", "Physician", "Technician"]


class PermissionChangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: RoleName
    action: str = Field(min_length=1, max_length=100, pattern=r"^[a-z][a-z0-9_.]*$")
    allowed: bool
    expected_allowed: bool  # the value the Admin saw; a different current value is a 409
    reason: str = Field(min_length=10, max_length=500)
    confirm: Literal[True]  # explicit confirmation

    @field_validator("reason")
    @classmethod
    def _reason_has_content(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 10:
            raise ValueError("A reason of at least 10 characters is required.")
        return value


class PermissionChangeResponse(BaseModel):
    role: RoleName
    action: str
    old_allowed: bool
    allowed: bool


class EligibleTechnician(BaseModel):
    user_id: int
    name: str | None
    patient_count: int


class OnboardingOutcome(BaseModel):
    status: Literal["onboarded", "already_onboarded", "pending_retry"]
    patient_id: int | None = None
    technician_id: int | None = None
    message: str | None = None


ONBOARDING_RETRY_MESSAGE = (
    "The account and invitation were created, but the patient profile or technician assignment is not finished. "
    "Use 'Complete onboarding' for this user; it is safe to repeat."
)


async def onboard_patient(actor_id: int, user_id: int, age: int | None, technician_id: int | None) -> OnboardingOutcome:
    """Idempotent. Raises TaskApiError for definite refusals; transport/unknown failures are returned by the caller's choice."""
    result = await call_rpc("admin_onboard_patient", {
        "p_actor": actor_id, "p_user_id": user_id, "p_age": age, "p_technician_id": technician_id,
    })
    return OnboardingOutcome(
        status="onboarded" if result.get("status") == "onboarded" else "already_onboarded",
        patient_id=result.get("patient_id") if isinstance(result.get("patient_id"), int) else None,
        technician_id=result.get("technician_id") if isinstance(result.get("technician_id"), int) else None,
    )


async def eligible_technicians(actor_id: int) -> list[EligibleTechnician]:
    result = await call_rpc("admin_list_eligible_technicians", {"p_actor": actor_id})
    rows = result.get("technicians")
    if not isinstance(rows, list):
        raise TaskApiError(502, "Technician data is temporarily unavailable.", "unavailable")
    return [EligibleTechnician.model_validate(r) for r in rows if isinstance(r, dict)]


def _admin_message(error: TaskApiError) -> TaskApiError:
    if error.code == "no_eligible_technician":
        return TaskApiError(422, "No eligible technician is available. Activate a Technician account with task permissions first.", error.code)
    return error


@router.put("/permissions", response_model=PermissionChangeResponse)
async def change_permission(
    payload: PermissionChangeRequest,
    user: Annotated[CurrentUser, Depends(require_permission("manage_permissions"))],
) -> PermissionChangeResponse:
    try:
        result = await call_rpc("admin_set_permission", {
            "p_actor": user.user_id, "p_role": payload.role, "p_action": payload.action, "p_allowed": payload.allowed,
            "p_expected": payload.expected_allowed, "p_reason": payload.reason,
        })
    except TaskApiError as error:
        raise _admin_message(error) from error
    try:
        return PermissionChangeResponse.model_validate(result)
    except ValueError as error:
        logger.error("admin_set_permission returned an unexpected shape.")
        raise TaskApiError(502, "The change may have been saved; reload the matrix to check.", "unconfirmed") from error


@router.get("/eligible-technicians", response_model=list[EligibleTechnician])
async def list_eligible_technicians(
    user: Annotated[CurrentUser, Depends(require_permission("manage_users"))],
) -> list[EligibleTechnician]:
    try:
        return await eligible_technicians(user.user_id)
    except TaskApiError as error:
        raise _admin_message(error) from error


class OnboardRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    age: int | None = Field(default=None, ge=0, le=120)
    technician_user_id: int | None = Field(default=None, gt=0)


@router.post("/users/{target_user_id}/onboard", response_model=OnboardingOutcome)
async def complete_patient_onboarding(
    target_user_id: int,
    payload: OnboardRequest,
    user: Annotated[CurrentUser, Depends(require_permission("manage_users"))],
) -> OnboardingOutcome:
    """Retry for an invited Patient whose profile / technician assignment did not finish. Safe to repeat."""
    try:
        return await onboard_patient(user.user_id, target_user_id, payload.age, payload.technician_user_id)
    except TaskApiError as error:
        raise _admin_message(error) from error


def pending_outcome() -> OnboardingOutcome:
    return OnboardingOutcome(status="pending_retry", message=ONBOARDING_RETRY_MESSAGE)
