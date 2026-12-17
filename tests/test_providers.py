import json
import unittest
from pathlib import Path
from unittest.mock import patch

import fetch_jobs

ROOT = Path(__file__).resolve().parent.parent


class ProviderNormalizeTests(unittest.TestCase):
    def test_lever_posting_normalized(self):
        payload = [{
            "id": "abc", "text": "Backend Engineer",
            "categories": {"location": "Bengaluru, India", "department": "Eng",
                           "commitment": "Full-time", "allLocations": ["Bengaluru, India"]},
            "description": "<p>Build</p>", "lists": [], "createdAt": 1765000000000,
            "hostedUrl": "https://jobs.lever.co/cred/abc", "workplaceType": "hybrid",
        }]
        source = {"id": "cred", "company": "CRED", "provider": "lever",
                  "board_token": "cred", "india_only": True}
        with patch.object(fetch_jobs, "_fetch_json", return_value=payload):
            postings = fetch_jobs.fetch_lever(source)
        job = fetch_jobs.make_job(source, postings[0], {})
        self.assertEqual(job["title"], "Backend Engineer")
        self.assertEqual(job["india_eligibility"], "eligible")
        self.assertEqual(job["job_type"], "Full-time")

    def test_ashby_posting_normalized(self):
        payload = {"jobs": [{
            "id": "x1", "title": "AI Engineer", "location": "Bengaluru, India",
            "department": "AI", "descriptionHtml": "<p>Models</p>",
            "jobUrl": "https://jobs.ashbyhq.com/sarvam/x1",
            "publishedAt": "2026-12-16T00:00:00Z", "employmentType": "FullTime",
            "isListed": True,
        }]}
        source = {"id": "sarvam", "company": "Sarvam AI", "provider": "ashby",
                  "board_token": "sarvam", "india_only": True}
        with patch.object(fetch_jobs, "_fetch_json", return_value=payload):
            postings = fetch_jobs.fetch_ashby(source)
        job = fetch_jobs.make_job(source, postings[0], {})
        self.assertEqual(job["india_eligibility"], "eligible")

    def test_smartrecruiters_india_detail_only(self):
        listing = {"totalFound": 2, "content": [
            {"id": "1", "name": "Growth Manager", "releasedDate": "2026-12-16T00:00:00Z",
             "location": {"city": "Mumbai", "country": "in", "fullLocation": "Mumbai, MH, India"},
             "function": {"label": "Marketing"}},
            {"id": "2", "name": "Designer", "releasedDate": "2026-12-16T00:00:00Z",
             "location": {"city": "London", "country": "gb", "fullLocation": "London, United Kingdom"},
             "function": {"label": "Design"}},
        ]}
        detail = {"jobAd": {"sections": {"jobDescription": {"title": "Role", "text": "<p>Grow</p>"}}}}
        source = {"id": "swiggy", "company": "Swiggy", "provider": "smartrecruiters",
                  "board_token": "swiggy", "india_only": True}
        with patch.object(fetch_jobs, "_fetch_json", side_effect=[listing, detail]) as mock:
            postings = fetch_jobs.fetch_smartrecruiters(source)
        self.assertEqual(mock.call_count, 2)  # list + India detail only
        self.assertIn("Grow", postings[0]["content"])
        self.assertEqual(postings[1]["content"], "")

    def test_amazon_india_capped(self):
        payload = {"hits": 1991, "jobs": [{
            "id_icims": "10630953", "title": "SDE II", "city": "Bengaluru",
            "state": "Karnataka", "country_code": "IND",
            "normalized_location": "Bengaluru, Karnataka, IND",
            "description": "Build", "job_path": "/en/jobs/10630953/sde",
            "job_category": "Software Development", "job_schedule_type": "Full-Time",
        }]}
        source = {"id": "amazon", "company": "Amazon", "provider": "amazon",
                  "board_token": "amazon", "india_only": True, "max_jobs": 1}
        with patch.object(fetch_jobs, "_fetch_json", return_value=payload):
            postings = fetch_jobs.fetch_amazon(source)
        self.assertEqual(len(postings), 1)
        job = fetch_jobs.make_job(source, postings[0], {})
        self.assertEqual(job["india_eligibility"], "eligible")
        self.assertTrue(job["application_url"].startswith("https://www.amazon.jobs/en/jobs/"))

    def test_workday_indiana_trap(self):
        self.assertFalse(fetch_jobs._is_india_location_text("Indianapolis, Indiana, US"))
        self.assertFalse(fetch_jobs._is_india_location_text("Indiana"))
        self.assertTrue(fetch_jobs._is_india_location_text("Pune, India"))
        self.assertTrue(fetch_jobs._is_india_location_text("Remote India"))
        self.assertTrue(fetch_jobs._is_india_location_text("IND-Pune EON"))

    def test_workday_posting_normalized(self):
        listing = {"total": 2, "jobPostings": [
            {"title": "Engineer", "externalPath": "/job/Pune/Engineer_R1",
             "locationsText": "Pune, India", "bulletFields": ["R1"], "remoteType": "Hybrid"},
            {"title": "Retail", "externalPath": "/job/Indy/Retail_R2",
             "locationsText": "Indianapolis, Indiana, US", "bulletFields": ["R2"]},
        ]}
        detail = {"jobPostingInfo": {"location": "Pune, India",
                  "jobDescription": "<p>Work</p>", "timeType": "Full time"}}
        source = {"id": "samsung", "company": "Samsung", "provider": "workday",
                  "board_token": "sec|wd3|Samsung_Careers", "india_only": True}
        with patch.object(fetch_jobs, "_post_json", return_value=listing), \
             patch.object(fetch_jobs, "_fetch_json", return_value=detail):
            postings = fetch_jobs.fetch_workday(source)
        self.assertEqual(len(postings), 1)
        self.assertEqual(postings[0]["title"], "Engineer")

    def test_eightfold_india_only(self):
        payload = {"count": 2, "positions": [
            {"id": 1, "name": "Manager", "location": "Mumbai, India",
             "department": "Marketing", "canonicalPositionUrl": "https://x/1"},
            {"id": 2, "name": "Engineer", "location": "Los Gatos, United States",
             "department": "Eng", "canonicalPositionUrl": "https://x/2"},
        ]}
        source = {"id": "netflix", "company": "Netflix", "provider": "eightfold",
                  "board_token": "explore.jobs.netflix.net|netflix.com", "india_only": True}
        with patch.object(fetch_jobs, "_fetch_json", return_value=payload):
            postings = fetch_jobs.fetch_eightfold(source)
        self.assertEqual(len(postings), 1)
        self.assertEqual(postings[0]["title"], "Manager")

    def test_sources_all_supported_providers(self):
        sources = json.loads((ROOT / "sources.json").read_text())["sources"]
        for source in sources:
            self.assertIn(source["provider"], fetch_jobs.PROVIDER_FETCHERS, source["id"])
            self.assertTrue(source.get("board_token"), source["id"])

    def test_ui_no_negative_empty_company_text(self):
        html = (ROOT / "index.html").read_text()
        for banned in ("Not provided", "Careers link not available",
                       "Not independently verified", "Vacancy status not checked",
                       "No matching listings recorded", "Category not supplied",
                       "Official careers URL has not been added"):
            self.assertNotIn(banned, html)

    def test_429_retry_after_backoff(self):
        import io, urllib.error
        calls = {"n": 0}
        class Resp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return b'{"ok": true}'
        def fake_urlopen(request, timeout=None):
            calls["n"] += 1
            if calls["n"] == 1:
                raise urllib.error.HTTPError(
                    request.full_url, 429, "Too Many Requests",
                    {"Retry-After": "2"}, io.BytesIO(b""))
            return Resp()
        sleeps = []
        with patch.object(fetch_jobs.urllib.request, "urlopen", fake_urlopen), \
             patch.object(fetch_jobs.time, "sleep", sleeps.append), \
             patch.object(fetch_jobs, "_HOST_LAST_REQUEST", {}):
            result = fetch_jobs._request_json("https://sec.wd3.myworkdayjobs.com/x")
        self.assertEqual(result, {"ok": True})
        self.assertEqual(calls["n"], 2)
        self.assertIn(2.0, sleeps)

    def test_stagger_sources_interleaves_workday(self):
        sources = [{"provider": "workday", "id": "w1"},
                   {"provider": "workday", "id": "w2"},
                   {"provider": "greenhouse", "id": "g1"},
                   {"provider": "lever", "id": "l1"}]
        order = [x["id"] for x in fetch_jobs.stagger_sources(sources)]
        self.assertEqual(order, ["w1", "g1", "l1", "w2"])

    def test_amazon_profiles_merged(self):
        rows = json.loads((ROOT / "company_master.json").read_text())["companies"]
        amazon = [r for r in rows if r["name"].startswith("Amazon")]
        self.assertEqual(len(amazon), 1)
        self.assertIn("Amazon India", amazon[0]["aliases"])


if __name__ == "__main__":
    unittest.main()
