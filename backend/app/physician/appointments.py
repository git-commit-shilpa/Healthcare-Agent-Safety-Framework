"""The Physician's own appointments and consultation sign-off.

Confirming, rejecting or completing an appointment stays with the Technician. A Physician only
sees their own appointments and may record an append-only clinical sign-off for a Confirmed
appointment that has started. The appointment and the Technician's task are never written here;
the appointment becomes Completed only when the Technician completes the task.

No appointment data is sent to an AI model from here.
"""

from datetime import datetime, timezone
from typing import Any

from app.main import CurrentUser
from app.physician import rpc
from app.physician.patients import assigned_patient_ids, is_int, names_for, rows
from app.physician.schemas import AppointmentCompleted, ConsultationAppointment
from app.scheduling import service as scheduling

_COLUMNS = "appointment_id,task_id,patient_id,physician_user_id,starts_at,ends_at,physician_timezone,status"
STATUSES = ("Confirmed", "Completed")


def _has_started(starts_at: Any, now: datetime) -> bool:
    try:
        start = datetime.fromisoformat(str(starts_at).replace("Z", "+00:00"))
    except ValueError:
        return False
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    return start <= now


async def own_rows(user: CurrentUser, status: str, limit: int = 100) -> list[dict[str, Any]]:
    found = await rows(
        "appointments",
        {
            "select": _COLUMNS,
            "physician_user_id": f"eq.{int(user.user_id)}",
            "status": f"eq.{status}",
            "order": "starts_at.asc" if status == "Confirmed" else "starts_at.desc",
            "limit": str(int(limit)),
        },
    )
    return [
        r for r in found
        if r.get("physician_user_id") == int(user.user_id) and r.get("status") == status  # defence in depth
    ]


async def _signed_off_ids(user: CurrentUser, appointment_ids: list[int]) -> set[int]:
    if not appointment_ids:
        return set()
    found = await rows(
        "consultation_signoffs",
        {
            "select": "appointment_id,physician_user_id",
            "physician_user_id": f"eq.{int(user.user_id)}",
            "appointment_id": f"in.({','.join(str(int(i)) for i in appointment_ids)})",
        },
    )
    return {r["appointment_id"] for r in found if r.get("physician_user_id") == int(user.user_id)}


async def list_appointments(
    user: CurrentUser, status: str = "Confirmed", limit: int = 100, now: datetime | None = None
) -> list[ConsultationAppointment]:
    now = now or datetime.now(timezone.utc)
    found = await own_rows(user, status, limit)
    names = await names_for([r["patient_id"] for r in found if is_int(r.get("patient_id"))])
    assigned = set(await assigned_patient_ids(user)) if found else set()
    signed = await _signed_off_ids(user, [r["appointment_id"] for r in found if is_int(r.get("appointment_id"))])
    return [
        ConsultationAppointment(
            appointment_id=r["appointment_id"], request_id=r["task_id"],
            # A patient may book any bookable Physician. Clinical pages open only for assigned patients.
            patient_id=r["patient_id"] if r.get("patient_id") in assigned else None,
            patient_name=names.get(r.get("patient_id")),
            starts_at=scheduling.utc_iso(r["starts_at"]), ends_at=scheduling.utc_iso(r["ends_at"]),
            local_label=scheduling.local_label(r["starts_at"], r.get("physician_timezone")),
            status=r["status"],
            signed_off=r["appointment_id"] in signed,
            can_complete=(
                r["status"] == "Confirmed" and r["appointment_id"] not in signed and _has_started(r["starts_at"], now)
            ),
        )
        for r in found
    ]


async def complete(user: CurrentUser, appointment_id: int) -> AppointmentCompleted:
    result = await rpc.call(
        "physician_complete_appointment",
        {"p_actor_user_id": int(user.user_id), "p_appointment_id": int(appointment_id)},
        "appointment_id", "status",
    )
    return AppointmentCompleted(
        appointment_id=result["appointment_id"], signed_off=result.get("signed_off") is True,
        signed_at=result.get("signed_at"), status=result["status"],
    )
