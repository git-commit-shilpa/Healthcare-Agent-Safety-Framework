"""Prescriptions & Follow-ups, Physician side (care_plans migration).

Every write is one database function that re-checks the Physician, their permissions and the patient assignment,
appends an immutable revision and audits it. The Physician's id always comes from the verified user. A care plan is only
ever visible to the patient once it is reviewed AND published (see app/patient_care.py). Nothing here touches
appointments: a follow-up recommendation is advice, never a booking.
"""

import json
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.main import CurrentUser
from app.physician import rpc
from app.physician.patients import _record_access, in_list, is_int, require_assigned, rows
from app.physician.schemas import _Optionals, _Strict

TimePreference = Literal["Any", "Morning", "Afternoon", "Evening"]
STATUS_RANK = {"Draft": 0, "Reviewed": 1, "Published": 2}


class CareMedicationIn(_Optionals):
    prescription_id: int | None = Field(default=None, gt=0)  # an existing medication carried forward
    medication: str = Field(min_length=2, max_length=200)
    strength: str | None = Field(default=None, max_length=100)
    dosage: str = Field(min_length=1, max_length=200)
    route: str | None = Field(default=None, max_length=100)
    frequency: str = Field(min_length=1, max_length=200)
    duration: str | None = Field(default=None, max_length=100)
    instructions: str | None = Field(default=None, max_length=1000)  # patient-facing
    discontinue_reason: str | None = Field(default=None, min_length=5, max_length=500)


class CarePlanIn(_Optionals):
    appointment_id: int | None = Field(default=None, gt=0)  # the consultation this plan follows
    plan_key: int | None = Field(default=None, gt=0)  # set to save a new revision of an existing plan
    follow_up_date: date | None = None
    follow_up_time_pref: TimePreference | None = None
    follow_up_reason: str | None = Field(default=None, max_length=500)
    recommended_tests: str | None = Field(default=None, max_length=2000)
    lifestyle_suggestions: str | None = Field(default=None, max_length=2000)
    precautions: str | None = Field(default=None, max_length=2000)
    patient_instructions: str | None = Field(default=None, max_length=2000)  # patient-facing
    internal_note: str | None = Field(default=None, max_length=2000)  # Physician only
    medications: list[CareMedicationIn] = Field(default_factory=list, max_length=20)

    @field_validator("follow_up_date")
    @classmethod
    def _not_past(cls, value: date | None) -> date | None:
        if value is not None and value < date.today():
            raise ValueError("The follow-up date cannot be in the past.")
        return value


class CarePlanSaved(BaseModel):
    care_plan_id: int
    plan_key: int
    revision: int
    status: str


class CareMedication(BaseModel):
    prescription_id: int
    prescription_key: int
    revision: int
    medication: str
    strength: str | None = None
    dosage: str
    route: str | None = None
    frequency: str
    duration: str | None = None
    instructions: str | None = None
    status: str
    discontinue_reason: str | None = None


class CarePlanRevision(BaseModel):
    care_plan_id: int
    plan_key: int
    revision: int
    status: str  # Draft | Reviewed | Published
    appointment_id: int | None = None
    follow_up_date: str | None = None
    follow_up_time_pref: str | None = None
    follow_up_reason: str | None = None
    recommended_tests: str | None = None
    lifestyle_suggestions: str | None = None
    precautions: str | None = None
    patient_instructions: str | None = None
    internal_note: str | None = None
    created_at: str | None = None
    reviewed_at: str | None = None
    published_at: str | None = None
    medications: list[CareMedication]


class CarePlanStep(BaseModel):
    care_plan_id: int
    status: str


def _payload(user: CurrentUser, patient_id: int, body: CarePlanIn) -> dict[str, Any]:
    meds = [
        {k: v for k, v in m.model_dump().items() if v is not None}
        for m in body.medications
    ]
    return {
        "p_actor_user_id": int(user.user_id), "p_patient_id": int(patient_id), "p_appointment_id": body.appointment_id,
        "p_plan_key": body.plan_key, "p_follow_up_date": body.follow_up_date.isoformat() if body.follow_up_date else None,
        "p_follow_up_time_pref": body.follow_up_time_pref, "p_follow_up_reason": body.follow_up_reason,
        "p_recommended_tests": body.recommended_tests, "p_lifestyle": body.lifestyle_suggestions,
        "p_precautions": body.precautions, "p_patient_instructions": body.patient_instructions,
        "p_internal_note": body.internal_note, "p_medications": json.loads(json.dumps(meds)),
    }


async def save(user: CurrentUser, patient_id: int, body: CarePlanIn) -> CarePlanSaved:
    await require_assigned(user, patient_id)
    result = await rpc.call("physician_save_care_plan", _payload(user, patient_id, body), "care_plan_id", "plan_key", "revision")
    return CarePlanSaved(
        care_plan_id=result["care_plan_id"], plan_key=result["plan_key"], revision=result["revision"],
        status=result.get("status", "Draft"),
    )


async def advance(user: CurrentUser, care_plan_id: int, event: Literal["reviewed", "published"]) -> CarePlanStep:
    result = await rpc.call(
        "physician_advance_care_plan",
        {"p_actor_user_id": int(user.user_id), "p_care_plan_id": int(care_plan_id), "p_event": event},
        "care_plan_id", "status",
    )
    return CarePlanStep(care_plan_id=result["care_plan_id"], status=result["status"])


async def load_medications(care_plan_ids: list[int]) -> dict[int, list[dict[str, Any]]]:
    """Medication revisions linked to each care plan revision (service role; callers decide who may see them)."""
    if not care_plan_ids:
        return {}
    links = await rows(
        "care_plan_prescriptions", {"select": "care_plan_id,prescription_id", "care_plan_id": in_list(care_plan_ids)}
    )
    ids = sorted({l["prescription_id"] for l in links if is_int(l.get("prescription_id"))})
    meds = (
        await rows("patient_prescriptions", {"select": "*", "prescription_id": in_list(ids)}) if ids else []
    )
    by_id = {m["prescription_id"]: m for m in meds if is_int(m.get("prescription_id"))}
    grouped: dict[int, list[dict[str, Any]]] = {}
    for link in links:
        med = by_id.get(link.get("prescription_id"))
        if med is not None and link.get("care_plan_id") in set(care_plan_ids):
            grouped.setdefault(link["care_plan_id"], []).append(med)
    for meds_list in grouped.values():
        meds_list.sort(key=lambda m: m["prescription_id"])
    return grouped


def medication_out(row: dict[str, Any], *, include_reason: bool) -> CareMedication:
    return CareMedication(
        prescription_id=row["prescription_id"], prescription_key=row["prescription_key"], revision=row["revision"],
        medication=row["medication"], strength=row.get("strength"), dosage=row["dosage"], route=row.get("route"),
        frequency=row["frequency"], duration=row.get("duration_text"), instructions=row.get("instructions"),
        status=row["status"], discontinue_reason=row.get("discontinue_reason") if include_reason else None,
    )


async def status_events(care_plan_ids: list[int]) -> dict[int, dict[str, str]]:
    if not care_plan_ids:
        return {}
    found = await rows(
        "care_plan_status_log", {"select": "care_plan_id,event,created_at", "care_plan_id": in_list(care_plan_ids)}
    )
    events: dict[int, dict[str, str]] = {}
    for row in found:
        if is_int(row.get("care_plan_id")) and row.get("event") in ("reviewed", "published"):
            events.setdefault(row["care_plan_id"], {})[row["event"]] = row.get("created_at")
    return events


def status_of(events: dict[str, str]) -> str:
    return "Published" if "published" in events else "Reviewed" if "reviewed" in events else "Draft"


async def list_for_patient(user: CurrentUser, patient_id: int) -> list[CarePlanRevision]:
    """Every revision (newest first) with its status, medications and the Physician-only note. Audited read."""
    await require_assigned(user, patient_id)
    await _record_access(user, patient_id, "history")
    plans = await rows(
        "care_plans", {"select": "*", "patient_id": f"eq.{int(patient_id)}", "order": "plan_key.desc,revision.desc"}
    )
    plans = [p for p in plans if p.get("patient_id") == int(patient_id) and is_int(p.get("care_plan_id"))]
    ids = [p["care_plan_id"] for p in plans]
    meds = await load_medications(ids)
    events = await status_events(ids)
    return [
        CarePlanRevision(
            care_plan_id=p["care_plan_id"], plan_key=p["plan_key"], revision=p["revision"],
            status=status_of(events.get(p["care_plan_id"], {})), appointment_id=p.get("appointment_id"),
            follow_up_date=p.get("follow_up_date"), follow_up_time_pref=p.get("follow_up_time_pref"),
            follow_up_reason=p.get("follow_up_reason"), recommended_tests=p.get("recommended_tests"),
            lifestyle_suggestions=p.get("lifestyle_suggestions"), precautions=p.get("precautions"),
            patient_instructions=p.get("patient_instructions"), internal_note=p.get("internal_note"),
            created_at=p.get("created_at"),
            reviewed_at=events.get(p["care_plan_id"], {}).get("reviewed"),
            published_at=events.get(p["care_plan_id"], {}).get("published"),
            medications=[medication_out(m, include_reason=True) for m in meds.get(p["care_plan_id"], [])],
        )
        for p in plans
    ]
