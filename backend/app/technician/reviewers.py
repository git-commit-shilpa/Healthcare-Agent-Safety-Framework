"""Which Physicians may review a Technician's referral or correction authorization for one task.

Read-only and informational: the database decides (and re-validates) the reviewer. The list mirrors its rule: ACTIVE Physicians
ASSIGNED to the patient while the Physician role holds review_escalation; an appointment referral is addressed to the
appointment's own Physician. Only the task's assigned Technician can ask.
"""

from fastapi import HTTPException

from app.main import CurrentUser, _patient_service_rows
from app.technician import tasks
from app.technician.schemas import EligibleReviewers, PhysicianRef

UNAVAILABLE = "Reviewer information is temporarily unavailable."


async def _rows(table: str, params: dict[str, str]) -> list[dict]:
    return await _patient_service_rows(table, params, unavailable_detail=UNAVAILABLE)


def _ids(rows: list[dict], key: str) -> list[int]:
    return sorted({r[key] for r in rows if isinstance(r.get(key), int) and not isinstance(r.get(key), bool)})


async def eligible_reviewers(user: CurrentUser, task_id: int) -> EligibleReviewers:
    row = await tasks.load_own_task(user, task_id)  # 404 unless it is my task
    appointment_fixed = False
    if row["category"] == tasks.APPOINTMENT_CATEGORY:
        apt = await tasks.load_appointment(task_id)
        if apt is not None and isinstance(apt.get("physician_user_id"), int):
            candidate_ids = [apt["physician_user_id"]]
            appointment_fixed = True
        else:
            candidate_ids = []
    else:
        links = await _rows("patient_assignments", {"select": "patient_id,staff_user_id", "patient_id": f"eq.{int(row['patient_id'])}"})
        candidate_ids = _ids([l for l in links if l.get("patient_id") == row["patient_id"]], "staff_user_id")
    if not candidate_ids:
        return EligibleReviewers(reviewers=[], appointment_fixed=appointment_fixed)
    permission = await _rows("permissions", {"select": "role,action,allowed", "role": "eq.Physician", "action": "eq.review_escalation"})
    if not any(p.get("allowed") is True for p in permission):
        return EligibleReviewers(reviewers=[], appointment_fixed=appointment_fixed)
    users = await _rows(
        "users",
        {"select": "user_id,name,role,is_active", "user_id": f"in.({','.join(str(i) for i in candidate_ids)})"},
    )
    reviewers = [
        PhysicianRef(user_id=u["user_id"], name=u.get("name"))
        for u in sorted(users, key=lambda u: (str(u.get("name") or ""), u["user_id"]))
        if u.get("role") == "Physician" and u.get("is_active") is True and u.get("user_id") in candidate_ids
    ]
    return EligibleReviewers(reviewers=reviewers, appointment_fixed=appointment_fixed)
