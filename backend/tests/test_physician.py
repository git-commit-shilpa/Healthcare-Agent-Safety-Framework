"""Physician module: authorization, assigned patients, clinical records, appointments, referrals.

Uses the in-memory PostgREST stand-in, so these tests prove the application's query scoping,
payloads and error handling. Database behaviour (RLS, append-only tables, transactions) is
exercised by backend/tests/pg/test_physician_module.py, which runs only when a local Postgres
is available. All data is fictional.
"""

import httpx
import json
import os
import re
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from app.main import CurrentUser, Role, app, get_current_user
from tests.readiness_support import migrations_missing
from app.physician.permissions import PHYSICIAN_ACTIONS
from tests.fake_supabase import FakeSupabase

ROOT = Path(__file__).resolve().parents[2]
BASE = "/api/physician"
ALL = list(PHYSICIAN_ACTIONS)
ME, OTHER_PHYSICIAN, TECHNICIAN = 4, 5, 3
MINE, NOT_MINE = 101, 102  # patient 101 is assigned to physician 4; 102 only to physician 5
NOW = datetime.now(timezone.utc)


def iso(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%S+00:00")


def rpc_error(code, reason, status=400):
    return httpx.Response(status, json={"code": code, "details": reason, "message": "SECRET DATABASE TEXT"})


def make_db():
    db = FakeSupabase(
        users=[
            {"user_id": 2, "name": "Fictional Patient A"}, {"user_id": 6, "name": "Fictional Patient B"},
        ],
        patients=[
            {"patient_id": MINE, "user_id": 2, "age": 40, "medical_condition": "Fictional condition A",
             "treatment": "Fictional treatment A"},
            {"patient_id": NOT_MINE, "user_id": 6, "age": 55, "medical_condition": "Fictional condition B",
             "treatment": "Fictional treatment B"},
        ],
        patient_assignments=[
            {"patient_id": MINE, "staff_user_id": ME}, {"patient_id": MINE, "staff_user_id": TECHNICIAN},
            {"patient_id": NOT_MINE, "staff_user_id": OTHER_PHYSICIAN},
        ],
        patient_diagnoses=[
            {"diagnosis_id": 1, "diagnosis_key": 1, "revision": 1, "patient_id": MINE, "physician_user_id": ME,
             "condition_text": "Old wording", "icd_code": None, "status": "Active", "note": None,
             "source_proposal_id": None, "created_at": "2026-01-01T00:00:00+00:00"},
            {"diagnosis_id": 2, "diagnosis_key": 1, "revision": 2, "patient_id": MINE, "physician_user_id": OTHER_PHYSICIAN,
             "condition_text": "Fictional diagnosis", "icd_code": "X00", "status": "Active", "note": "n",
             "source_proposal_id": 7, "created_at": "2026-01-02T00:00:00+00:00"},
            {"diagnosis_id": 3, "diagnosis_key": 9, "revision": 1, "patient_id": NOT_MINE, "physician_user_id": OTHER_PHYSICIAN,
             "condition_text": "SOMEONE ELSE'S DIAGNOSIS", "icd_code": None, "status": "Active", "note": None,
             "source_proposal_id": None, "created_at": "2026-01-03T00:00:00+00:00"},
        ],
        patient_prescriptions=[
            {"prescription_id": 1, "prescription_key": 1, "revision": 1, "patient_id": MINE, "physician_user_id": ME,
             "medication": "Fictional medicine", "dosage": "1 unit", "frequency": "daily", "instructions": None,
             "start_date": "2026-01-01", "end_date": None, "status": "Active", "discontinue_reason": None,
             "source_proposal_id": None, "created_at": "2026-01-01T00:00:00+00:00"},
        ],
        treatment_plans=[],
        clinical_notes=[
            {"note_id": 1, "patient_id": MINE, "physician_user_id": ME, "note_type": "note", "body": "Fictional note",
             "appointment_id": None, "source_proposal_id": None, "created_at": "2026-01-01T00:00:00+00:00"},
        ],
        appointments=[
            {"appointment_id": 1, "task_id": 11, "patient_id": MINE, "physician_user_id": ME, "status": "Confirmed",
             "starts_at": iso(NOW - timedelta(hours=1)), "ends_at": iso(NOW - timedelta(minutes=30)),
             "physician_timezone": "UTC", "reason": "PRIVATE REASON"},
            {"appointment_id": 2, "task_id": 12, "patient_id": NOT_MINE, "physician_user_id": ME, "status": "Confirmed",
             "starts_at": iso(NOW + timedelta(days=2)), "ends_at": iso(NOW + timedelta(days=2, minutes=30)),
             "physician_timezone": "UTC", "reason": "x"},
            {"appointment_id": 3, "task_id": 13, "patient_id": MINE, "physician_user_id": ME,
             "status": "Pending Confirmation", "starts_at": iso(NOW + timedelta(days=3)),
             "ends_at": iso(NOW + timedelta(days=3, minutes=30)), "physician_timezone": "UTC", "reason": "x"},
            {"appointment_id": 4, "task_id": 14, "patient_id": NOT_MINE, "physician_user_id": OTHER_PHYSICIAN,
             "status": "Confirmed", "starts_at": iso(NOW - timedelta(hours=2)), "ends_at": iso(NOW - timedelta(hours=1)),
             "physician_timezone": "UTC", "reason": "x"},
        ],
        ai_requests=[
            {"request_id": 21, "requested_by": TECHNICIAN, "patient_id": MINE, "action": "technician_task_approval",
             "request_details": '{"task_id": 31, "category": "medication_request"}', "created_at": "2026-02-01T00:00:00+00:00"},
            {"request_id": 22, "requested_by": 2, "patient_id": MINE, "action": "patient_treatment_correction",
             "request_details": json.dumps({"field": "treatment", "proposed_value": "Fictional new treatment"}),
             "created_at": "2026-02-02T00:00:00+00:00"},
            {"request_id": 23, "requested_by": 6, "patient_id": NOT_MINE, "action": "patient_treatment_correction",
             "request_details": json.dumps({"field": "treatment", "proposed_value": "OTHER PATIENT TEXT"}),
             "created_at": "2026-02-03T00:00:00+00:00"},
            # A correction that is still with the care team: no approval row exists for it.
            {"request_id": 24, "requested_by": 2, "patient_id": MINE, "action": "patient_treatment_correction",
             "request_details": json.dumps({"field": "treatment", "proposed_value": "NOT ESCALATED"}),
             "created_at": "2026-02-04T00:00:00+00:00"},
            {"request_id": 25, "requested_by": TECHNICIAN, "patient_id": MINE, "action": "some_other_action",
             "request_details": None, "created_at": "2026-02-05T00:00:00+00:00"},
            {"request_id": 26, "requested_by": ME, "patient_id": MINE, "action": "technician_task_approval",
             "request_details": None, "created_at": "2026-02-06T00:00:00+00:00"},
        ],
        approvals=[
            {"approval_id": 1, "request_id": 21, "reviewer_id": ME, "status": "Pending", "reviewed_at": None},
            {"approval_id": 2, "request_id": 22, "reviewer_id": ME, "status": "Pending", "reviewed_at": None},
            {"approval_id": 3, "request_id": 23, "reviewer_id": OTHER_PHYSICIAN, "status": "Pending", "reviewed_at": None},
            {"approval_id": 5, "request_id": 25, "reviewer_id": ME, "status": "Pending", "reviewed_at": None},
            {"approval_id": 6, "request_id": 26, "reviewer_id": ME, "status": "Pending", "reviewed_at": None},
        ],
        technician_tasks=[
            {"task_id": 31, "patient_id": MINE, "category": "medication_request", "title": "Fictional refill question",
             "description": "Fictional description", "status": "Awaiting Physician", "approval_request_id": 21},
            {"task_id": 32, "patient_id": MINE, "category": "record_correction", "title": "Record correction",
             "description": None, "status": "Awaiting Physician", "approval_request_id": 22},
        ],
        technician_task_events=[
            {"event_id": 1, "task_id": 31, "internal_note": "Earlier unrelated note", "approval_request_id": None},
            {"event_id": 2, "task_id": 31, "internal_note": "Fictional internal case note", "approval_request_id": 21},
        ],
        physician_referral_responses=[],
        physician_ai_proposals=[],
    )
    db.rpc["physician_record_access"] = lambda p: {"patient_id": p["p_patient_id"]}
    return db


class Base(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.user()

    async def asyncTearDown(self):
        app.dependency_overrides.pop(get_current_user, None)

    def user(self, role=Role.PHYSICIAN, perms=ALL, user_id=ME):
        app.dependency_overrides[get_current_user] = lambda: CurrentUser(
            user_id=user_id, email="dr@example.test", role=role, permissions=list(perms))

    async def call(self, method, path, body=None, db=None):
        db = db or make_db()
        with patch("app.main._service_role_key", return_value="k"), \
                patch("app.main._request_supabase", new=db.request):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
                return await c.request(method, f"{BASE}{path}", json=body), db


def module_endpoints():
    """(METHOD, concrete path) for every route this module adds (the schedule routes are older)."""
    found = []
    for path, operations in app.openapi()["paths"].items():
        if path.startswith(BASE) and not path.startswith(f"{BASE}/schedule"):
            concrete = re.sub(r"\{[a-z_]+\}", "1", path).removeprefix(BASE)
            found += [(method.upper(), concrete) for method in operations]
    return found


class AuthorizationTests(Base):
    def test_the_module_exposes_the_expected_routes(self):
        endpoints = module_endpoints()
        self.assertEqual(len(endpoints), 25)
        for expected in (("GET", "/patients/1/history"), ("POST", "/prescriptions/1/discontinue"),
                         ("POST", "/approvals/1/decision"), ("POST", "/assistant/chat"),
                         ("GET", "/patients/1/care-plans"), ("POST", "/patients/1/care-plans"),
                         ("POST", "/care-plans/1/review"), ("POST", "/care-plans/1/publish")):
            self.assertIn(expected, endpoints)

    async def test_unauthenticated_callers_are_rejected_on_every_route(self):
        app.dependency_overrides.pop(get_current_user, None)
        for method, path in module_endpoints():
            with self.subTest(method=method, path=path):
                response, db = await self.call(method, path)
                self.assertEqual(response.status_code, 401, response.text)
                self.assertEqual((db.calls, db.rpc_calls), ([], []))

    async def test_other_roles_are_rejected_on_every_route_without_touching_the_database(self):
        for role in (Role.ADMIN, Role.PATIENT, Role.TECHNICIAN):
            self.user(role=role, perms=ALL)  # every Physician permission: the ROLE is what blocks
            for method, path in module_endpoints():
                with self.subTest(role=role.value, method=method, path=path):
                    response, db = await self.call(method, path)
                    self.assertEqual(response.status_code, 403, response.text)
                    self.assertEqual((db.calls, db.rpc_calls), ([], []))

    async def test_a_physician_without_the_permission_row_is_rejected(self):
        self.user(perms=[])
        for method, path in module_endpoints():
            if path == "/me":
                continue
            with self.subTest(method=method, path=path):
                response, db = await self.call(method, path)
                self.assertEqual(response.status_code, 403, response.text)
                self.assertEqual((db.calls, db.rpc_calls), ([], []))

    async def test_missing_migration_is_fail_closed_and_other_roles_never_learn_it(self):
        with migrations_missing("physician"):
            for method, path in module_endpoints():
                with self.subTest(method=method, path=path):
                    self.user()
                    response, db = await self.call(method, path)
                    self.assertEqual((response.status_code, response.json()["code"]), (503, "migration_required"))
                    self.assertEqual((db.calls, db.rpc_calls), ([], []))
                    for role in (Role.PATIENT, Role.TECHNICIAN, Role.ADMIN):
                        self.user(role=role)
                        response, db = await self.call(method, path)
                        self.assertEqual(response.status_code, 403, role)  # the wrong role is refused first
                    self.user(role=Role.TECHNICIAN)
                    response, _ = await self.call(method, path)
                    self.assertEqual(response.status_code, 403)

    async def test_account_lists_only_physician_permissions(self):
        self.user(perms=["manage_diagnoses", "manage_users"])
        response, _ = await self.call("GET", "/me")
        self.assertEqual(response.json()["permissions"], ["manage_diagnoses"])
        self.assertEqual(response.json()["role"], "physician")

    async def test_a_physician_gains_no_admin_patient_or_technician_access(self):
        with patch("app.main._request_supabase", new=make_db().request):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                for path in ("/api/admin/overview", "/api/patient/my-record", "/api/technician/patients"):
                    self.assertEqual((await client.get(path)).status_code, 403, path)


class PatientTests(Base):
    async def test_only_assigned_patients_are_listed(self):
        response, db = await self.call("GET", "/patients")
        self.assertEqual([p["patient_id"] for p in response.json()], [MINE])
        self.assertEqual(response.json()[0]["name"], "Fictional Patient A")
        self.assertNotIn("Fictional Patient B", response.text)
        assignment_query = next(c for c in db.calls if c[1].endswith("patient_assignments"))
        self.assertEqual(assignment_query[2]["staff_user_id"], f"eq.{ME}")

    async def test_unassigned_and_unknown_patients_are_the_same_404_and_nothing_is_read(self):
        for patient_id in (NOT_MINE, 999):
            for path in (f"/patients/{patient_id}", f"/patients/{patient_id}/history"):
                with self.subTest(path=path):
                    response, db = await self.call("GET", path)
                    self.assertEqual((response.status_code, response.json()["detail"]), (404, "Patient not found."))
                    self.assertEqual(db.read_tables(), ["patient_assignments"])
                    self.assertEqual(db.rpc_calls, [])
                    self.assertEqual(db.audits()[0]["event_type"], "physician.patient.access_denied")
                    self.assertEqual(json.loads(db.audits()[0]["details"]), {"patient_id": patient_id})

    async def test_history_shows_the_latest_revision_of_each_record_for_this_patient_only(self):
        response, db = await self.call("GET", f"/patients/{MINE}/history")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(len(body["diagnoses"]), 1)
        diagnosis = body["diagnoses"][0]
        self.assertEqual((diagnosis["condition_text"], diagnosis["revision"], diagnosis["revisions"]),
                         ("Fictional diagnosis", 2, 2))
        self.assertEqual((diagnosis["recorded_by_me"], diagnosis["from_ai_draft"]), (False, True))
        self.assertEqual(body["prescriptions"][0]["medication"], "Fictional medicine")
        self.assertEqual(body["notes"][0]["body"], "Fictional note")
        self.assertEqual([a["appointment_id"] for a in body["appointments"]], [3, 1])
        self.assertNotIn("SOMEONE ELSE", response.text)
        self.assertNotIn("PRIVATE REASON", response.text)
        self.assertEqual(db.rpc_calls, [("physician_record_access",
                                         {"p_actor_user_id": ME, "p_patient_id": MINE, "p_scope": "history"})])

    async def test_include_revisions_returns_every_revision_of_assigned_patients_only(self):
        response, db = await self.call("GET", f"/patients/{MINE}/history?include_revisions=true")
        self.assertEqual(response.status_code, 200, response.text)
        revisions = response.json()["all_revisions"]
        self.assertEqual([(d["diagnosis_key"], d["revision"]) for d in revisions["diagnoses"]], [(1, 2), (1, 1)])
        self.assertEqual(len(revisions["prescriptions"]), 1)
        self.assertNotIn("SOMEONE ELSE", response.text)
        response, _ = await self.call("GET", f"/patients/{MINE}/history")
        self.assertIsNone(response.json()["all_revisions"])
        response, db = await self.call("GET", f"/patients/{NOT_MINE}/history?include_revisions=true")
        self.assertEqual(response.status_code, 404)
        self.assertNotIn("patient_diagnoses", db.read_tables())

    async def test_if_the_read_cannot_be_audited_nothing_is_shown(self):
        db = make_db()
        db.rpc["physician_record_access"] = lambda p: httpx.Response(500, json={})
        response, db = await self.call("GET", f"/patients/{MINE}/history", db=db)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("patient_diagnoses", db.read_tables())
        self.assertNotIn("Fictional", response.text)

    async def test_dashboard_counts_only_the_callers_work(self):
        response, _ = await self.call("GET", "/dashboard")
        self.assertEqual(response.json(), {"assigned_patients": 1, "pending_approvals": 2,
                                           "confirmed_appointments": 2, "open_ai_proposals": 0})
        with migrations_missing("appointments"):
            response, db = await self.call("GET", "/dashboard")
        self.assertIsNone(response.json()["confirmed_appointments"])
        self.assertNotIn("appointments", db.read_tables())


WRITES = [
    # (path, body, rpc name, result, expected payload beyond the actor)
    (f"/patients/{MINE}/diagnoses", {"condition_text": "Fictional diagnosis", "icd_code": "X00"},
     "physician_add_diagnosis", {"diagnosis_key": 5, "revision": 1},
     {"p_patient_id": MINE, "p_condition": "Fictional diagnosis", "p_icd_code": "X00", "p_status": "Active",
      "p_note": None, "p_proposal_id": None}),
    ("/diagnoses/1", {"condition_text": "Fictional diagnosis", "status": "Resolved", "note": " resolved "},
     "physician_update_diagnosis", {"diagnosis_key": 1, "revision": 3},
     {"p_diagnosis_key": 1, "p_condition": "Fictional diagnosis", "p_icd_code": None, "p_status": "Resolved",
      "p_note": "resolved", "p_proposal_id": None}),
    (f"/patients/{MINE}/prescriptions",
     {"medication": "Fictional medicine", "dosage": "1 unit", "frequency": "daily", "start_date": "2030-01-01"},
     "physician_create_prescription", {"prescription_key": 6, "revision": 1},
     {"p_patient_id": MINE, "p_medication": "Fictional medicine", "p_dosage": "1 unit", "p_frequency": "daily",
      "p_instructions": None, "p_start_date": "2030-01-01", "p_end_date": None, "p_proposal_id": None}),
    ("/prescriptions/1", {"medication": "Fictional medicine", "dosage": "2 units", "frequency": "daily"},
     "physician_update_prescription", {"prescription_key": 1, "revision": 2},
     {"p_prescription_key": 1, "p_medication": "Fictional medicine", "p_dosage": "2 units", "p_frequency": "daily",
      "p_instructions": None, "p_end_date": None}),
    ("/prescriptions/1/discontinue", {"reason": "Fictional reason"},
     "physician_discontinue_prescription", {"prescription_key": 1, "revision": 3},
     {"p_prescription_key": 1, "p_reason": "Fictional reason"}),
    (f"/patients/{MINE}/treatment-plans", {"title": "Fictional plan", "plan_text": "Fictional steps"},
     "physician_create_treatment_plan", {"plan_key": 7, "revision": 1},
     {"p_patient_id": MINE, "p_title": "Fictional plan", "p_goals": None, "p_plan_text": "Fictional steps",
      "p_review_date": None, "p_proposal_id": None}),
    ("/treatment-plans/7", {"title": "Fictional plan", "plan_text": "Fictional steps", "status": "Completed"},
     "physician_update_treatment_plan", {"plan_key": 7, "revision": 2},
     {"p_plan_key": 7, "p_title": "Fictional plan", "p_goals": None, "p_plan_text": "Fictional steps",
      "p_review_date": None, "p_status": "Completed"}),
    (f"/patients/{MINE}/notes", {"note_type": "consultation_observation", "body": "Fictional observation", "appointment_id": 1},
     "physician_add_clinical_note", {"note_id": 8},
     {"p_patient_id": MINE, "p_note_type": "consultation_observation", "p_body": "Fictional observation",
      "p_appointment_id": 1, "p_proposal_id": None}),
]


class ClinicalWriteTests(Base):
    async def test_every_write_is_one_rpc_with_the_verified_physician_and_all_parameters(self):
        for path, body, name, result, expected in WRITES:
            with self.subTest(rpc=name):
                db = make_db()
                db.rpc[name] = lambda p, result=result: result
                response, db = await self.call("POST", path, body, db=db)
                self.assertIn(response.status_code, (200, 201), response.text)
                self.assertEqual(db.rpc_calls, [(name, {"p_actor_user_id": ME, **expected})])
                # Nothing is written to a table directly: the database function is the only writer.
                self.assertEqual([c for c in db.calls if c[0] == "POST" and "/rpc/" not in c[1]], [])

    async def test_a_body_can_never_name_the_physician_or_add_unknown_fields(self):
        for path, body, name, _result, _expected in WRITES:
            for extra in ({"physician_user_id": OTHER_PHYSICIAN}, {"p_actor_user_id": OTHER_PHYSICIAN}, {"patient_id": NOT_MINE}):
                with self.subTest(rpc=name, extra=extra):
                    response, db = await self.call("POST", path, {**body, **extra})
                    self.assertEqual(response.status_code, 422)
                    self.assertEqual(db.rpc_calls, [])

    async def test_writes_for_an_unassigned_patient_are_404_and_never_reach_the_database_function(self):
        for path, body, name, _result, _expected in WRITES:
            if f"/patients/{MINE}/" not in path:
                continue
            with self.subTest(rpc=name):
                response, db = await self.call("POST", path.replace(str(MINE), str(NOT_MINE)), body)
                self.assertEqual(response.status_code, 404)
                self.assertEqual(db.rpc_calls, [])

    async def test_invalid_input_is_rejected_before_the_database(self):
        cases = [
            (f"/patients/{MINE}/diagnoses", {"condition_text": "x"}),
            (f"/patients/{MINE}/diagnoses", {"condition_text": "Fictional", "status": "Revoked"}),
            (f"/patients/{MINE}/prescriptions", {"medication": "Fictional", "dosage": "", "frequency": "daily"}),
            (f"/patients/{MINE}/prescriptions", {"medication": "Fictional", "dosage": "1", "frequency": "daily",
                                                   "start_date": "2030-02-01", "end_date": "2030-01-01"}),
            ("/prescriptions/1/discontinue", {"reason": "no"}),
            ("/prescriptions/1/discontinue", {}),
            (f"/patients/{MINE}/treatment-plans", {"title": "Fictional plan"}),
            (f"/patients/{MINE}/notes", {"note_type": "diagnosis", "body": "Fictional"}),
            (f"/patients/{MINE}/notes", {"body": "x" * 4001}),
            (f"/patients/{MINE}/diagnoses", {"condition_text": "Fictional", "proposal_id": 0}),
        ]
        for path, body in cases:
            with self.subTest(path=path, body=body):
                response, db = await self.call("POST", path, body)
                self.assertEqual(response.status_code, 422, response.text)
                self.assertEqual(db.rpc_calls, [])

    async def test_an_ai_draft_is_authorized_only_by_the_physicians_own_submit(self):
        db = make_db()
        db.rpc["physician_create_prescription"] = lambda p: {"prescription_key": 6, "revision": 1}
        body = {"medication": "Fictional medicine", "dosage": "1 unit", "frequency": "daily", "proposal_id": 44}
        response, db = await self.call("POST", f"/patients/{MINE}/prescriptions", body, db=db)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(db.rpc_calls[0][1]["p_proposal_id"], 44)

    async def test_database_refusals_become_safe_messages(self):
        cases = [("PT409", "invalid_state", 409, "current state"), ("PT404", "not_found", 404, "Not found."),
                 ("PT403", "permission_missing", 403, "permission"), ("PT422", "invalid_input", 422, "check the details"),
                 ("PT422", "note_required", 422, "written reason")]
        for code, reason, status, text in cases:
            with self.subTest(reason=reason):
                db = make_db()
                db.rpc["physician_discontinue_prescription"] = lambda p, c=code, r=reason: rpc_error(c, r)
                response, _ = await self.call("POST", "/prescriptions/1/discontinue", {"reason": "Fictional reason"}, db=db)
                self.assertEqual(response.status_code, status)
                self.assertIn(text, response.json()["detail"])
                self.assertNotIn("SECRET", response.text)

    async def test_an_unconfirmed_outcome_is_reported_honestly(self):
        db = make_db()
        db.rpc["physician_add_diagnosis"] = lambda p: httpx.Response(504)
        response, _ = await self.call("POST", f"/patients/{MINE}/diagnoses", {"condition_text": "Fictional"}, db=db)
        self.assertEqual((response.status_code, response.json()["code"]), (504, "unconfirmed"))


class AppointmentTests(Base):
    async def test_only_my_confirmed_appointments_and_no_clinical_or_free_text(self):
        response, _ = await self.call("GET", "/appointments")
        items = response.json()
        self.assertEqual([a["appointment_id"] for a in items], [1, 2])
        self.assertNotIn("PRIVATE REASON", response.text)
        # A patient who booked me but is not assigned to me: name only, no way into the record.
        self.assertEqual([a["patient_id"] for a in items], [MINE, None])
        # Only an appointment that has started can be marked completed.
        self.assertEqual([a["can_complete"] for a in items], [True, False])

    async def test_completing_is_one_database_function_and_never_a_direct_write(self):
        db = make_db()
        db.rpc["physician_complete_appointment"] = lambda p: {
            "appointment_id": p["p_appointment_id"], "signed_off": True, "signed_at": "2026-03-01T10:00:00+00:00",
            "status": "Confirmed"}
        response, db = await self.call("POST", "/appointments/1/complete", db=db)
        # A sign-off: the Technician-owned appointment status is reported, never changed here.
        self.assertEqual(response.json(), {"appointment_id": 1, "signed_off": True,
                                           "signed_at": "2026-03-01T10:00:00+00:00", "status": "Confirmed"})
        self.assertEqual(db.rpc_calls, [("physician_complete_appointment", {"p_actor_user_id": ME, "p_appointment_id": 1})])
        self.assertEqual([c for c in db.calls if c[0] != "GET" and "/rpc/" not in c[1]], [])

    async def test_a_second_sign_off_is_a_409(self):
        db = make_db()
        db.rpc["physician_complete_appointment"] = lambda p: rpc_error("PT409", "already_signed_off")
        response, _ = await self.call("POST", "/appointments/1/complete", db=db)
        self.assertEqual(response.status_code, 409)
        self.assertNotIn("SECRET DATABASE TEXT", response.text)

    async def test_a_signed_off_appointment_can_no_longer_be_signed_off_and_status_stays_technician_owned(self):
        db = make_db()
        db.tables["consultation_signoffs"] = [
            {"appointment_id": 1, "physician_user_id": ME}, {"appointment_id": 2, "physician_user_id": OTHER_PHYSICIAN}]
        response, _ = await self.call("GET", "/appointments", db=db)
        items = response.json()
        self.assertEqual([(a["status"], a["signed_off"], a["can_complete"]) for a in items],
                         [("Confirmed", True, False), ("Confirmed", False, False)])  # another Physician's row is ignored

    async def test_the_database_refuses_someone_elses_or_unstarted_appointments(self):
        for reason, status in (("not_found", 404), ("invalid_state", 409)):
            db = make_db()
            db.rpc["physician_complete_appointment"] = lambda p, r=reason: rpc_error("PT404" if r == "not_found" else "PT409", r)
            response, _ = await self.call("POST", "/appointments/4/complete", db=db)
            self.assertEqual(response.status_code, status)

    async def test_appointments_need_the_scheduling_migration(self):
        with migrations_missing("appointments"):
            for method, path in (("GET", "/appointments"), ("POST", "/appointments/1/complete")):
                response, db = await self.call(method, path)
                self.assertEqual((response.status_code, response.json()["code"]), (503, "migration_required"))
                self.assertEqual((db.calls, db.rpc_calls), ([], []))

    async def test_there_is_no_endpoint_to_confirm_or_reject_an_appointment(self):
        paths = [p for _, p in module_endpoints() if "appointment" in p]
        self.assertEqual(sorted(paths), ["/appointments", "/appointments/1/complete"])


class ApprovalTests(Base):
    async def test_inbox_lists_only_my_reviewable_approvals(self):
        response, _ = await self.call("GET", "/approvals")
        self.assertEqual(response.status_code, 200, response.text)
        # 3 = another Physician's; 5 = unsupported action; 6 = raised by me; request 24 has no approval row.
        self.assertEqual([(a["approval_id"], a["kind"]) for a in response.json()], [(2, "correction"), (1, "referral")])
        self.assertNotIn("Fictional new treatment", response.text)  # the proposed text is not in the list
        self.assertNotIn("OTHER PATIENT TEXT", response.text)
        self.assertNotIn("NOT ESCALATED", response.text)

    async def test_an_approval_for_a_patient_i_am_no_longer_assigned_to_disappears(self):
        db = make_db()
        db.tables["patient_assignments"] = [r for r in db.tables["patient_assignments"] if r["staff_user_id"] != ME]
        response, _ = await self.call("GET", "/approvals", db=db)
        self.assertEqual(response.json(), [])
        response, db = await self.call("POST", "/approvals/1/decision", {"decision": "Approved"}, db=db)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(db.rpc_calls, [])

    async def test_other_physicians_unknown_and_unsupported_approvals_are_404_with_no_hint(self):
        for approval_id in (3, 5, 6, 999):
            with self.subTest(approval_id=approval_id):
                response, db = await self.call("GET", f"/approvals/{approval_id}")
                self.assertEqual((response.status_code, response.json()["detail"]), (404, "Request not found."))
                self.assertNotIn("OTHER PATIENT TEXT", response.text)
                response, db = await self.call("POST", f"/approvals/{approval_id}/decision", {"decision": "Approved"})
                self.assertEqual(response.status_code, 404)
                self.assertEqual(db.rpc_calls, [])

    async def test_a_referral_shows_the_technicians_case_note_to_its_reviewer(self):
        response, _ = await self.call("GET", "/approvals/1")
        body = response.json()
        self.assertEqual((body["kind"], body["title"], body["task_status"]),
                         ("referral", "Fictional refill question", "Awaiting Physician"))
        self.assertEqual(body["internal_note"], "Fictional internal case note")
        self.assertEqual((body["can_decide"], body["can_apply_change"]), (True, False))

    async def test_a_correction_shows_current_and_proposed_text_only_to_its_reviewer(self):
        response, _ = await self.call("GET", "/approvals/2")
        body = response.json()
        self.assertEqual((body["current_treatment"], body["proposed_treatment"]),
                         ("Fictional treatment A", "Fictional new treatment"))
        self.assertEqual((body["can_decide"], body["can_apply_change"]), (True, True))
        self.user(perms=["review_escalation"])  # no update_assigned_record: approving would apply the change
        response, _ = await self.call("GET", "/approvals/2")
        self.assertFalse(response.json()["can_apply_change"])

    async def test_the_decision_is_one_rpc_with_the_verified_physician(self):
        db = make_db()
        db.rpc["physician_decide_approval"] = lambda p: {"approval_id": p["p_approval_id"], "status": p["p_decision"],
                                                          "applied": p["p_decision"] == "Approved"}
        body = {"decision": "Approved", "clarification": "Fictional clinical clarification."}
        response, db = await self.call("POST", "/approvals/2/decision", body, db=db)
        self.assertEqual(response.json(), {"approval_id": 2, "status": "Approved", "applied": True})
        self.assertEqual(db.rpc_calls, [("physician_decide_approval", {
            "p_actor_user_id": ME, "p_approval_id": 2, "p_decision": "Approved",
            "p_clarification": "Fictional clinical clarification."})])
        # Contract: the Technician's tables and the request are only ever read.
        self.assertEqual([c for c in db.calls if c[0] != "GET" and "/rpc/" not in c[1]], [])

    async def test_approving_a_correction_applies_it_so_it_needs_the_record_permission(self):
        self.user(perms=["review_escalation"])  # no update_assigned_record
        response, db = await self.call("POST", "/approvals/2/decision", {"decision": "Approved"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(db.rpc_calls, [])
        # Rejecting a correction and approving a referral change no record, so they stay allowed.
        db = make_db()
        db.rpc["physician_decide_approval"] = lambda p: {"approval_id": p["p_approval_id"], "status": p["p_decision"],
                                                          "applied": False}
        response, db = await self.call(
            "POST", "/approvals/2/decision", {"decision": "Rejected", "clarification": "Fictional reason given."}, db=db)
        self.assertEqual(response.status_code, 200)
        response, db = await self.call("POST", "/approvals/1/decision", {"decision": "Approved"}, db=db)
        self.assertEqual(response.status_code, 200)

    async def test_apply_change_is_no_longer_accepted(self):
        response, db = await self.call("POST", "/approvals/2/decision", {"decision": "Approved", "apply_change": True})
        self.assertEqual(response.status_code, 422)
        self.assertEqual(db.rpc_calls, [])

    async def test_invalid_decisions_are_rejected_before_the_database(self):
        for body in ({"decision": "Rejected"}, {"decision": "Rejected", "clarification": "short"},
                     {"decision": "approved"}, {"decision": "Pending"}, {},
                     {"decision": "Approved", "reviewer_id": OTHER_PHYSICIAN}):
            with self.subTest(body=body):
                response, db = await self.call("POST", "/approvals/2/decision", body)
                self.assertEqual(response.status_code, 422)
                self.assertEqual(db.rpc_calls, [])

    async def test_deciding_twice_is_a_409(self):
        db = make_db()
        db.rpc["physician_decide_approval"] = lambda p: rpc_error("PT409", "already_decided")
        response, _ = await self.call("POST", "/approvals/2/decision", {"decision": "Approved"}, db=db)
        self.assertEqual((response.status_code, response.json()["code"]), (409, "already_decided"))
        self.assertIn("already been decided", response.json()["detail"])

    async def test_a_decided_request_shows_my_clarification_and_can_no_longer_be_decided(self):
        db = make_db()
        db.tables["approvals"][0].update(status="Rejected", reviewed_at="2026-02-07T00:00:00+00:00")
        db.tables["physician_referral_responses"] = [
            {"approval_id": 1, "physician_user_id": ME, "response_text": "Fictional clarification text."}]
        response, _ = await self.call("GET", "/approvals/1", db=db)
        body = response.json()
        self.assertEqual((body["status"], body["clarification"], body["can_decide"]),
                         ("Rejected", "Fictional clarification text.", False))


class RegressionTests(Base):
    """The Physician module is additive: the other modules behave exactly as before."""

    async def test_physician_schedule_routes_depend_on_scheduling_not_on_the_physician_module(self):
        db = FakeSupabase(physician_schedule_rules=[])
        with migrations_missing("physician"):
            response, _ = await self.call("GET", "/schedule/rules", db=db)
        self.assertEqual((response.status_code, response.json()), (200, []))

    def test_no_existing_route_was_removed_or_renamed(self):
        paths = set(app.openapi()["paths"])
        for expected in ("/api/health", "/api/auth/me", "/api/dashboard/{role}", "/api/admin/overview",
                         "/api/admin/users", "/api/patient/my-record", "/api/patient/assistant/chat",
                         "/api/technician/me", "/api/technician/tasks/{task_id}/decision",
                         "/api/physician/schedule/rules", "/api/physician/schedule/appointments"):
            self.assertIn(expected, paths)

    def test_the_other_modules_do_not_import_the_physician_module(self):
        app_dir = ROOT / "backend" / "app"
        for path in app_dir.rglob("*.py"):
            if path.parent.name == "physician" or path.name == "main.py":
                continue
            with self.subTest(file=path.name):
                self.assertNotIn("app.physician", path.read_text(encoding="utf-8"))
        main_lines = [line for line in (app_dir / "main.py").read_text(encoding="utf-8").splitlines() if "physician" in line.lower() and "import" in line]
        self.assertEqual(len([line for line in main_lines if "app.physician" in line]), 1)


class AppointmentReferralBeforeConfirmationTests(Base):
    """An appointment referral addressed to me is visible/answerable before any patient link exists, and nothing else is."""

    @staticmethod
    def referral_db(apt_physician=ME, apt_status="Awaiting Physician", category="appointment_scheduling", action="technician_task_approval"):
        db = make_db()
        db.tables["ai_requests"].append(
            {"request_id": 41, "requested_by": TECHNICIAN, "patient_id": NOT_MINE, "action": action,
             "request_details": None, "created_at": "2026-02-07T00:00:00+00:00"})
        db.tables["approvals"].append({"approval_id": 41, "request_id": 41, "reviewer_id": ME, "status": "Pending", "reviewed_at": None})
        db.tables["technician_tasks"].append(
            {"task_id": 51, "patient_id": NOT_MINE, "category": category, "title": "Appointment request",
             "description": "Fictional appointment", "status": "Awaiting Physician", "approval_request_id": 41})
        db.tables["appointments"] = [
            {"appointment_id": 61, "task_id": 51, "patient_id": NOT_MINE, "physician_user_id": apt_physician,
             "starts_at": iso(NOW + timedelta(days=9)), "physician_timezone": "UTC", "reason": "Fictional visit",
             "status": apt_status}]
        db.rpc["physician_decide_approval"] = lambda p: {"approval_id": p["p_approval_id"], "status": p["p_decision"], "applied": False}
        return db

    async def test_listed_and_openable_with_appointment_details_but_no_patient_record(self):
        db = self.referral_db()
        response, _ = await self.call("GET", "/approvals", db=db)
        self.assertIn(41, [a["approval_id"] for a in response.json()])
        response, db = await self.call("GET", "/approvals/41", db=db)
        body = response.json()
        self.assertEqual((response.status_code, body["kind"], body["appointment_reason"]), (200, "referral", "Fictional visit"))
        self.assertNotIn("Fictional condition B", response.text)
        self.assertNotIn("Fictional treatment B", response.text)
        self.assertNotIn("patients/", [p for p in db.read_tables()])  # the record row itself is never read
        # ...and the record is still closed to me.
        response, _ = await self.call("GET", f"/patients/{NOT_MINE}", db=db)
        self.assertEqual(response.status_code, 404)

    async def test_the_physician_can_respond_through_the_normal_decision_rpc(self):
        db = self.referral_db()
        response, db = await self.call("POST", "/approvals/41/decision",
                                       {"decision": "Approved", "clarification": "Fictional: fine to book."}, db=db)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(db.rpc_calls[0][0], "physician_decide_approval")
        self.assertEqual(db.rpc_calls[0][1]["p_actor_user_id"], ME)

    async def test_it_does_not_apply_to_other_physicians_closed_appointments_corrections_or_other_categories(self):
        cases = {
            "appointment with another Physician": self.referral_db(apt_physician=OTHER_PHYSICIAN),
            "appointment cancelled": self.referral_db(apt_status="Cancelled"),
            "not an appointment task": self.referral_db(category="medication_request"),
            "a correction request": self.referral_db(action="patient_treatment_correction"),
        }
        for name, db in cases.items():
            with self.subTest(name):
                response, _ = await self.call("GET", "/approvals", db=db)
                self.assertNotIn(41, [a["approval_id"] for a in response.json()])
                response, db = await self.call("POST", "/approvals/41/decision", {"decision": "Approved"}, db=db)
                self.assertEqual(response.status_code, 404)
                self.assertEqual(db.rpc_calls, [])


if __name__ == "__main__":
    unittest.main()
