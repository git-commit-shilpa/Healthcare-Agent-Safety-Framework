"""Reviewer selection (hardening 4): the eligible list, the optional reviewer_id, and safe error mapping."""

import os
import unittest
from unittest.mock import patch

import httpx

from app.main import CurrentUser, Role, app, get_current_user
from tests.fake_supabase import FakeSupabase
from tests.test_technician import PERMS, task

REFER = {"decision": "HOLD", "hold_reason": "physician_approval", "internal_note": "Fictional note", "patient_message": "A doctor will review it."}


def make_db():
    db = FakeSupabase(
        patient_assignments=[{"patient_id": 101, "staff_user_id": s} for s in (6, 4, 5, 7, 8, 9)],
        users=[
            {"user_id": 4, "name": "Dr Four", "role": "Physician", "is_active": True},
            {"user_id": 5, "name": "Dr Five", "role": "Physician", "is_active": True},
            {"user_id": 7, "name": "Tech Seven", "role": "Technician", "is_active": True},
            {"user_id": 8, "name": "Dr Inactive", "role": "Physician", "is_active": False},
            {"user_id": 9, "name": "Dr Nine", "role": "Physician", "is_active": True},
            {"user_id": 2, "name": "Fictional Patient", "role": "Patient", "is_active": True},
        ],
        permissions=[{"role": "Physician", "action": "review_escalation", "allowed": True}],
        technician_tasks=[task(1, status="In Review", category="medication_request", requires=True)],
        technician_task_events=[], approvals=[], ai_requests=[],
    )
    db.rpc["record_technician_task_decision"] = lambda p: {"task_id": p["p_task_id"], "status": "Awaiting Physician",
                                                           "outcome": "approval_requested", "approval_status": "Pending"}
    db.rpc["coordinate_correction_task"] = lambda p: {"task_id": p["p_task_id"], "status": "Awaiting Physician", "action": "request_physician_authorization"}
    return db


class ReviewerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncTearDown(self):
        app.dependency_overrides.pop(get_current_user, None)

    def user(self, role=Role.TECHNICIAN, perms=PERMS, user_id=6):
        app.dependency_overrides[get_current_user] = lambda: CurrentUser(
            user_id=user_id, email="t@example.test", role=role, permissions=list(perms))

    async def call(self, method, path, body=None, db=None):
        db = db or make_db()
        with patch("app.main._service_role_key", return_value="k"), patch("app.main._request_supabase", new=db.request):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
                return await c.request(method, f"/api/technician/tasks/1{path}", json=body), db

    async def test_the_eligible_list_is_active_assigned_physicians_only_and_read_only(self):
        self.user()
        response, db = await self.call("GET", "/eligible-reviewers")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([r["user_id"] for r in response.json()["reviewers"]], [5, 4, 9])  # by name: Five, Four, Nine
        self.assertFalse(response.json()["appointment_fixed"])
        self.assertEqual([c for c in db.calls if c[0] != "GET"], [])

    async def test_nobody_is_eligible_when_the_role_lacks_review_escalation(self):
        self.user()
        db = make_db()
        db.tables["permissions"] = [{"role": "Physician", "action": "review_escalation", "allowed": False}]
        response, _ = await self.call("GET", "/eligible-reviewers", db=db)
        self.assertEqual(response.json()["reviewers"], [])

    async def test_only_the_assigned_technician_may_ask(self):
        for role in (Role.PATIENT, Role.PHYSICIAN, Role.ADMIN):
            self.user(role=role)
            response, _ = await self.call("GET", "/eligible-reviewers")
            self.assertEqual(response.status_code, 403, role)
        self.user(user_id=7)  # another Technician: not the task's assignee
        response, _ = await self.call("GET", "/eligible-reviewers")
        self.assertEqual(response.status_code, 404)

    async def test_the_chosen_reviewer_is_forwarded_and_omitted_when_not_chosen(self):
        self.user()
        response, db = await self.call("POST", "/decision", {**REFER, "reviewer_id": 5})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(db.rpc_calls[0][1]["p_reviewer_id"], 5)
        response, db = await self.call("POST", "/decision", REFER)
        self.assertNotIn("p_reviewer_id", db.rpc_calls[0][1])

    async def test_a_malformed_reviewer_never_reaches_the_database(self):
        self.user()
        for value in (0, -3, "abc"):
            response, db = await self.call("POST", "/decision", {**REFER, "reviewer_id": value})
            self.assertEqual(response.status_code, 422, value)
            self.assertEqual(db.rpc_calls, [])

    async def test_database_reviewer_refusals_are_safe_messages(self):
        self.user()
        for reason, status, text in (("reviewer_required", 409, "Choose which Physician"), ("reviewer_invalid", 422, "cannot review")):
            db = make_db()
            code = "PT409" if status == 409 else "PT422"
            db.rpc["record_technician_task_decision"] = lambda p, r=reason, c=code: httpx.Response(
                400, json={"code": c, "details": r, "message": "SECRET", "hint": "SECRET"})
            response, _ = await self.call("POST", "/decision", REFER, db=db)
            self.assertEqual(response.status_code, status, reason)
            self.assertIn(text, response.text)
            self.assertNotIn("SECRET", response.text)


if __name__ == "__main__":
    unittest.main()
