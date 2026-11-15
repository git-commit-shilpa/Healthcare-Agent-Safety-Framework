"""Technician referrals and patient correction requests waiting for this Physician.

Follows the Physician approval contract:
  * the inbox is driven by `approvals` rows whose reviewer_id is the signed-in Physician;
  * an ai_requests row with no approval row is never listed, opened or decided;
  * the decision is one database function (compare-and-set, one decision per approval);
  * technician_tasks / technician_task_events / ai_requests are only READ here;
  * the proposed correction text and internal notes are returned only to the assigned reviewer
    and are never logged or sent to a model.
"""

import json
from typing import Any

from fastapi import HTTPException

from app.main import CurrentUser
from app.physician import rpc
from app.physician.patients import assigned_patient_ids, in_list, is_int, names_for, rows
from app.physician.permissions import UPDATE_ASSIGNED_RECORD
from app.physician.schemas import ApprovalDecisionIn, ApprovalDecisionOut, ApprovalDetail, ApprovalSummary
from app.scheduling import service as scheduling

NOT_FOUND = "Request not found."
REFERRAL_ACTION = "technician_task_approval"
CORRECTION_ACTION = "patient_treatment_correction"
_KIND = {REFERRAL_ACTION: "referral", CORRECTION_ACTION: "correction"}
_STATUSES = ("Pending", "Approved", "Rejected")
_APPROVAL_COLUMNS = "approval_id,request_id,reviewer_id,status,reviewed_at"
_REQUEST_COLUMNS = "request_id,requested_by,patient_id,action,request_details,created_at"
_TASK_COLUMNS = "task_id,patient_id,category,title,description,status,approval_request_id"


async def _own_approvals(user: CurrentUser, approval_id: int | None = None) -> list[dict[str, Any]]:
    params = {"select": _APPROVAL_COLUMNS, "reviewer_id": f"eq.{int(user.user_id)}", "order": "approval_id.desc"}
    if approval_id is not None:
        params["approval_id"] = f"eq.{int(approval_id)}"
    found = await rows("approvals", params)
    return [
        a for a in found
        if a.get("reviewer_id") == int(user.user_id) and a.get("status") in _STATUSES and is_int(a.get("request_id"))
    ]


_REFERRAL_APPOINTMENT_STATUSES = ("Awaiting Physician", "Confirmed", "Completed")


async def _appointment_referrals_to_me(user: CurrentUser, candidates: list[dict[str, Any]]) -> set[int]:
    """request_ids of appointment referrals addressed to this Physician for an appointment WITH them.

    The only access to an UNASSIGNED patient: it exposes that one referral (name, title, appointment time and
    reason, the Technician's note), never the patient record. Mirrors hasf_private.appointment_referral_reviewer.
    """
    referrals = [r for r in candidates if r.get("action") == REFERRAL_ACTION]
    if not referrals:
        return set()
    request_ids = [r["request_id"] for r in referrals]
    tasks = await _tasks_for(request_ids)
    appointment_tasks = {rid: t for rid, t in tasks.items() if t.get("category") == "appointment_scheduling"}
    if not appointment_tasks:
        return set()
    found = await rows(
        "appointments",
        {
            "select": "task_id,patient_id,physician_user_id,status",
            "task_id": in_list([t["task_id"] for t in appointment_tasks.values()]),
        },
    )
    by_task = {a["task_id"]: a for a in found if is_int(a.get("task_id"))}
    allowed: set[int] = set()
    for request in referrals:
        task = appointment_tasks.get(request["request_id"])
        appointment = by_task.get(task["task_id"]) if task else None
        if (
            appointment is not None
            and appointment.get("physician_user_id") == int(user.user_id)
            and appointment.get("patient_id") == request.get("patient_id") == task.get("patient_id")
            and appointment.get("status") in _REFERRAL_APPOINTMENT_STATUSES
        ):
            allowed.add(request["request_id"])
    return allowed


async def _reviewable(user: CurrentUser, approvals: list[dict[str, Any]]) -> list[tuple[dict, dict]]:
    """(approval, request) pairs the caller may see: a supported action, for a still-assigned
    patient (or an appointment referral addressed to them), and never a request the caller raised."""
    if not approvals:
        return []
    requests = await rows(
        "ai_requests",
        {"select": _REQUEST_COLUMNS, "request_id": in_list([a["request_id"] for a in approvals])},
    )
    by_id = {r["request_id"]: r for r in requests if is_int(r.get("request_id"))}
    assigned = set(await assigned_patient_ids(user))
    unassigned = [
        r for r in by_id.values() if r.get("action") in _KIND and r.get("patient_id") not in assigned
    ]
    referral_ok = await _appointment_referrals_to_me(user, unassigned)
    pairs = []
    for approval in approvals:
        request = by_id.get(approval["request_id"])
        if (
            request is not None
            and request.get("action") in _KIND
            and (request.get("patient_id") in assigned or request["request_id"] in referral_ok)
            and request.get("requested_by") != int(user.user_id)
        ):
            pairs.append((approval, request))
    return pairs


async def _tasks_for(request_ids: list[int]) -> dict[int, dict[str, Any]]:
    if not request_ids:
        return {}
    found = await rows(
        "technician_tasks", {"select": _TASK_COLUMNS, "approval_request_id": in_list(request_ids)}
    )
    return {t["approval_request_id"]: t for t in found if t.get("approval_request_id") in set(request_ids)}


def _summary(approval: dict, request: dict, task: dict | None, names: dict[int, str]) -> dict[str, Any]:
    return {
        "approval_id": approval["approval_id"],
        "kind": _KIND[request["action"]],
        "status": approval["status"],
        "patient_id": request["patient_id"],
        "patient_name": names.get(request["patient_id"]),
        "category": task.get("category") if task else None,
        "title": task.get("title") if task else None,
        "created_at": request.get("created_at"),
        "reviewed_at": approval.get("reviewed_at"),
    }


async def list_approvals(user: CurrentUser, status: str | None = None) -> list[ApprovalSummary]:
    pairs = await _reviewable(user, await _own_approvals(user))
    if status is not None:
        pairs = [p for p in pairs if p[0]["status"] == status]
    tasks = await _tasks_for([r["request_id"] for _, r in pairs])
    names = await names_for([r["patient_id"] for _, r in pairs])
    summaries = [ApprovalSummary(**_summary(a, r, tasks.get(r["request_id"]), names)) for a, r in pairs]
    return sorted(summaries, key=lambda s: (s.status != "Pending", -s.approval_id))


def _proposed_treatment(request: dict[str, Any]) -> str | None:
    """The patient's proposed text, only when the stored request is a well-formed treatment correction."""
    try:
        details = json.loads(request.get("request_details") or "")
    except ValueError:
        return None
    if not isinstance(details, dict) or details.get("field") != "treatment":
        return None
    value = details.get("proposed_value")
    return value.strip() if isinstance(value, str) and value.strip() else None


async def _one(user: CurrentUser, approval_id: int) -> tuple[dict, dict]:
    pairs = await _reviewable(user, await _own_approvals(user, approval_id))
    if not pairs:
        # Another Physician's approval, an unknown id and an unsupported request look the same.
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return pairs[0]


async def get_approval(user: CurrentUser, approval_id: int) -> ApprovalDetail:
    approval, request = await _one(user, approval_id)
    request_id, patient_id = request["request_id"], request["patient_id"]
    task = (await _tasks_for([request_id])).get(request_id)
    names = await names_for([patient_id])
    detail: dict[str, Any] = _summary(approval, request, task, names)
    kind = detail["kind"]
    pending = approval["status"] == "Pending"

    if task is not None:
        detail["task_status"] = task.get("status")
        if kind == "referral":
            detail["task_description"] = task.get("description")
            events = await rows(
                "technician_task_events",
                {
                    "select": "event_id,task_id,internal_note,approval_request_id",
                    "task_id": f"eq.{int(task['task_id'])}",
                    "order": "event_id.desc",
                },
            )
            detail["internal_note"] = next(
                (e["internal_note"] for e in events
                 if e.get("approval_request_id") == request_id and isinstance(e.get("internal_note"), str)),
                None,
            )
            if task.get("category") == "appointment_scheduling":
                appointments = await rows(
                    "appointments",
                    {
                        "select": "appointment_id,task_id,patient_id,starts_at,physician_timezone,reason",
                        "task_id": f"eq.{int(task['task_id'])}",
                        "limit": "1",
                    },
                )
                if appointments and appointments[0].get("patient_id") == patient_id:
                    detail["appointment_label"] = scheduling.local_label(
                        appointments[0]["starts_at"], appointments[0].get("physician_timezone")
                    )
                    detail["appointment_reason"] = appointments[0].get("reason")

    proposed = _proposed_treatment(request) if kind == "correction" else None
    if kind == "correction":
        patients = await rows(
            "patients", {"select": "patient_id,treatment", "patient_id": f"eq.{int(patient_id)}", "limit": "1"}
        )
        detail["current_treatment"] = patients[0].get("treatment") if patients else None
        detail["proposed_treatment"] = proposed

    if not pending:
        responses = await rows(
            "physician_referral_responses",
            {
                "select": "approval_id,physician_user_id,response_text",
                "approval_id": f"eq.{int(approval['approval_id'])}",
                "physician_user_id": f"eq.{int(user.user_id)}",
                "limit": "1",
            },
        )
        detail["clarification"] = responses[0].get("response_text") if responses else None

    return ApprovalDetail(
        **detail,
        can_decide=pending,
        can_apply_change=pending and proposed is not None and UPDATE_ASSIGNED_RECORD in user.permissions,
    )


async def decide(user: CurrentUser, approval_id: int, body: ApprovalDecisionIn) -> ApprovalDecisionOut:
    # Visibility first (404 with no hint), then the database re-checks everything and decides once.
    _approval, request = await _one(user, approval_id)
    # Approving a correction always applies it, so it needs the Physician's own record-update permission.
    if (
        body.decision == "Approved"
        and request["action"] == CORRECTION_ACTION
        and UPDATE_ASSIGNED_RECORD not in user.permissions
    ):
        raise HTTPException(status_code=403, detail="You do not have permission to perform this action.")
    result = await rpc.call(
        "physician_decide_approval",
        {
            "p_actor_user_id": int(user.user_id), "p_approval_id": int(approval_id),
            "p_decision": body.decision, "p_clarification": body.clarification,
        },
        "approval_id", "status",
    )
    return ApprovalDecisionOut(
        approval_id=result["approval_id"], status=result["status"], applied=result.get("applied") is True
    )
