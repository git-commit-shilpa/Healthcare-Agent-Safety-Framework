"""Database readiness: a clear error when required migrations or RPCs are missing.

Every module is always routed (subject to authentication, role and permission checks). Before a
module serves a request we confirm that the database functions it depends on are published by
PostgREST (one OpenAPI read of /rest/v1/ with the service role). If any are missing the request
fails with HTTP 503 and code "migration_required" instead of exposing half-working behaviour.
The missing names are logged for operators and never returned to the caller.

A positive result is cached briefly; a negative one is cached for a shorter time so an
administrator who applies the migration sees the module come up without a restart.
"""

import logging
import time
from typing import Any

import httpx
from fastapi import HTTPException


logger = logging.getLogger(__name__)

MIGRATION_REQUIRED_DETAIL = (
    "This feature is not ready because required database migrations have not been applied. "
    "Please contact your administrator."
)
UNAVAILABLE_DETAIL = "This feature is temporarily unavailable."

# module -> database functions it calls (all created by the base schema and the
# physician / assignment migrations, which the database administrator applies).
REQUIRED_RPCS: dict[str, tuple[str, ...]] = {
    "chat_history": (
        "find_patient_chat_turn", "save_patient_chat_turn", "list_patient_chats",
        "get_patient_chat_messages", "delete_patient_chat",
    ),
    "service_requests": (
        "submit_service_request", "cancel_service_request", "add_service_request_info",
        "start_technician_task_review", "record_technician_task_decision", "complete_technician_task",
        "coordinate_correction_task", "submit_patient_treatment_correction",
        "technician_assign_physician", "technician_reassign_physician", "technician_revoke_physician",
    ),
    "appointments": (
        "list_bookable_physicians", "list_physician_availability", "submit_appointment_request",
        "check_appointment_slot", "upsert_schedule_rule", "deactivate_schedule_rule",
        "add_schedule_exception", "remove_schedule_exception", "technician_record_no_show",
    ),
    "physician": (
        "physician_create_ai_proposal", "physician_reject_ai_proposal", "physician_log_ai_request",
        "physician_add_diagnosis", "physician_update_diagnosis", "physician_create_prescription",
        "physician_update_prescription", "physician_discontinue_prescription",
        "physician_create_treatment_plan", "physician_update_treatment_plan", "physician_add_clinical_note",
        "physician_record_access", "physician_complete_appointment", "physician_decide_approval",
        "physician_save_care_plan", "physician_advance_care_plan",
    ),
}
# Modules that build on others (appointments are technician tasks). The Physician workspace stands alone;
# only its appointment pages additionally require the "appointments" module.
DEPENDS_ON: dict[str, tuple[str, ...]] = {
    "appointments": ("service_requests",),
}

READY_TTL_S = 300.0
NOT_READY_TTL_S = 20.0

_cache: dict[str, tuple[bool, float]] = {}


def reset() -> None:
    """Forget cached results (tests, and after applying a migration)."""
    _cache.clear()


async def _published_rpcs() -> set[str]:
    import app.main as main  # late import: app.main imports this module's callers

    key = main._service_role_key()
    response = await main._request_supabase(
        "/rest/v1/", api_key=key, extra_headers={"Authorization": f"Bearer {key}", "Accept": "application/openapi+json"}
    )
    if not response.is_success:
        raise RuntimeError(f"schema read failed ({response.status_code})")
    paths: Any = response.json().get("paths")
    if not isinstance(paths, dict):
        raise RuntimeError("schema read returned an unexpected shape")
    return {p[len("/rpc/"):] for p in paths if isinstance(p, str) and p.startswith("/rpc/")}


async def missing_rpcs(module: str) -> list[str]:
    """Names this module (and the modules it depends on) needs that the database does not publish."""
    needed = set(REQUIRED_RPCS[module])
    for dependency in DEPENDS_ON.get(module, ()):
        needed |= set(REQUIRED_RPCS[dependency])
    return sorted(needed - await _published_rpcs())


async def is_ready(module: str) -> bool:
    """True when the module's database prerequisites exist. Raises only if the database cannot be reached."""
    from app.technician.errors import TaskApiError  # late: importing app.technician initialises app.main

    cached = _cache.get(module)
    if cached and cached[1] > time.monotonic():
        return cached[0]
    try:
        missing = await missing_rpcs(module)
    except (HTTPException, httpx.HTTPError, RuntimeError, ValueError) as error:
        logger.error("Readiness check for %s could not read the database schema (%s).", module, type(error).__name__)
        raise TaskApiError(503, UNAVAILABLE_DETAIL, "unavailable") from error
    ready = not missing
    if not ready:
        logger.error("Module %s is not ready: missing database functions %s. Apply the pending migrations.", module, missing)
    _cache[module] = (ready, time.monotonic() + (READY_TTL_S if ready else NOT_READY_TTL_S))
    return ready


async def require_ready(module: str) -> None:
    from app.technician.errors import TaskApiError

    if not await is_ready(module):
        raise TaskApiError(503, MIGRATION_REQUIRED_DETAIL, "migration_required")
