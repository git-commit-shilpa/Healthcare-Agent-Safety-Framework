"""Admin permission management and patient onboarding: RBAC, payloads, safe errors, partial-failure handling."""

import re
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.security import HTTPAuthorizationCredentials

from app.main import CurrentUser, Role, app, get_current_user
from tests.fake_supabase import FakeSupabase

PERMS = "/api/admin/permissions"
INVITE = "/api/admin/users/invite"
REASON = "Quarterly access review."
ADMIN_PERMS = ["manage_users", "manage_permissions", "view_audit_logs"]
BODY = {"role": "Technician", "action": "upload_test_result", "allowed": False, "expected_allowed": True,
        "reason": REASON, "confirm": True}


def rpc_error(code, reason, status=400):
    return httpx.Response(status, json={"code": code, "message": "database text must not leak", "details": reason})


class Base(unittest.IsolatedAsyncioTestCase):
    async def asyncTearDown(self):
        app.dependency_overrides.pop(get_current_user, None)

    def user(self, role=Role.ADMIN, perms=ADMIN_PERMS, user_id=5):
        app.dependency_overrides[get_current_user] = lambda: CurrentUser(
            user_id=user_id, email="a@example.test", role=role, permissions=list(perms))

    async def call(self, method, path, body=None, handler=None):
        db = FakeSupabase(users=[])
        db.calls_all = []
        with patch("app.main._service_role_key", return_value="k"), \
                patch("app.main._request_supabase", new=handler or db.request):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
                return await c.request(method, path, json=body), db


class PermissionChangeTests(Base):
    async def test_only_an_admin_with_manage_permissions_can_change(self):
        for role, perms in ((Role.PATIENT, ADMIN_PERMS), (Role.PHYSICIAN, ADMIN_PERMS), (Role.TECHNICIAN, ADMIN_PERMS),
                            (Role.ADMIN, ["manage_users", "view_audit_logs"]), (Role.ADMIN, [])):
            self.user(role=role, perms=perms)
            response, db = await self.call("PUT", PERMS, BODY)
            self.assertEqual(response.status_code, 403, (role, perms))
            self.assertEqual(db.rpc_calls, [])

    async def test_unauthenticated_is_rejected(self):
        response, db = await self.call("PUT", PERMS, BODY)
        self.assertEqual(response.status_code, 401)

    async def test_confirmation_reason_and_unknown_fields_are_required(self):
        self.user()
        for patch_body in ({"confirm": False}, {"reason": "short"}, {"reason": "          "}, {"action": "Bad Action!"},
                           {"role": "Root"}, {"extra": 1}):
            response, db = await self.call("PUT", PERMS, {**BODY, **patch_body})
            self.assertEqual(response.status_code, 422, patch_body)
            self.assertEqual(db.rpc_calls, [])
        missing = {k: v for k, v in BODY.items() if k != "confirm"}
        response, db = await self.call("PUT", PERMS, missing)
        self.assertEqual(response.status_code, 422)

    async def test_actor_comes_from_the_account_and_the_result_is_returned(self):
        self.user(user_id=5)
        db = FakeSupabase()
        db.rpc["admin_set_permission"] = lambda p: {"role": "Technician", "action": "upload_test_result",
                                                    "old_allowed": True, "allowed": False}
        response, _ = await self.call("PUT", PERMS, {**BODY}, handler=db.request)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["old_allowed"], True)
        self.assertEqual(db.rpc_calls[0][0], "admin_set_permission")
        self.assertEqual(db.rpc_calls[0][1], {"p_actor": 5, "p_role": "Technician", "p_action": "upload_test_result",
                                              "p_allowed": False, "p_expected": True, "p_reason": REASON})

    async def test_database_refusals_become_safe_errors(self):
        self.user()
        cases = (("PT403", "grant_not_allowed", 403), ("PT409", "lockout_protected", 409), ("PT409", "stale_permission", 409),
                 ("PT409", "no_change", 409), ("PT404", "unknown_permission", 404), ("PT403", "not_admin", 403),
                 ("PT422", "reason_required", 422))
        for code, reason, status in cases:
            db = FakeSupabase()
            db.rpc["admin_set_permission"] = lambda p, c=code, r=reason: rpc_error(c, r)
            response, _ = await self.call("PUT", PERMS, BODY, handler=db.request)
            self.assertEqual(response.status_code, status, reason)
            self.assertEqual(response.json()["code"], reason)
            self.assertNotIn("database text", response.text)


class NextRequestTests(unittest.IsolatedAsyncioTestCase):
    async def test_a_permission_change_applies_to_the_next_request_without_a_new_login(self):
        table = [{"role": "Technician", "action": "upload_test_result", "allowed": True}]

        async def fake_request(path, **kw):
            return httpx.Response(200, json=[r for r in table if r["allowed"]])

        creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="same-token")
        with patch("app.main._service_role_key", return_value="k"), patch("app.main._request_supabase", new=fake_request), \
                patch("app.main._verified_auth_user", new=AsyncMock(return_value={"auth_user_id": "a", "email": "t@example.test"})), \
                patch("app.main._load_linked_user", new=AsyncMock(return_value=(9, "Technician", None))):
            before = await get_current_user(creds)
            table[0]["allowed"] = False  # an Admin revokes it
            after = await get_current_user(creds)  # same token, no new login
        self.assertIn("upload_test_result", before.permissions)
        self.assertNotIn("upload_test_result", after.permissions)


def auth_handler(db, *, users_status=201, delete_status=200, invite_status=200):
    """Routes Auth + table calls for the invite tests and records Auth calls."""
    calls = db.auth_calls = []

    async def handler(path, **kw):
        method = kw.get("method", "GET")
        if path == "/auth/v1/invite":
            calls.append(("invite", kw["json_body"]["email"]))
            return httpx.Response(invite_status, json={"id": "11111111-1111-1111-1111-111111111111"})
        if path.startswith("/auth/v1/admin/users/") and method == "DELETE":
            calls.append(("delete", path.rsplit("/", 1)[1]))
            return httpx.Response(delete_status)
        if path == "/rest/v1/users" and method == "POST":
            if users_status != 201:
                return httpx.Response(users_status, json={})
            return httpx.Response(201, json=[{"user_id": 77, **kw["json_body"]}])
        return await db.request(path, **kw)

    return handler


def invite_db(technicians=((3, "Tech"),), onboarding=None):
    db = FakeSupabase(users=[])
    db.rpc["admin_list_eligible_technicians"] = lambda p: {
        "technicians": [{"user_id": u, "name": n, "patient_count": 0} for u, n in technicians]}
    db.rpc["admin_onboard_patient"] = onboarding or (lambda p: {
        "status": "onboarded", "patient_id": 12, "technician_id": 3, "profile_created": True, "technician_assigned": True})
    return db


class InviteOnboardingTests(Base):
    def invite(self, **extra):
        return {"name": "New Patient", "email": "new.patient@example.com", "role": "patient", **extra}

    async def test_patient_invite_creates_profile_and_assigns_through_one_rpc_and_audits(self):
        self.user()
        db = invite_db()
        response, _ = await self.call("POST", INVITE, self.invite(age=41, technician_user_id=3), handler=auth_handler(db))
        self.assertEqual(response.status_code, 201, response.text)
        body = response.json()
        self.assertEqual((body["invitation_sent"], body["onboarding"]["status"], body["onboarding"]["technician_id"]),
                         (True, "onboarded", 3))
        names = [n for n, _ in db.rpc_calls]
        self.assertEqual(names, ["admin_list_eligible_technicians", "admin_onboard_patient"])
        self.assertEqual(db.rpc_calls[1][1], {"p_actor": 5, "p_user_id": 77, "p_age": 41, "p_technician_id": 3})
        self.assertTrue(any(a["event_type"] == "admin.user.invited" for a in db.audits()))
        self.assertNotIn("medical_condition", str(db.rpc_calls))
        self.assertNotIn("treatment", str(db.rpc_calls))

    async def test_no_eligible_technician_stops_before_any_auth_account_exists(self):
        self.user()
        db = invite_db(technicians=())
        response, _ = await self.call("POST", INVITE, self.invite(), handler=auth_handler(db))
        self.assertEqual(response.status_code, 422)
        self.assertEqual(db.auth_calls, [])
        db = invite_db()
        response, _ = await self.call("POST", INVITE, self.invite(technician_user_id=99), handler=auth_handler(db))
        self.assertEqual(response.status_code, 422)
        self.assertEqual(db.auth_calls, [])

    async def test_failed_account_save_cancels_the_orphaned_auth_invitation(self):
        self.user()
        db = invite_db()
        response, _ = await self.call("POST", INVITE, self.invite(), handler=auth_handler(db, users_status=500))
        self.assertEqual(response.status_code, 502)
        self.assertIn("cancelled", response.json()["detail"])
        self.assertEqual([c[0] for c in db.auth_calls], ["invite", "delete"])
        self.assertNotIn("admin_onboard_patient", [n for n, _ in db.rpc_calls])

    async def test_failed_cleanup_still_reports_the_orphan_to_the_admin(self):
        self.user()
        db = invite_db()
        response, _ = await self.call("POST", INVITE, self.invite(), handler=auth_handler(db, users_status=500, delete_status=500))
        self.assertEqual(response.status_code, 502)
        self.assertIn("Contact an administrator", response.json()["detail"])

    async def test_onboarding_failure_after_the_account_exists_is_reported_for_retry_and_audited(self):
        self.user()
        db = invite_db(onboarding=lambda p: rpc_error("PT422", "no_eligible_technician"))
        response, _ = await self.call("POST", INVITE, self.invite(), handler=auth_handler(db))
        self.assertEqual(response.status_code, 201, response.text)
        body = response.json()
        self.assertEqual((body["invitation_sent"], body["onboarding"]["status"]), (True, "pending_retry"))
        self.assertIn("Complete onboarding", body["onboarding"]["message"])
        self.assertTrue(any(a["event_type"] == "admin.user.invited" for a in db.audits()))
        self.assertEqual([c[0] for c in db.auth_calls], ["invite"])  # the account is kept, never deleted

    async def test_non_patient_invites_never_onboard_and_reject_patient_fields(self):
        self.user()
        db = invite_db()
        response, _ = await self.call("POST", INVITE, self.invite(role="physician"), handler=auth_handler(db))
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.json()["onboarding"])
        self.assertEqual(db.rpc_calls, [])
        response, _ = await self.call("POST", INVITE, self.invite(role="technician", age=30), handler=auth_handler(db))
        self.assertEqual(response.status_code, 422)

    async def test_age_is_range_checked(self):
        self.user()
        response, _ = await self.call("POST", INVITE, self.invite(age=200), handler=auth_handler(invite_db()))
        self.assertEqual(response.status_code, 422)


class RetryTests(Base):
    async def test_retry_is_idempotent_and_requires_manage_users(self):
        self.user(perms=["view_audit_logs"])
        response, _ = await self.call("POST", "/api/admin/users/77/onboard", {})
        self.assertEqual(response.status_code, 403)
        self.user()
        db = invite_db(onboarding=lambda p: {"status": "already_onboarded", "patient_id": 12, "technician_id": 3})
        response, _ = await self.call("POST", "/api/admin/users/77/onboard", {"age": 40}, handler=db.request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "already_onboarded")
        self.assertEqual(db.rpc_calls[0][1], {"p_actor": 5, "p_user_id": 77, "p_age": 40, "p_technician_id": None})

    async def test_retry_errors_are_safe(self):
        self.user()
        for code, reason, status in (("PT404", "not_found", 404), ("PT409", "already_assigned", 409),
                                     ("PT422", "technician_ineligible", 422), ("PT422", "no_eligible_technician", 422)):
            db = invite_db(onboarding=lambda p, c=code, r=reason: rpc_error(c, r))
            response, _ = await self.call("POST", "/api/admin/users/77/onboard", {}, handler=db.request)
            self.assertEqual(response.status_code, status, reason)
            self.assertNotIn("database text", response.text)
            self.assertNotIn("care team", response.text)  # the patient-facing wording is never shown to an Admin


class NoAiPathTests(unittest.TestCase):
    def test_only_the_admin_router_calls_the_permission_and_onboarding_rpcs(self):
        root = Path(__file__).resolve().parents[1] / "app"
        pattern = re.compile(r"admin_set_permission|admin_onboard_patient|admin_list_eligible_technicians")
        hits = {p.relative_to(root).as_posix() for p in root.rglob("*.py") if pattern.search(p.read_text(encoding="utf-8"))}
        self.assertEqual(hits, {"admin_ops.py"})
        for name in ("action_gateway.py", "patient_chat.py", "ai_request_analysis.py", "ai_audit_log_analysis.py",
                     "intent_recognizer.py", "physician/assistant.py", "physician/ai_gateway.py"):
            self.assertNotIn(name, hits)

    def test_permission_write_route_exists_only_as_one_put(self):
        paths = app.openapi()["paths"]
        self.assertEqual(sorted(paths[PERMS]), ["get", "put"])


if __name__ == "__main__":
    unittest.main()
