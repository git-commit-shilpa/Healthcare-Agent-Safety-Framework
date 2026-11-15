"""Official medical history and AI context see only authoritative prescription revisions (hardening 2)."""

import unittest
from unittest.mock import patch

import app.main  # noqa: F401  (loads the app first, as the other test modules do)
from app.physician.patients import authoritative_prescriptions
from tests.test_care_plans import care_db, rx
from tests.test_physician import MINE, Base


def tagged(prescription_id, key, revision, draft_of, status="Active", reason=None):
    return {**rx(prescription_id, key, revision, status, reason), "draft_of_care_plan_id": draft_of}


class AuthoritativeFilterTests(unittest.IsolatedAsyncioTestCase):
    async def run_filter(self, prescriptions, links, published):
        db = care_db()
        db.tables["care_plan_prescriptions"] = links
        db.tables["care_plan_status_log"] = [{"care_plan_id": i, "event": "published", "created_at": "x"} for i in published]
        with patch("app.main._service_role_key", return_value="k"), patch("app.main._request_supabase", new=db.request):
            return [r["prescription_id"] for r in await authoritative_prescriptions(prescriptions)]

    async def test_legacy_untagged_rows_are_always_official_and_cost_no_extra_queries(self):
        db = care_db()
        with patch("app.main._service_role_key", return_value="k"), patch("app.main._request_supabase", new=db.request):
            result = await authoritative_prescriptions([rx(1, 1, 1), rx(2, 2, 1)])
        self.assertEqual([r["prescription_id"] for r in result], [1, 2])
        self.assertEqual(db.calls, [])

    async def test_a_draft_revision_is_official_only_after_a_plan_containing_it_is_published(self):
        rows = [rx(1, 1, 1), tagged(2, 1, 2, draft_of=7), tagged(3, 2, 1, draft_of=7, status="Discontinued", reason="r")]
        links = [{"care_plan_id": 7, "prescription_id": 2}, {"care_plan_id": 7, "prescription_id": 3}]
        self.assertEqual(await self.run_filter(rows, links, published=[]), [1])
        self.assertEqual(await self.run_filter(rows, links, published=[7]), [1, 2, 3])

    async def test_a_draft_row_carried_into_a_later_published_revision_becomes_official(self):
        rows = [tagged(2, 1, 2, draft_of=7)]
        links = [{"care_plan_id": 7, "prescription_id": 2}, {"care_plan_id": 8, "prescription_id": 2}]
        self.assertEqual(await self.run_filter(rows, links, published=[8]), [2])


class HistoryAndAiUseOnlyOfficialRevisionsTests(Base):
    async def test_history_ignores_unpublished_drafts_and_discontinuations_until_publication(self):
        db = care_db()
        db.tables["patient_prescriptions"] = [rx(1, 1, 1), tagged(2, 1, 2, 7, "Discontinued", "Fictional side effect")]
        db.tables["care_plan_prescriptions"] = [{"care_plan_id": 7, "prescription_id": 2}]
        db.tables["care_plan_status_log"] = []
        response, _ = await self.call("GET", f"/patients/{MINE}/history?include_revisions=true", db=db)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual([(p["prescription_key"], p["revision"], p["status"]) for p in body["prescriptions"]], [(1, 1, "Active")])
        self.assertEqual([(p["revision"]) for p in body["all_revisions"]["prescriptions"]], [1])

        db.tables["care_plan_status_log"] = [{"care_plan_id": 7, "event": "published", "created_at": "x"}]
        response, _ = await self.call("GET", f"/patients/{MINE}/history", db=db)
        self.assertEqual([(p["revision"], p["status"]) for p in response.json()["prescriptions"]], [(2, "Discontinued")])


if __name__ == "__main__":
    unittest.main()
