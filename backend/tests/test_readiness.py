"""Database readiness: modules are always routed; missing migrations give a clear, safe 503."""

import unittest
from unittest.mock import patch

import httpx

from app import readiness
from app.main import CurrentUser, Role, app, get_current_user
from app.technician.errors import TaskApiError
from tests.readiness_support import all_required_rpcs, migrations_missing


class ReadinessTests(unittest.IsolatedAsyncioTestCase):
    async def test_ready_when_every_function_is_published(self):
        for module in readiness.REQUIRED_RPCS:
            self.assertTrue(await readiness.is_ready(module), module)
            await readiness.require_ready(module)

    async def test_missing_functions_raise_migration_required_without_naming_them(self):
        with migrations_missing("appointments"):
            with self.assertRaises(TaskApiError) as caught:
                await readiness.require_ready("appointments")
        error = caught.exception
        self.assertEqual((error.status_code, error.code), (503, "migration_required"))
        self.assertNotIn("check_appointment_slot", error.detail)

    async def test_dependent_modules_are_not_ready_when_a_dependency_is_missing(self):
        with migrations_missing("service_requests"):
            self.assertFalse(await readiness.is_ready("appointments"))
            self.assertTrue(await readiness.is_ready("physician"))
            self.assertTrue(await readiness.is_ready("chat_history"))

    async def test_an_unreachable_schema_is_unavailable_not_ready_and_is_not_cached(self):
        async def broken():
            raise RuntimeError("schema read failed (500)")

        with patch.object(readiness, "_published_rpcs", new=broken):
            readiness.reset()
            with self.assertRaises(TaskApiError) as caught:
                await readiness.require_ready("physician")
        self.assertEqual((caught.exception.status_code, caught.exception.code), (503, "unavailable"))
        readiness.reset()
        self.assertTrue(await readiness.is_ready("physician"))

    async def test_a_missing_result_is_rechecked_so_applying_the_migration_needs_no_restart(self):
        with migrations_missing("physician"):
            self.assertFalse(await readiness.is_ready("physician"))
        readiness._cache["physician"] = (False, 0.0)  # the short negative cache has expired
        self.assertTrue(await readiness.is_ready("physician"))


class RoutingTests(unittest.IsolatedAsyncioTestCase):
    """No flag hides a route: a wrong role gets 403, an unauthenticated caller gets 401, never 404 or 'disabled'."""

    async def get(self, path, role):
        if role is not None:
            app.dependency_overrides[get_current_user] = lambda: CurrentUser(
                user_id=2, email="u@example.test", role=role, permissions=[])
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
                return await c.get(path)
        finally:
            app.dependency_overrides.pop(get_current_user, None)

    async def test_wrong_roles_are_refused_and_anonymous_callers_are_unauthenticated(self):
        cases = (
            ("/api/patient/service-requests", Role.TECHNICIAN),
            ("/api/patient/appointments", Role.PHYSICIAN),
            ("/api/technician/tasks", Role.PATIENT),
            ("/api/physician/patients", Role.PATIENT),
            ("/api/physician/appointments", Role.TECHNICIAN),
        )
        for path, role in cases:
            response = await self.get(path, role)
            self.assertEqual(response.status_code, 403, path)
            self.assertNotEqual(response.json().get("code"), "migration_required", path)
        for path, _ in cases:
            self.assertIn((await self.get(path, None)).status_code, (401, 403), path)

    async def test_right_role_without_permission_is_403_even_when_migrations_are_missing(self):
        with migrations_missing("service_requests", "appointments", "physician"):
            response = await self.get("/api/physician/patients", Role.PATIENT)
        self.assertEqual(response.status_code, 403)


if __name__ == "__main__":
    unittest.main()
