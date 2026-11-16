"""Technician patient-Physician assignment API: RBAC, scoping, reasons, RPC payloads, safe errors."""

import unittest
from unittest.mock import patch

import httpx

from app.main import CurrentUser, Role, app, get_current_user
from tests.fake_supabase import FakeSupabase

BASE = "/api/technician/patient-assignments"
PERM = ["view_assigned_patient", "manage_patient_assignments"]
REASON = "Fictional referral to a specialist."


def make_db():
    db = FakeSupabase(
        patient_assignments=[
            {"patient_id": 101, "staff_user_id": 6}, {"patient_id": 101, "staff_user_id": 4},
            {"patient_id": 101, "staff_user_id": 7},          # another Technician: never shown
            {"patient_id": 102, "staff_user_id": 6},
            {"patient_id": 103, "staff_user_id": 7},          # not my patient
        ],
        patients=[{"patient_id": 101, "user_id": 2}, {"patient_id": 102, "user_id": 3}, {"patient_id": 103, "user_id": 8}],
        users=[
            {"user_id": 2, "name": "Fictional Patient A", "role": "Patient", "is_active": True},
            {"user_id": 3, "name": "Fictional Patient B", "role": "Patient", "is_active": True},
            {"user_id": 4, "name": "Dr Fictional", "role": "Physician", "is_active": True},
            {"user_id": 5, "name": "Dr Other", "role": "Physician", "is_active": True},
            {"user_id": 9, "name": "Dr Retired", "role": "Physician", "is_active": False},
            {"user_id": 6, "name": "Tech Six", "role": "Technician", "is_active": True},
            {"user_id": 7, "name": "Tech Seven", "role": "Technician", "is_active": True},
        ],
        patient_assignment_history=[
            {"history_id": 1, "patient_id": 101, "physician_user_id": 4, "action": "assigned",
             "source": "appointment_confirmation", "actor_user_id": 6, "reason": None, "created_at": "2026-01-01T00:00:00Z"},
            {"history_id": 2, "patient_id": 103, "physician_user_id": 4, "action": "assigned",
             "source": "technician_manual", "actor_user_id": 7, "reason": "x" * 12, "created_at": "2026-01-02T00:00:00Z"},
        ],
    )
    for name, status in (("technician_assign_physician", "assigned"), ("technician_reassign_physician", "reassigned"),
                         ("technician_revoke_physician", "revoked")):
        db.rpc[name] = lambda p, s=status: {"status": s}
    return db


class Base(unittest.IsolatedAsyncioTestCase):
    async def asyncTearDown(self):
        app.dependency_overrides.pop(get_current_user, None)

    def user(self, role=Role.TECHNICIAN, perms=PERM, user_id=6):
        app.dependency_overrides[get_current_user] = lambda: CurrentUser(
            user_id=user_id, email="t@example.test", role=role, permissions=list(perms))

    async def call(self, method, path, body=None, db=None):
        db = db or make_db()
        with patch("app.main._service_role_key", return_value="k"), \
                patch("app.main._request_supabase", new=db.request):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
                return await c.request(method, path, json=body), db


class AccessTests(Base):
    async def test_only_a_technician_with_the_permission_may_use_any_endpoint(self):
        calls = [("GET", BASE, None), ("GET", f"{BASE}/101/history", None),
                 ("POST", f"{BASE}/assign", {"patient_id": 101, "physician_id": 5, "reason": REASON}),
                 ("POST", f"{BASE}/revoke", {"patient_id": 101, "physician_id": 4, "reason": REASON}),
                 ("POST", f"{BASE}/reassign", {"patient_id": 101, "from_physician_id": 4, "to_physician_id": 5, "reason": REASON})]
        for role in (Role.PATIENT, Role.PHYSICIAN, Role.ADMIN):
            self.user(role=role, perms=PERM)
            for method, path, body in calls:
                r, db = await self.call(method, path, body)
                self.assertEqual(r.status_code, 403, (role, path))
                self.assertEqual(db.rpc_calls, [])
        self.user(perms=["view_assigned_patient"])  # Technician without the permission row
        for method, path, body in calls:
            r, db = await self.call(method, path, body)
            self.assertEqual(r.status_code, 403, path)
            self.assertEqual(db.rpc_calls, [])


class ReadTests(Base):
    async def test_overview_lists_only_my_patients_with_physician_links_and_active_physicians(self):
        self.user()
        r, db = await self.call("GET", BASE)
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual([p["patient_id"] for p in body["patients"]], [101, 102])
        self.assertEqual([d["name"] for d in body["patients"][0]["physicians"]], ["Dr Fictional"])  # no Technician link
        self.assertEqual(body["patients"][1]["physicians"], [])
        self.assertEqual(sorted(p["user_id"] for p in body["physicians"]), [4, 5])  # inactive Physician not offered
        self.assertEqual([c for c in db.calls if c[0] != "GET"], [])

    async def test_history_is_for_my_patients_only_and_unknown_equals_not_mine(self):
        self.user()
        r, _ = await self.call("GET", f"{BASE}/101/history")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual([h["history_id"] for h in r.json()], [1])
        self.assertEqual(r.json()[0]["actor_name"], "Tech Six")
        for patient_id in (103, 999):
            r, _ = await self.call("GET", f"{BASE}/{patient_id}/history")
            self.assertEqual(r.status_code, 404)


class WriteTests(Base):
    async def test_the_actor_comes_from_the_account_and_a_reason_is_forwarded(self):
        self.user()
        r, db = await self.call("POST", f"{BASE}/assign", {"patient_id": 102, "physician_id": 5, "reason": f"  {REASON}  "})
        self.assertEqual((r.status_code, r.json()), (200, {"status": "assigned"}))
        self.assertEqual(db.rpc_calls, [("technician_assign_physician",
                                         {"p_actor": 6, "p_patient": 102, "p_physician": 5, "p_reason": REASON})])
        r, db = await self.call("POST", f"{BASE}/reassign",
                                {"patient_id": 101, "from_physician_id": 4, "to_physician_id": 5, "reason": REASON})
        self.assertEqual(r.json(), {"status": "reassigned", "appointments_cancelled": 0,
                                    "approvals_transferred": 0, "approvals_returned": 0})
        self.assertEqual(db.rpc_calls[0][1]["p_actor"], 6)
        r, db = await self.call("POST", f"{BASE}/revoke", {"patient_id": 101, "physician_id": 4, "reason": REASON})
        self.assertEqual(r.json(), {"status": "revoked", "appointments_cancelled": 0,
                                    "approvals_transferred": 0, "approvals_returned": 0})

    async def test_a_missing_or_short_reason_and_a_client_supplied_actor_never_reach_the_database(self):
        self.user()
        for body in ({"patient_id": 102, "physician_id": 5}, {"patient_id": 102, "physician_id": 5, "reason": "short"},
                     {"patient_id": 102, "physician_id": 5, "reason": "          "},
                     {"patient_id": 102, "physician_id": 5, "reason": REASON, "actor_user_id": 1}):
            r, db = await self.call("POST", f"{BASE}/assign", body)
            self.assertEqual(r.status_code, 422, body)
            self.assertEqual(db.rpc_calls, [])

    async def test_database_refusals_map_to_safe_messages(self):
        self.user()
        for reason, code, status in (("already_assigned", "PT409", 409), ("not_assigned", "PT404", 404),
                                     ("physician_unavailable", "PT422", 422), ("not_found", "PT404", 404)):
            db = make_db()
            db.rpc["technician_assign_physician"] = lambda p, r=reason, c=code: httpx.Response(
                400, json={"code": c, "message": "SECRET text", "details": r, "hint": "SECRET hint"})
            r, _ = await self.call("POST", f"{BASE}/assign", {"patient_id": 102, "physician_id": 5, "reason": REASON}, db=db)
            self.assertEqual(r.status_code, status, reason)
            self.assertNotIn("SECRET", r.text)


class UnrestrictedChangeTests(Base):
    """Reassign / revoke are never blocked by active work; the database resolves it and reports the counts."""

    async def test_the_consequence_counts_reach_the_response(self):
        self.user()
        db = make_db()
        db.rpc["technician_reassign_physician"] = lambda p: {
            "status": "reassigned", "appointments_cancelled": 2, "approvals_transferred": 1, "approvals_returned": 0}
        db.rpc["technician_revoke_physician"] = lambda p: {
            "status": "revoked", "appointments_cancelled": 1, "approvals_transferred": 0, "approvals_returned": 3}
        r, _ = await self.call("POST", f"{BASE}/reassign",
                               {"patient_id": 101, "from_physician_id": 4, "to_physician_id": 5, "reason": REASON}, db=db)
        self.assertEqual(r.json(), {"status": "reassigned", "appointments_cancelled": 2,
                                    "approvals_transferred": 1, "approvals_returned": 0})
        r, _ = await self.call("POST", f"{BASE}/revoke", {"patient_id": 101, "physician_id": 4, "reason": REASON}, db=db)
        self.assertEqual(r.json(), {"status": "revoked", "appointments_cancelled": 1,
                                    "approvals_transferred": 0, "approvals_returned": 3})

    async def test_missing_or_malformed_counts_default_to_zero(self):
        self.user()
        db = make_db()
        db.rpc["technician_revoke_physician"] = lambda p: {
            "status": "revoked", "appointments_cancelled": "many", "approvals_returned": -2, "approvals_transferred": True}
        r, _ = await self.call("POST", f"{BASE}/revoke", {"patient_id": 101, "physician_id": 4, "reason": REASON}, db=db)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json(), {"status": "revoked", "appointments_cancelled": 0,
                                    "approvals_transferred": 0, "approvals_returned": 0})

    async def test_the_two_active_request_blocks_no_longer_exist_in_the_error_map(self):
        import pathlib
        from app.technician import rpc
        source = pathlib.Path(rpc.__file__).read_text(encoding="utf-8")
        for code in ("active_appointments", "pending_approvals"):
            self.assertNotIn(f'"{code}"', source)

    async def test_a_technician_never_has_to_clear_requests_first_and_the_payload_stays_minimal(self):
        self.user()
        r, db = await self.call("POST", f"{BASE}/revoke", {"patient_id": 101, "physician_id": 4, "reason": REASON})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(db.rpc_calls, [("technician_revoke_physician",
                                         {"p_actor": 6, "p_patient": 101, "p_physician": 4, "p_reason": REASON})])
        # Only the one RPC: no separate cancel / approval writes (they all happen inside its single transaction).
        self.assertEqual(len(db.rpc_calls), 1)


class NoOtherWritePathTests(unittest.TestCase):
    def test_no_other_backend_module_calls_the_assignment_rpcs_or_writes_patient_assignments(self):
        import pathlib
        root = pathlib.Path(__file__).resolve().parents[1] / "app"
        for path in root.rglob("*.py"):
            if path.name == "assignments.py" and path.parent.name == "technician":
                continue
            if path.name == "readiness.py":  # only lists function names to check that they exist; it never calls them
                continue
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("technician_assign_physician", text, path)
            self.assertNotIn("technician_reassign_physician", text, path)
            self.assertNotIn("technician_revoke_physician", text, path)
            if "patient_assignments" in text:
                self.assertNotIn('"POST"', text.split("patient_assignments")[1][:200], path)


if __name__ == "__main__":
    unittest.main()
