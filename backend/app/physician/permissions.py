"""Physician role dependencies and permission names."""

from typing import Annotated

from fastapi import Depends, HTTPException

from app.main import CurrentUser, Role, get_current_user
from app.readiness import require_ready

# Already in the base schema.
VIEW_ASSIGNED_PATIENT = "view_assigned_patient"
REQUEST_AI_ASSISTANCE = "request_ai_assistance"
REVIEW_ESCALATION = "review_escalation"
UPDATE_ASSIGNED_RECORD = "update_assigned_record"
MANAGE_OWN_SCHEDULE = "manage_own_schedule"
# Added by the physician_module migration.
VIEW_PATIENT_HISTORY = "view_patient_history"
MANAGE_DIAGNOSES = "manage_diagnoses"
MANAGE_PRESCRIPTIONS = "manage_prescriptions"
MANAGE_TREATMENT_PLANS = "manage_treatment_plans"
ADD_CLINICAL_NOTE = "add_clinical_note"
COMPLETE_CONSULTATION = "complete_consultation"
RESPOND_REFERRAL = "respond_referral"
AUTHORIZE_AI_ACTION = "authorize_ai_action"

PHYSICIAN_ACTIONS = (
    VIEW_ASSIGNED_PATIENT,
    REQUEST_AI_ASSISTANCE,
    REVIEW_ESCALATION,
    UPDATE_ASSIGNED_RECORD,
    MANAGE_OWN_SCHEDULE,
    VIEW_PATIENT_HISTORY,
    MANAGE_DIAGNOSES,
    MANAGE_PRESCRIPTIONS,
    MANAGE_TREATMENT_PLANS,
    ADD_CLINICAL_NOTE,
    COMPLETE_CONSULTATION,
    RESPOND_REFERRAL,
    AUTHORIZE_AI_ACTION,
)

FORBIDDEN = "You do not have permission to perform this action."


async def require_physician(
    user: Annotated[CurrentUser, Depends(get_current_user)],
) -> CurrentUser:
    """Order: authenticated -> Physician role -> database ready.

    An unauthenticated or wrong-role caller never learns whether the database is ready.
    """
    if user.role != Role.PHYSICIAN:
        raise HTTPException(status_code=403, detail="Physician role is required.")
    await require_ready("physician")
    return user


def require_physician_permission(action: str):
    """Physician-only dependency that also requires one permission row."""

    async def check(
        user: Annotated[CurrentUser, Depends(require_physician)],
    ) -> CurrentUser:
        if action not in user.permissions:
            raise HTTPException(status_code=403, detail=FORBIDDEN)
        return user

    return check
