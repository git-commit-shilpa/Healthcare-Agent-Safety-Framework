"""No-show (hardening 3): authorization, validation, and safe error mapping. The database enforces the clinical rules."""

import unittest
from unittest.mock import patch

import httpx

from app.main import CurrentUser, Role, app, get_current_user
from tests.test_technician import PERMS, make_db

REASON = "Patient did not attend the visit."


class NoShowApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        import os

    async def asyncTearDown(self):
        app.dependency_overrides.pop(get_current_user, None)

    def user(self, role=Role.TECHNICIAN, perms=PERMS, user_id=6):
        app.dependency_overrides[get_current_user] = lambda: CurrentUser(
            user_id=user_id, email="t@example.test", role=role, permissions=list(perms))

    async def post(self, task_id, body, db=None):
        db = db or make_db()
        db.rpc["technician_record_no_show"] = lambda p: {"task_id": p["p_task_id"], "status": "Cancelled", "appointment_status": "No-show"}
        with patch("app.main._service_role_key", return_value="k"), patch("app.main._request_supabase", new=db.request):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
                return await c.post(f"/api/technician/tasks/{task_id}/no-show", json=body), db

    async def test_the_assigned_technician_records_a_no_show_through_one_database_call(self):
        self.user()
        response, db = await self.post(2, {"reason": REASON})
        self.assertEqual((response.status_code, response.json()), (200, {"task_id": 2, "status": "Cancelled"}))
        self.assertEqual(db.rpc_calls, [("technician_record_no_show", {"p_task_id": 2, "p_actor_user_id": 6, "p_reason": REASON})])

    async def test_a_short_reason_and_unknown_fields_never_reach_the_database(self):
        self.user()
        for body in ({"reason": "short"}, {}, {"reason": REASON, "status": "Completed"}, {"reason": "x" * 501}):
            response, db = await self.post(2, body)
            self.assertEqual(response.status_code, 422, body)
            self.assertEqual(db.rpc_calls, [])

    async def test_other_roles_and_technicians_without_the_permission_or_the_task_are_refused(self):
        for role in (Role.PATIENT, Role.PHYSICIAN, Role.ADMIN):
            self.user(role=role)
            response, db = await self.post(2, {"reason": REASON})
            self.assertEqual((response.status_code, db.rpc_calls), (403, []))
        self.user(perms=["view_assigned_task"])
        response, db = await self.post(2, {"reason": REASON})
        self.assertEqual((response.status_code, db.rpc_calls), (403, []))
        self.user()
        response, db = await self.post(4, {"reason": REASON})  # another Technician's task
        self.assertEqual((response.status_code, db.rpc_calls), (404, []))

    async def test_database_refusals_are_safe_409s(self):
        self.user()
        for reason, message in (("signed_off", "already signed off"), ("not_ended", "not ended"), ("signoff_required", "sign off")):
            db = make_db()
            response, _ = None, None
            db.rpc["technician_record_no_show"] = lambda p, r=reason: httpx.Response(
                409, json={"code": "PT409", "details": r, "message": "SECRET"})
            with patch("app.main._service_role_key", return_value="k"), patch("app.main._request_supabase", new=db.request):
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
                    response = await c.post("/api/technician/tasks/2/no-show", json={"reason": REASON})
            self.assertEqual(response.status_code, 409, reason)
            self.assertNotIn("SECRET", response.text)
            self.assertIn(message, response.text)


if __name__ == "__main__":
    unittest.main()
