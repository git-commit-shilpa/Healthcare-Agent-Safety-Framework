"""Technician-owned patient-Physician assignments (patient_assignments_workflow migration).

Reads are scoped to the caller's own patients (their own patient_assignments rows). Every write is a
service-role RPC that re-checks the Technician role, the permission row, the patient link, the reason and
the Physician's active status, and writes history + audit in the same transaction. Reassigning or revoking is never
blocked by active work: the database cancels the removed Physician's unfinished appointments and moves or returns
their pending approvals in the same transaction. Nothing here is reachable by Patients, Physicians, Admins or the AI.
"""

from typing import Any

from fastapi import HTTPException

from app.main import CurrentUser, _patient_service_rows
from app.technician import service
from app.technician.rpc import call_rpc
from app.technician.schemas import (
    AssignmentChangeRequest,
    AssignmentHistoryEntry,
    AssignmentOverview,
    AssignmentPatient,
    AssignmentResult,
    PhysicianRef,
    ReassignRequest,
)

UNAVAILABLE = "Assignment data is temporarily unavailable."


def _ids(rows: list[dict[str, Any]], key: str) -> list[int]:
    return sorted({r[key] for r in rows if isinstance(r.get(key), int) and not isinstance(r.get(key), bool)})


def _in(ids: list[int]) -> str:
    return f"in.({','.join(str(i) for i in ids)})"


async def overview(user: CurrentUser) -> AssignmentOverview:
    patient_ids = await service._assigned_patient_ids(user)
    physicians = await _patient_service_rows(
        "users", {"select": "user_id,name", "role": "eq.Physician", "is_active": "eq.true"},
        unavailable_detail=UNAVAILABLE,
    )
    options = [PhysicianRef(user_id=r["user_id"], name=r.get("name")) for r in physicians if isinstance(r.get("user_id"), int)]
    if not patient_ids:
        return AssignmentOverview(patients=[], physicians=options)
    patients = await _patient_service_rows(
        "patients", {"select": "patient_id,user_id", "patient_id": _in(patient_ids)}, unavailable_detail=UNAVAILABLE)
    links = await _patient_service_rows(
        "patient_assignments", {"select": "patient_id,staff_user_id", "patient_id": _in(patient_ids)},
        unavailable_detail=UNAVAILABLE)
    staff = _ids(links, "staff_user_id")
    staff_rows = await _patient_service_rows(
        "users", {"select": "user_id,name,role,is_active", "user_id": _in(staff)}, unavailable_detail=UNAVAILABLE
    ) if staff else []
    doctors = {r["user_id"]: r for r in staff_rows if r.get("role") == "Physician"}  # Technician/other links stay hidden
    names = await service._patient_names(_ids(patients, "user_id"))
    result = []
    for patient in sorted(patients, key=lambda p: p["patient_id"]):
        assigned = [
            PhysicianRef(user_id=l["staff_user_id"], name=doctors[l["staff_user_id"]].get("name"),
                         is_active=doctors[l["staff_user_id"]].get("is_active") is True)
            for l in links
            if l.get("patient_id") == patient["patient_id"] and l.get("staff_user_id") in doctors
        ]
        result.append(AssignmentPatient(patient_id=patient["patient_id"], name=names.get(patient.get("user_id")), physicians=assigned))
    return AssignmentOverview(patients=result, physicians=options)


async def history(user: CurrentUser, patient_id: int) -> list[AssignmentHistoryEntry]:
    if patient_id not in await service._assigned_patient_ids(user):
        raise HTTPException(status_code=404, detail="Patient not found.")  # same answer for unknown and not-mine
    rows = await _patient_service_rows(
        "patient_assignment_history",
        {"select": "history_id,patient_id,physician_user_id,action,source,actor_user_id,reason,created_at",
         "patient_id": f"eq.{int(patient_id)}", "order": "history_id.desc", "limit": "100"},
        unavailable_detail=UNAVAILABLE,
    )
    rows = [r for r in rows if r.get("patient_id") == patient_id]
    user_ids = sorted(set(_ids(rows, "physician_user_id")) | set(_ids(rows, "actor_user_id")))
    named = await _patient_service_rows(
        "users", {"select": "user_id,name", "user_id": _in(user_ids)}, unavailable_detail=UNAVAILABLE
    ) if user_ids else []
    names = {r["user_id"]: r.get("name") for r in named}
    return [
        AssignmentHistoryEntry(
            history_id=r["history_id"], action=r["action"], source=r["source"],
            physician_name=names.get(r["physician_user_id"]),
            actor_name=names.get(r.get("actor_user_id")), reason=r.get("reason"), created_at=r.get("created_at"),
        )
        for r in rows
    ]


async def assign(user: CurrentUser, body: AssignmentChangeRequest) -> AssignmentResult:
    result = await call_rpc("technician_assign_physician", {
        "p_actor": user.user_id, "p_patient": body.patient_id, "p_physician": body.physician_id, "p_reason": body.reason})
    return AssignmentResult(status=result.get("status", "assigned"))


def _count(result: dict[str, Any], key: str) -> int:
    value = result.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0


def _changes(result: dict[str, Any]) -> dict[str, int]:
    return {key: _count(result, key) for key in ("appointments_cancelled", "approvals_transferred", "approvals_returned")}


async def reassign(user: CurrentUser, body: ReassignRequest) -> AssignmentResult:
    result = await call_rpc("technician_reassign_physician", {
        "p_actor": user.user_id, "p_patient": body.patient_id, "p_from": body.from_physician_id,
        "p_to": body.to_physician_id, "p_reason": body.reason})
    return AssignmentResult(status=result.get("status", "reassigned"), **_changes(result))


async def revoke(user: CurrentUser, body: AssignmentChangeRequest) -> AssignmentResult:
    result = await call_rpc("technician_revoke_physician", {
        "p_actor": user.user_id, "p_patient": body.patient_id, "p_physician": body.physician_id, "p_reason": body.reason})
    return AssignmentResult(status=result.get("status", "revoked"), **_changes(result))
