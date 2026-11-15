"""Prescriptions & Follow-ups: Physician authoring (assigned patients only) and the Patient's read-only published view."""

import os
import pathlib
import unittest
from datetime import date, timedelta
from unittest.mock import patch

import httpx

from app.main import CurrentUser, Role, app, get_current_user
from tests.fake_supabase import FakeSupabase
from tests.readiness_support import migrations_missing
from tests.test_physician import ALL, MINE, NOT_MINE, ME, Base, make_db

FUTURE = (date.today() + timedelta(days=14)).isoformat()
MED = {"medication": "Fictional-Med A", "strength": "10 mg", "dosage": "1 tablet", "route": "Oral",
       "frequency": "Twice daily", "duration": "7 days", "instructions": "With food"}


def plan_row(care_plan_id, plan_key, revision, patient_id=MINE, note="PHYSICIAN INTERNAL"):
    return {"care_plan_id": care_plan_id, "plan_key": plan_key, "revision": revision, "patient_id": patient_id,
            "appointment_id": None, "physician_user_id": ME, "follow_up_date": FUTURE, "follow_up_time_pref": "Morning",
            "follow_up_reason": "Review progress", "recommended_tests": "Fictional blood test",
            "lifestyle_suggestions": "Walk daily", "precautions": "Avoid alcohol",
            "patient_instructions": f"Instructions r{revision}", "internal_note": note, "created_at": "2026-02-01T00:00:00Z"}


def rx(prescription_id, key, revision, status="Active", reason=None, patient_id=MINE):
    return {"prescription_id": prescription_id, "prescription_key": key, "revision": revision, "patient_id": patient_id,
            "physician_user_id": ME, "medication": f"Med {key}", "strength": "10 mg", "dosage": "1", "route": "Oral",
            "frequency": "Daily", "duration_text": "7 days", "instructions": "With food", "status": status,
            "discontinue_reason": reason}


def care_db():
    db = make_db()
    db.tables["users"] += [{"user_id": ME, "name": "Dr Fictional"}]
    db.tables["patients"][0]["user_id"] = 2
    db.tables["care_plans"] = [
        plan_row(1, 1, 1),                      # published
        plan_row(2, 1, 2),                      # newer revision: only reviewed, NOT published
        plan_row(3, 2, 1),                      # a draft only
        plan_row(4, 3, 1, patient_id=NOT_MINE),  # another patient's published plan
    ]
    db.tables["care_plan_status_log"] = [
        {"care_plan_id": 1, "event": "reviewed", "created_at": "2026-02-01T01:00:00Z"},
        {"care_plan_id": 1, "event": "published", "created_at": "2026-02-01T02:00:00Z"},
        {"care_plan_id": 2, "event": "reviewed", "created_at": "2026-02-02T01:00:00Z"},
        {"care_plan_id": 4, "event": "published", "created_at": "2026-02-01T02:00:00Z"},
    ]
    db.tables["patient_prescriptions"] = [
        rx(10, 1, 1), rx(11, 1, 2, "Discontinued", "INTERNAL SIDE EFFECT"), rx(12, 2, 1), rx(13, 3, 1, patient_id=NOT_MINE)]
    db.tables["care_plan_prescriptions"] = [
        {"care_plan_id": 1, "prescription_id": 10}, {"care_plan_id": 2, "prescription_id": 11},
        {"care_plan_id": 3, "prescription_id": 12}, {"care_plan_id": 4, "prescription_id": 13}]
    db.rpc["physician_save_care_plan"] = lambda p: {"care_plan_id": 9, "plan_key": p["p_plan_key"] or 5, "revision": 1, "status": "Draft"}
    db.rpc["physician_advance_care_plan"] = lambda p: {"care_plan_id": p["p_care_plan_id"],
                                                        "status": "Reviewed" if p["p_event"] == "reviewed" else "Published"}
    return db


class PhysicianCarePlanTests(Base):
    async def test_the_list_is_for_assigned_patients_only_shows_status_and_the_internal_note_and_is_audited(self):
        response, db = await self.call("GET", f"/patients/{MINE}/care-plans", db=care_db())
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual([(p["care_plan_id"], p["status"]) for p in body], [(3, "Draft"), (2, "Reviewed"), (1, "Published")])
        self.assertEqual(body[2]["internal_note"], "PHYSICIAN INTERNAL")
        self.assertEqual([m["status"] for m in body[1]["medications"]], ["Discontinued"])
        self.assertEqual(db.rpc_calls[0][0], "physician_record_access")
        response, db = await self.call("GET", f"/patients/{NOT_MINE}/care-plans", db=care_db())
        self.assertEqual(response.status_code, 404)
        self.assertNotIn("care_plans", db.read_tables())

    async def test_saving_sends_only_the_account_id_the_plan_and_the_medications(self):
        body = {"appointment_id": 7, "follow_up_date": FUTURE, "follow_up_time_pref": "Morning", "follow_up_reason": "Review",
                "recommended_tests": "Blood test", "patient_instructions": "Take with food", "internal_note": "private",
                "medications": [MED, {**MED, "prescription_id": 10, "discontinue_reason": "Fictional side effect"}]}
        response, db = await self.call("POST", f"/patients/{MINE}/care-plans", body, db=care_db())
        self.assertEqual((response.status_code, response.json()["status"]), (201, "Draft"))
        name, payload = db.rpc_calls[0]
        self.assertEqual((name, payload["p_actor_user_id"], payload["p_patient_id"]), ("physician_save_care_plan", ME, MINE))
        self.assertEqual(payload["p_medications"][1]["prescription_id"], 10)
        self.assertEqual(payload["p_internal_note"], "private")

    async def test_invalid_bodies_and_unassigned_patients_never_reach_the_database(self):
        for body in ({"follow_up_date": "2000-01-01", "recommended_tests": "x"}, {"physician_id": 9, "recommended_tests": "x"},
                     {"recommended_tests": "x", "medications": [{**MED, "medication": "X"}]},
                     {"recommended_tests": "x", "follow_up_time_pref": "Midnight"}):
            response, db = await self.call("POST", f"/patients/{MINE}/care-plans", body, db=care_db())
            self.assertEqual(response.status_code, 422, body)
            self.assertEqual(db.rpc_calls, [])
        response, db = await self.call("POST", f"/patients/{NOT_MINE}/care-plans", {"recommended_tests": "x"}, db=care_db())
        self.assertEqual(response.status_code, 404)
        self.assertEqual(db.rpc_calls, [])

    async def test_review_and_publish_are_separate_database_steps_with_the_account_id(self):
        for step, event in (("review", "reviewed"), ("publish", "published")):
            response, db = await self.call("POST", f"/care-plans/2/{step}", db=care_db())
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(db.rpc_calls, [("physician_advance_care_plan", {"p_actor_user_id": ME, "p_care_plan_id": 2, "p_event": event})])

    async def test_a_physician_without_the_permission_and_other_roles_are_refused(self):
        self.user(perms=[p for p in ALL if p != "manage_treatment_plans"])
        response, db = await self.call("POST", f"/patients/{MINE}/care-plans", {"recommended_tests": "x"}, db=care_db())
        self.assertEqual((response.status_code, db.rpc_calls), (403, []))
        for role in (Role.TECHNICIAN, Role.PATIENT, Role.ADMIN):
            self.user(role=role)
            for method, path, body in (("GET", f"/patients/{MINE}/care-plans", None),
                                       ("POST", f"/patients/{MINE}/care-plans", {"recommended_tests": "x"}),
                                       ("POST", "/care-plans/1/review", None), ("POST", "/care-plans/1/publish", None)):
                response, db = await self.call(method, path, body, db=care_db())
                self.assertEqual(response.status_code, 403, (role, path))
                self.assertEqual(db.rpc_calls, [])


class CarePlanLookupTests(Base):
    async def test_an_assigned_patient_with_no_care_plans_gets_200_and_an_empty_list(self):
        db = care_db()
        db.tables["care_plans"] = []
        db.tables["care_plan_status_log"] = []
        response, _ = await self.call("GET", f"/patients/{MINE}/care-plans", db=db)
        self.assertEqual((response.status_code, response.json()), (200, []))

    async def test_a_missing_care_plans_table_is_a_safe_503_not_a_leak_and_not_an_empty_list(self):
        db = care_db()
        real = db.request

        async def request(path, **kw):
            if path.endswith("/care_plans"):
                return httpx.Response(404, json={"code": "PGRST205", "message": "Could not find the table public.care_plans SECRET"})
            return await real(path, **kw)

        db.request = request
        response, _ = await self.call("GET", f"/patients/{MINE}/care-plans", db=db)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("SECRET", response.text)
        self.assertNotIn("PGRST", response.text)


class PatientCareViewTests(unittest.IsolatedAsyncioTestCase):
    async def asyncTearDown(self):
        app.dependency_overrides.pop(get_current_user, None)

    def user(self, role=Role.PATIENT, user_id=2):
        app.dependency_overrides[get_current_user] = lambda: CurrentUser(
            user_id=user_id, email="p@example.test", role=role, permissions=[])

    async def get(self, db=None):
        db = db or care_db()
        with patch("app.main._service_role_key", return_value="k"), patch("app.main._request_supabase", new=db.request):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
                return await c.get("/api/patient/care-plan"), db

    async def test_only_my_published_revision_is_shown_without_internal_text(self):
        self.user()
        response, db = await self.get()
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual([(p["plan_key"], p["revision"]) for p in body["plans"]], [(1, 1)])  # not the unpublished r2, draft, or others
        plan = body["plans"][0]
        self.assertEqual((plan["patient_instructions"], plan["physician_name"], plan["follow_up_time_pref"]),
                         ("Instructions r1", "Dr Fictional", "Morning"))
        self.assertEqual([m["medication"] for m in plan["medications"]], ["Med 1"])
        for secret in ("PHYSICIAN INTERNAL", "INTERNAL SIDE EFFECT", "internal_note", "discontinue_reason", "Instructions r2"):
            self.assertNotIn(secret, response.text)
        self.assertEqual([c for c in db.calls if c[0] != "GET"], [])  # read-only

    async def test_medication_history_only_includes_published_plan_medications(self):
        self.user()
        db = care_db()
        db.tables["care_plan_status_log"].append({"care_plan_id": 2, "event": "published", "created_at": "2026-02-03T00:00:00Z"})
        response, _ = await self.get(db)
        body = response.json()
        self.assertEqual([(p["revision"]) for p in body["plans"]], [2])  # the newly published revision is now current
        self.assertEqual([(h["prescription_key"], h["revision"], h["status"]) for h in body["medication_history"]],
                         [(1, 2, "Discontinued"), (1, 1, "Active")])
        self.assertNotIn("Med 2", response.text)       # the draft-only medication never appears
        self.assertNotIn("Med 3", response.text)       # nor another patient's

    async def test_only_the_patient_role_and_only_with_the_module_enabled(self):
        for role in (Role.PHYSICIAN, Role.TECHNICIAN, Role.ADMIN):
            self.user(role=role)
            response, _ = await self.get()
            self.assertEqual(response.status_code, 403, role)
        self.user()
        with migrations_missing("physician"):
            response, _ = await self.get()
        self.assertEqual((response.status_code, response.json()["code"]), (503, "migration_required"))

    async def test_a_patient_with_no_published_plan_gets_an_empty_view(self):
        self.user(user_id=6)  # patient 102: only has plan 4 published... assigned to another user id
        db = care_db()
        db.tables["care_plan_status_log"] = []
        response, _ = await self.get(db)
        self.assertEqual(response.json(), {"plans": [], "medication_history": []})

    async def test_there_is_no_patient_write_endpoint(self):
        paths = [(m, p) for p, ops in app.openapi()["paths"].items() if p.startswith("/api/patient/care-plan") for m in ops]
        self.assertEqual(paths, [("get", "/api/patient/care-plan")])


class NoOtherWritePathTests(unittest.TestCase):
    def test_the_ai_assistant_and_other_modules_never_call_the_care_plan_functions(self):
        root = pathlib.Path(__file__).resolve().parents[1] / "app"
        for path in root.rglob("*.py"):
            if path.name in ("care_plans.py", "readiness.py"):  # readiness only lists names to check they exist
                continue
            text = path.read_text(encoding="utf-8")
            for name in ("physician_save_care_plan", "physician_advance_care_plan"):
                self.assertNotIn(name, text, path)
        for name in ("appointments.py",):
            self.assertNotIn("care_plan", (root / "scheduling" / "service.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
