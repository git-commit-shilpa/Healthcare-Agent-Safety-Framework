"""Prescriptions & Follow-ups, Patient side (served by the Physician package, which owns the care plan data): read-only, own published information only.

The patient is identified from the verified account (patients.user_id), never from the request. Only care plan revisions that
have a 'published' event are returned. Selected columns are explicit: internal_note and discontinue reasons are never read,
and drafts/reviewed-but-unpublished revisions are never queried into the response. There is no write endpoint, and a
follow-up recommendation never creates or confirms an appointment (the patient requests one through the normal workflow).
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.main import CurrentUser, require_patient
from app.physician.care_plans import CareMedication, medication_out, load_medications
from app.readiness import require_ready
from app.physician.patients import in_list, is_int, rows

router = APIRouter(prefix="/api/patient", tags=["patient-care-plan"])

_PLAN_COLUMNS = (
    "care_plan_id,plan_key,revision,patient_id,appointment_id,physician_user_id,follow_up_date,follow_up_time_pref,"
    "follow_up_reason,recommended_tests,lifestyle_suggestions,precautions,patient_instructions,created_at"
)  # deliberately NOT internal_note


class PatientMedication(BaseModel):
    medication: str
    strength: str | None = None
    dosage: str
    route: str | None = None
    frequency: str
    duration: str | None = None
    instructions: str | None = None
    status: str  # Active | Discontinued


class PatientCarePlan(BaseModel):
    plan_key: int
    revision: int
    published_at: str | None = None
    physician_id: int
    physician_name: str | None = None
    follow_up_date: str | None = None
    follow_up_time_pref: str | None = None
    follow_up_reason: str | None = None
    recommended_tests: str | None = None
    lifestyle_suggestions: str | None = None
    precautions: str | None = None
    patient_instructions: str | None = None
    medications: list[PatientMedication]


class MedicationHistoryEntry(PatientMedication):
    prescription_key: int
    revision: int
    published_at: str | None = None


class PatientCareOverview(BaseModel):
    plans: list[PatientCarePlan]
    medication_history: list[MedicationHistoryEntry]


def _patient_med(m: CareMedication) -> dict[str, Any]:
    return {
        "medication": m.medication, "strength": m.strength, "dosage": m.dosage, "route": m.route,
        "frequency": m.frequency, "duration": m.duration, "instructions": m.instructions, "status": m.status,
    }


async def _own_patient_id(user: CurrentUser) -> int | None:
    found = await rows("patients", {"select": "patient_id,user_id", "user_id": f"eq.{int(user.user_id)}", "limit": "2"})
    mine = [r for r in found if r.get("user_id") == int(user.user_id) and is_int(r.get("patient_id"))]
    return mine[0]["patient_id"] if len(mine) == 1 else None


@router.get("/care-plan", response_model=PatientCareOverview)
async def my_care_plan(user: Annotated[CurrentUser, Depends(require_patient)]) -> PatientCareOverview:
    await require_ready("physician")
    patient_id = await _own_patient_id(user)
    if patient_id is None:
        return PatientCareOverview(plans=[], medication_history=[])
    plans = await rows(
        "care_plans", {"select": _PLAN_COLUMNS, "patient_id": f"eq.{patient_id}", "order": "plan_key.desc,revision.desc"}
    )
    plans = [p for p in plans if p.get("patient_id") == patient_id and is_int(p.get("care_plan_id"))]
    published = (
        await rows(
            "care_plan_status_log",
            {"select": "care_plan_id,event,created_at", "event": "eq.published", "care_plan_id": in_list([p["care_plan_id"] for p in plans])},
        )
        if plans else []
    )
    published_at = {r["care_plan_id"]: r.get("created_at") for r in published if r.get("event") == "published"}
    plans = [p for p in plans if p["care_plan_id"] in published_at]  # drafts and unpublished reviews never leave here
    if not plans:
        return PatientCareOverview(plans=[], medication_history=[])

    meds = await load_medications([p["care_plan_id"] for p in plans])
    physician_ids = sorted({p["physician_user_id"] for p in plans if is_int(p.get("physician_user_id"))})
    named = await rows("users", {"select": "user_id,name", "user_id": in_list(physician_ids)}) if physician_ids else []
    names = {r["user_id"]: r.get("name") for r in named}

    latest_by_key: dict[int, dict[str, Any]] = {}
    for p in plans:  # newest revision first
        latest_by_key.setdefault(p["plan_key"], p)
    current = [
        PatientCarePlan(
            plan_key=p["plan_key"], revision=p["revision"], published_at=published_at[p["care_plan_id"]],
            physician_id=p["physician_user_id"], physician_name=names.get(p["physician_user_id"]),
            follow_up_date=p.get("follow_up_date"), follow_up_time_pref=p.get("follow_up_time_pref"),
            follow_up_reason=p.get("follow_up_reason"), recommended_tests=p.get("recommended_tests"),
            lifestyle_suggestions=p.get("lifestyle_suggestions"), precautions=p.get("precautions"),
            patient_instructions=p.get("patient_instructions"),
            medications=[PatientMedication(**_patient_med(medication_out(m, include_reason=False))) for m in meds.get(p["care_plan_id"], [])],
        )
        for p in latest_by_key.values()
    ]

    history: dict[int, MedicationHistoryEntry] = {}
    for p in plans:  # every medication revision that was part of a PUBLISHED plan, once
        for m in meds.get(p["care_plan_id"], []):
            entry = medication_out(m, include_reason=False)
            history.setdefault(
                m["prescription_id"],
                MedicationHistoryEntry(**_patient_med(entry), prescription_key=m["prescription_key"], revision=m["revision"],
                                       published_at=published_at[p["care_plan_id"]]),
            )
    ordered = sorted(history.values(), key=lambda h: (h.prescription_key, h.revision), reverse=True)
    return PatientCareOverview(plans=current, medication_history=ordered)
