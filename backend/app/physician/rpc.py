"""Calls the Physician database functions.

Reuses the Technician RPC client (transport handling, safe error mapping, "could not confirm"
outcomes) and only replaces the wording, so the Technician module is not edited. Database
messages are never returned to the client.
"""

from typing import Any

from app.technician.errors import TaskApiError
from app.technician.rpc import call_rpc

UNAVAILABLE = "The Physician workspace is temporarily unavailable."

# machine code -> Physician-facing message (status codes are kept as mapped by call_rpc).
_MESSAGES: dict[str, str] = {
    "unavailable": UNAVAILABLE,
    "not_found": "Not found.",
    "invalid_request": "Please check the details you entered.",
    "invalid_state": "That change is not available for this record in its current state.",
    "note_required": "A written reason is required (at least 5 characters for a prescription, 10 for a referral response).",
    "already_decided": "This request has already been decided.",
    "invalid_correction_link": "This correction cannot be applied to the record.",
    "conflict": "That action is not available right now.",
}


async def call(name: str, payload: dict[str, Any], *required: str) -> dict[str, Any]:
    """Run one RPC with ALL parameters; `required` keys must be present in the answer."""
    try:
        result = await call_rpc(name, payload)
    except TaskApiError as error:
        message = _MESSAGES.get(error.code)
        if message is None:
            raise
        raise TaskApiError(error.status_code, message, error.code) from error
    if any(key not in result for key in required):
        raise TaskApiError(502, UNAVAILABLE, "unavailable")
    return result
