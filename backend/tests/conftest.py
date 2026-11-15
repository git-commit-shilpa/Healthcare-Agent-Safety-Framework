"""Common test setup.

Every module is always routed (subject to authentication, role and permission checks); the only gate is database
readiness (app.readiness). By default the tests run against a database that publishes every required function, so
the suites exercise the real behaviour. tests/test_readiness.py and the per-module tests cover the missing-migration case.
"""

import pytest

from app import readiness
from tests.readiness_support import all_required_rpcs


@pytest.fixture(autouse=True)
def _database_is_ready(monkeypatch):
    readiness.reset()

    async def published() -> set[str]:
        return all_required_rpcs()

    monkeypatch.setattr(readiness, "_published_rpcs", published)
    yield
    readiness.reset()
