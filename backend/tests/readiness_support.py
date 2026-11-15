"""Test helpers for database readiness (see app.readiness)."""

from unittest.mock import patch

from app import readiness


def all_required_rpcs() -> set[str]:
    return {name for names in readiness.REQUIRED_RPCS.values() for name in names}


def migrations_missing(*modules: str):
    """Context manager: the database lacks the functions of the given modules (and so of anything depending on them)."""
    missing = {name for module in modules for name in readiness.REQUIRED_RPCS[module]}

    async def published() -> set[str]:
        return all_required_rpcs() - missing

    readiness.reset()
    return patch.object(readiness, "_published_rpcs", new=published)
