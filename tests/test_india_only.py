import json
import unittest
from pathlib import Path

from fetch_jobs import is_india_job, make_job, normalize_source, reconcile_jobs


CHECKED_AT = "2026-12-16T00:00:00+00:00"
ROOT = Path(__file__).resolve().parent.parent

EXISTING_SOURCE_IDS = {
    "groww", "razorpay", "6sense", "alphasense",
    "deepintent", "gitlab", "neo4j", "commerceiq",
}


def make_posting(posting_id, location, content=""):
    return {
        "id": posting_id,
        "title": "Software Engineer",
        "location": {"name": location},
        "departments": [{"name": "Engineering"}],
        "absolute_url": f"https://example.com/jobs/{posting_id}",
        "content": content,
        "updated_at": "2026-12-16T00:00:00Z",
    }


def india_only_source():
    return normalize_source({
        "id": "acme",
        "company": "Acme",
        "provider": "greenhouse",
        "board_token": "acme",
        "enabled": True,
        "india_only": True,
    })


class IndiaOnlyFilterTests(unittest.TestCase):

    def test_india_city_job_is_kept(self):
        job = make_job(india_only_source(), make_posting(1, "Bengaluru, India"), {})
        self.assertEqual(job["country"], "India")
        self.assertTrue(is_india_job(job))

    def test_india_city_without_country_word_is_kept(self):
        job = make_job(india_only_source(), make_posting(2, "Hyderabad"), {})
        self.assertEqual(job["country"], "India")
        self.assertTrue(is_india_job(job))

    def test_foreign_job_is_filtered_out(self):
        job = make_job(
            india_only_source(), make_posting(3, "San Francisco, United States"), {}
        )
        self.assertEqual(job["india_eligibility"], "not_eligible")
        self.assertFalse(is_india_job(job))

    def test_generic_remote_is_filtered_out(self):
        # Remote alone never implies India eligibility.
        job = make_job(india_only_source(), make_posting(4, "Remote"), {})
        self.assertEqual(job["india_eligibility"], "unclear")
        self.assertFalse(is_india_job(job))

    def test_remote_with_explicit_india_hiring_is_kept(self):
        job = make_job(
            india_only_source(),
            make_posting(5, "Remote", content="We are hiring in India for this role."),
            {},
        )
        self.assertEqual(job["india_eligibility"], "eligible")
        self.assertTrue(is_india_job(job))

    def test_normalize_source_defaults_india_only_false(self):
        source = normalize_source({
            "id": "acme", "company": "Acme",
            "provider": "greenhouse", "board_token": "acme",
        })
        self.assertIs(source["india_only"], False)
        self.assertIs(india_only_source()["india_only"], True)

    def test_filtered_out_job_never_enters_or_closes(self):
        # A previously stored job that an india_only board now returns with a
        # non-India location is dropped as out of scope, not marked closed.
        existing = [{
            "id": "acme-3",
            "source_id": "acme",
            "title": "Software Engineer",
            "company": "Acme",
            "location": "Bengaluru, India",
            "availability_status": "active",
            "verification_status": "verified",
            "status_history": [],
        }]
        jobs, events = reconcile_jobs(
            existing,
            {"acme": {}},
            {"acme"},
            set(),
            CHECKED_AT,
            filtered_out_job_ids={"acme-3", "acme-999"},
        )
        self.assertEqual(jobs, [])
        self.assertEqual(events, [])

    def test_genuinely_missing_job_still_closes(self):
        existing = [{
            "id": "acme-1",
            "source_id": "acme",
            "title": "Software Engineer",
            "company": "Acme",
            "location": "Bengaluru, India",
            "availability_status": "active",
            "verification_status": "verified",
            "status_history": [],
        }]
        jobs, events = reconcile_jobs(
            existing,
            {"acme": {}},
            {"acme"},
            set(),
            CHECKED_AT,
            filtered_out_job_ids={"acme-999"},
        )
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["availability_status"], "closed")
        self.assertEqual(events[0]["to"], "closed")

    def test_sources_flag_only_the_new_boards(self):
        data = json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))
        sources = data["sources"]
        self.assertEqual(len(sources), 29)
        flagged = {s["id"] for s in sources if s.get("india_only")}
        self.assertEqual(len(flagged), 21)
        self.assertTrue(flagged.isdisjoint(EXISTING_SOURCE_IDS))
        for indian_origin in ("inmobi", "highradius", "zenoti", "druva"):
            self.assertIn(indian_origin, flagged)


if __name__ == "__main__":
    unittest.main(verbosity=2)
