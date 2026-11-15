"""Clinical writes: diagnoses, prescriptions, treatment plans, notes.

Every write is one database function that re-checks the actor (active Physician with the
permission), the patient assignment and the record state, appends a new revision (nothing is
ever overwritten) and writes its audit row in the same transaction. The actor id always comes
from the verified user.

`proposal_id` is how a Physician authorizes an AI draft: the database consumes that proposal
exactly once, for the same Physician, patient and kind, as part of this same write.
"""

from datetime import date

from app.main import CurrentUser
from app.physician import rpc
from app.physician.patients import require_assigned
from app.physician.schemas import (
    ClinicalNoteIn,
    DiagnosisIn,
    DiagnosisUpdateIn,
    DiscontinueIn,
    PrescriptionIn,
    PrescriptionUpdateIn,
    SavedRecord,
    TreatmentPlanIn,
    TreatmentPlanUpdateIn,
)


def _iso(value: date | None) -> str | None:
    return value.isoformat() if value else None


def _saved(result: dict, key: str) -> SavedRecord:
    return SavedRecord(key=result[key], revision=result.get("revision", 1))


async def add_diagnosis(user: CurrentUser, patient_id: int, body: DiagnosisIn) -> SavedRecord:
    await require_assigned(user, patient_id)
    result = await rpc.call(
        "physician_add_diagnosis",
        {
            "p_actor_user_id": int(user.user_id), "p_patient_id": int(patient_id),
            "p_condition": body.condition_text, "p_icd_code": body.icd_code, "p_status": body.status,
            "p_note": body.note, "p_proposal_id": body.proposal_id,
        },
        "diagnosis_key",
    )
    return _saved(result, "diagnosis_key")


async def update_diagnosis(user: CurrentUser, diagnosis_key: int, body: DiagnosisUpdateIn) -> SavedRecord:
    result = await rpc.call(
        "physician_update_diagnosis",
        {
            "p_actor_user_id": int(user.user_id), "p_diagnosis_key": int(diagnosis_key),
            "p_condition": body.condition_text, "p_icd_code": body.icd_code, "p_status": body.status,
            "p_note": body.note, "p_proposal_id": body.proposal_id,
        },
        "diagnosis_key", "revision",
    )
    return _saved(result, "diagnosis_key")


async def create_prescription(user: CurrentUser, patient_id: int, body: PrescriptionIn) -> SavedRecord:
    await require_assigned(user, patient_id)
    result = await rpc.call(
        "physician_create_prescription",
        {
            "p_actor_user_id": int(user.user_id), "p_patient_id": int(patient_id),
            "p_medication": body.medication, "p_dosage": body.dosage, "p_frequency": body.frequency,
            "p_instructions": body.instructions, "p_start_date": _iso(body.start_date),
            "p_end_date": _iso(body.end_date), "p_proposal_id": body.proposal_id,
        },
        "prescription_key",
    )
    return _saved(result, "prescription_key")


async def update_prescription(user: CurrentUser, prescription_key: int, body: PrescriptionUpdateIn) -> SavedRecord:
    result = await rpc.call(
        "physician_update_prescription",
        {
            "p_actor_user_id": int(user.user_id), "p_prescription_key": int(prescription_key),
            "p_medication": body.medication, "p_dosage": body.dosage, "p_frequency": body.frequency,
            "p_instructions": body.instructions, "p_end_date": _iso(body.end_date),
        },
        "prescription_key", "revision",
    )
    return _saved(result, "prescription_key")


async def discontinue_prescription(user: CurrentUser, prescription_key: int, body: DiscontinueIn) -> SavedRecord:
    result = await rpc.call(
        "physician_discontinue_prescription",
        {
            "p_actor_user_id": int(user.user_id), "p_prescription_key": int(prescription_key),
            "p_reason": body.reason,
        },
        "prescription_key", "revision",
    )
    return _saved(result, "prescription_key")


async def create_treatment_plan(user: CurrentUser, patient_id: int, body: TreatmentPlanIn) -> SavedRecord:
    await require_assigned(user, patient_id)
    result = await rpc.call(
        "physician_create_treatment_plan",
        {
            "p_actor_user_id": int(user.user_id), "p_patient_id": int(patient_id), "p_title": body.title,
            "p_goals": body.goals, "p_plan_text": body.plan_text, "p_review_date": _iso(body.review_date),
            "p_proposal_id": body.proposal_id,
        },
        "plan_key",
    )
    return _saved(result, "plan_key")


async def update_treatment_plan(user: CurrentUser, plan_key: int, body: TreatmentPlanUpdateIn) -> SavedRecord:
    result = await rpc.call(
        "physician_update_treatment_plan",
        {
            "p_actor_user_id": int(user.user_id), "p_plan_key": int(plan_key), "p_title": body.title,
            "p_goals": body.goals, "p_plan_text": body.plan_text, "p_review_date": _iso(body.review_date),
            "p_status": body.status,
        },
        "plan_key", "revision",
    )
    return _saved(result, "plan_key")


async def add_clinical_note(user: CurrentUser, patient_id: int, body: ClinicalNoteIn) -> SavedRecord:
    await require_assigned(user, patient_id)
    result = await rpc.call(
        "physician_add_clinical_note",
        {
            "p_actor_user_id": int(user.user_id), "p_patient_id": int(patient_id),
            "p_note_type": body.note_type, "p_body": body.body, "p_appointment_id": body.appointment_id,
            "p_proposal_id": body.proposal_id,
        },
        "note_id",
    )
    return _saved(result, "note_id")
