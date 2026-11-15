"""Assigned patients and their medical history.

The backend uses the service-role key, so RLS does not apply to it: every read here is scoped
in code by the caller's verified user id and their live rows in patient_assignments. Unknown
and unassigned patients are indistinguishable (404 "Patient not found.").
"""

from typing import Any

from fastapi import HTTPException

from app.main import CurrentUser, _insert_chat_audit, _patient_service_rows
from app.physician import rpc
from app.physician.schemas import (
    AssignedPatient,
    ClinicalNote,
    Diagnosis,
    PatientAppointment,
    PatientHistory,
    Prescription,
    RevisionHistory,
    TreatmentPlan,
)
from app.scheduling import service as scheduling

UNAVAILABLE = "Patient records are temporarily unavailable."
PATIENT_NOT_FOUND = "Patient not found."
_PATIENT_COLUMNS = "patient_id,user_id,age,medical_condition,treatment"


def is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def in_list(ids: list[int]) -> str:
    return f"in.({','.join(str(int(i)) for i in ids)})"


async def rows(table: str, params: dict[str, str]) -> list[dict[str, Any]]:
    return await _patient_service_rows(table, params, unavailable_detail=UNAVAILABLE)


async def assigned_patient_ids(user: CurrentUser) -> list[int]:
    found = await rows(
        "patient_assignments", {"select": "patient_id", "staff_user_id": f"eq.{int(user.user_id)}"}
    )
    return sorted({r["patient_id"] for r in found if is_int(r.get("patient_id"))})


async def is_assigned(user: CurrentUser, patient_id: int) -> bool:
    found = await rows(
        "patient_assignments",
        {
            "select": "patient_id",
            "staff_user_id": f"eq.{int(user.user_id)}",
            "patient_id": f"eq.{int(patient_id)}",
            "limit": "1",
        },
    )
    return bool(found)


async def require_assigned(user: CurrentUser, patient_id: int) -> None:
    """404 for a patient the caller is not assigned to. The denied attempt is audited (ids only)."""
    if not await is_assigned(user, patient_id):
        await _insert_chat_audit(user, "physician.patient.access_denied", {"patient_id": int(patient_id)})
        raise HTTPException(status_code=404, detail=PATIENT_NOT_FOUND)


async def patient_names(patient_rows: list[dict[str, Any]]) -> dict[int, str]:
    """patient_id -> name. Call only with rows that already passed the assignment check."""
    user_ids = sorted({r["user_id"] for r in patient_rows if is_int(r.get("user_id"))})
    if not user_ids:
        return {}
    users = await rows("users", {"select": "user_id,name", "user_id": in_list(user_ids)})
    by_user = {u["user_id"]: u["name"] for u in users if isinstance(u.get("name"), str)}
    return {r["patient_id"]: by_user[r["user_id"]] for r in patient_rows if r.get("user_id") in by_user}


async def names_for(patient_ids: list[int]) -> dict[int, str]:
    clean = sorted({i for i in patient_ids if is_int(i)})
    if not clean:
        return {}
    found = await rows("patients", {"select": "patient_id,user_id", "patient_id": in_list(clean)})
    return await patient_names([r for r in found if r.get("patient_id") in set(clean)])


def _patient(row: dict[str, Any], names: dict[int, str]) -> AssignedPatient:
    return AssignedPatient(
        patient_id=row["patient_id"],
        name=names.get(row["patient_id"]),
        age=row.get("age") if is_int(row.get("age")) else None,
        medical_condition=row.get("medical_condition"),
        treatment=row.get("treatment"),
    )


async def list_patients(user: CurrentUser) -> list[AssignedPatient]:
    ids = await assigned_patient_ids(user)
    if not ids:
        return []
    found = await rows(
        "patients", {"select": _PATIENT_COLUMNS, "patient_id": in_list(ids), "order": "patient_id.asc"}
    )
    allowed = set(ids)
    found = [r for r in found if r.get("patient_id") in allowed]  # defence in depth
    names = await patient_names(found)
    return [_patient(r, names) for r in found]


async def load_patient_row(patient_id: int) -> dict[str, Any]:
    """The patients row. The caller MUST have passed require_assigned() first."""
    found = await rows(
        "patients", {"select": _PATIENT_COLUMNS, "patient_id": f"eq.{int(patient_id)}", "limit": "1"}
    )
    if not found or found[0].get("patient_id") != int(patient_id):
        raise HTTPException(status_code=404, detail=PATIENT_NOT_FOUND)
    return found[0]


async def _record_access(user: CurrentUser, patient_id: int, scope: str) -> None:
    """Audit the read in the database. If it cannot be recorded, nothing is shown."""
    await rpc.call(
        "physician_record_access",
        {"p_actor_user_id": int(user.user_id), "p_patient_id": int(patient_id), "p_scope": scope},
        "patient_id",
    )


async def get_patient(user: CurrentUser, patient_id: int) -> AssignedPatient:
    await require_assigned(user, patient_id)
    await _record_access(user, patient_id, "detail")
    row = await load_patient_row(patient_id)
    return _patient(row, await patient_names([row]))


def latest_revisions(found: list[dict[str, Any]], key: str) -> list[tuple[dict[str, Any], int]]:
    """(newest revision, number of revisions) per record key, newest record first."""
    grouped: dict[int, list[dict[str, Any]]] = {}
    for row in found:
        if is_int(row.get(key)) and is_int(row.get("revision")):
            grouped.setdefault(row[key], []).append(row)
    latest = [(max(group, key=lambda r: r["revision"]), len(group)) for group in grouped.values()]
    return sorted(latest, key=lambda item: item[0][key], reverse=True)


async def _clinical_rows(table: str, patient_id: int, order: str) -> list[dict[str, Any]]:
    found = await rows(table, {"select": "*", "patient_id": f"eq.{int(patient_id)}", "order": order})
    return [r for r in found if r.get("patient_id") == int(patient_id)]


def _flags(row: dict[str, Any], user: CurrentUser) -> dict[str, Any]:
    return {
        "recorded_by_me": row.get("physician_user_id") == int(user.user_id),
        "from_ai_draft": row.get("source_proposal_id") is not None,
        "created_at": row.get("created_at"),
    }


async def authoritative_prescriptions(found: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Official prescription revisions only. A revision written by a care plan DRAFT (draft_of_care_plan_id set) is official
    once a care plan containing it is published; legacy direct prescriptions are official immediately. Mirrors
    hasf_private.prescription_is_authoritative, so unpublished drafts, edits and discontinuations never reach the Physician's
    history or the AI context."""
    tagged = [r for r in found if is_int(r.get("draft_of_care_plan_id")) and is_int(r.get("prescription_id"))]
    if not tagged:
        return found
    ids = [r["prescription_id"] for r in tagged]
    links = await rows("care_plan_prescriptions", {"select": "care_plan_id,prescription_id", "prescription_id": in_list(ids)})
    plan_ids = sorted({r["draft_of_care_plan_id"] for r in tagged} | {l["care_plan_id"] for l in links if is_int(l.get("care_plan_id"))})
    events = await rows("care_plan_status_log", {"select": "care_plan_id,event", "event": "eq.published", "care_plan_id": in_list(plan_ids)})
    published = {e["care_plan_id"] for e in events if e.get("event") == "published"}
    official = {r["prescription_id"] for r in tagged if r["draft_of_care_plan_id"] in published}
    official |= {l["prescription_id"] for l in links if l.get("care_plan_id") in published}
    return [r for r in found if r["prescription_id"] in official or r not in tagged]


async def load_clinical(
    user: CurrentUser, patient_id: int, include_revisions: bool = False
) -> dict[str, Any]:
    """Current diagnoses, prescriptions, plans and all notes. Assignment must be checked first.
    With include_revisions the result also carries every revision under "all_revisions"."""
    diagnoses = await _clinical_rows("patient_diagnoses", patient_id, "diagnosis_key.desc,revision.desc")
    prescriptions = await authoritative_prescriptions(
        await _clinical_rows("patient_prescriptions", patient_id, "prescription_key.desc,revision.desc")
    )
    plans = await _clinical_rows("treatment_plans", patient_id, "plan_key.desc,revision.desc")
    notes = await _clinical_rows("clinical_notes", patient_id, "note_id.desc")
    def diagnosis(r: dict[str, Any], count: int) -> Diagnosis:
        return Diagnosis(
            diagnosis_key=r["diagnosis_key"], revision=r["revision"], condition_text=r["condition_text"],
            icd_code=r.get("icd_code"), status=r["status"], note=r.get("note"), revisions=count, **_flags(r, user),
        )

    def prescription(r: dict[str, Any], count: int) -> Prescription:
        return Prescription(
            prescription_key=r["prescription_key"], revision=r["revision"], medication=r["medication"],
            dosage=r["dosage"], frequency=r["frequency"], instructions=r.get("instructions"),
            start_date=r.get("start_date"), end_date=r.get("end_date"), status=r["status"],
            discontinue_reason=r.get("discontinue_reason"), revisions=count, **_flags(r, user),
        )

    def plan(r: dict[str, Any], count: int) -> TreatmentPlan:
        return TreatmentPlan(
            plan_key=r["plan_key"], revision=r["revision"], title=r["title"], goals=r.get("goals"),
            plan_text=r["plan_text"], review_date=r.get("review_date"), status=r["status"],
            revisions=count, **_flags(r, user),
        )

    def every(found: list[dict[str, Any]], key: str, build) -> list[Any]:
        usable = [r for r in found if is_int(r.get(key)) and is_int(r.get("revision"))]
        counts: dict[int, int] = {}
        for r in usable:
            counts[r[key]] = counts.get(r[key], 0) + 1
        usable.sort(key=lambda r: (r[key], r["revision"]), reverse=True)
        return [build(r, counts[r[key]]) for r in usable]

    result: dict[str, Any] = {
        "diagnoses": [diagnosis(r, n) for r, n in latest_revisions(diagnoses, "diagnosis_key")],
        "prescriptions": [prescription(r, n) for r, n in latest_revisions(prescriptions, "prescription_key")],
        "treatment_plans": [plan(r, n) for r, n in latest_revisions(plans, "plan_key")],
        "notes": [
            ClinicalNote(
                note_id=r["note_id"], note_type=r["note_type"], body=r["body"],
                appointment_id=r.get("appointment_id"), **_flags(r, user),
            )
            for r in notes
        ],
    }
    if include_revisions:
        result["all_revisions"] = RevisionHistory(
            diagnoses=every(diagnoses, "diagnosis_key", diagnosis),
            prescriptions=every(prescriptions, "prescription_key", prescription),
            treatment_plans=every(plans, "plan_key", plan),
        )
    return result


async def get_history(user: CurrentUser, patient_id: int, include_revisions: bool = False) -> PatientHistory:
    await require_assigned(user, patient_id)
    await _record_access(user, patient_id, "history")
    row = await load_patient_row(patient_id)
    clinical = await load_clinical(user, patient_id, include_revisions)
    appointments = await rows(
        "appointments",
        {
            "select": "appointment_id,patient_id,physician_user_id,starts_at,physician_timezone,status",
            "patient_id": f"eq.{int(patient_id)}",
            "physician_user_id": f"eq.{int(user.user_id)}",
            "order": "starts_at.desc",
            "limit": "50",
        },
    )
    return PatientHistory(
        patient=_patient(row, await patient_names([row])),
        appointments=[
            PatientAppointment(
                appointment_id=a["appointment_id"], starts_at=scheduling.utc_iso(a["starts_at"]),
                local_label=scheduling.local_label(a["starts_at"], a.get("physician_timezone")),
                status=a["status"],
            )
            for a in appointments
            if a.get("patient_id") == int(patient_id) and a.get("physician_user_id") == int(user.user_id)
        ],
        **clinical,
    )
