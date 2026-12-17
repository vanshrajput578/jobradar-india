import unittest

from fetch_jobs import (
    duplicate_group_key,
    enrich_job_fields,
    extract_experience,
    extract_job_type,
    make_job,
    parse_metadata,
)


class MetadataParsingTests(unittest.TestCase):
    def test_parse_metadata_skips_na_and_flattens_lists(self):
        posting = {"metadata": [
            {"name": "Employment Type", "value": "Full-time"},
            {"name": "Job Level", "value": ["Senior"]},
            {"name": "Quota Coverage Type", "value": "n/a"},
            {"name": "", "value": "ignored"},
            "junk",
        ]}
        parsed = parse_metadata(posting)
        self.assertEqual(parsed["employment type"], ["Full-time"])
        self.assertEqual(parsed["job level"], ["Senior"])
        self.assertNotIn("quota coverage type", parsed)

    def test_metadata_job_type_and_experience_win(self):
        metadata = {"employment type": ["Contract"],
                    "experience level": ["Senior"]}
        self.assertEqual(
            extract_job_type("Software Engineer", metadata, ""), "Contract")
        self.assertEqual(
            extract_experience("Software Engineer", metadata, ""), "Senior")


class HonestInferenceTests(unittest.TestCase):
    def test_intern_title_is_internship(self):
        self.assertEqual(
            extract_job_type("Software Engineering Intern", {}, ""),
            "Internship")
        self.assertEqual(
            extract_experience("Software Engineering Intern", {}, ""),
            "Internship")

    def test_benefits_boilerplate_is_not_job_type(self):
        description = "<p>Benefits for full-time employees include health cover.</p>"
        self.assertEqual(
            extract_job_type("Software Engineer", {}, description),
            "Not specified")

    def test_explicit_full_time_role(self):
        self.assertEqual(
            extract_job_type("Engineer", {},
                             "This is a full-time position based in Pune."),
            "Full-time")

    def test_experience_years_from_description(self):
        self.assertEqual(
            extract_experience(
                "Engineer", {},
                "You have 5+ years of experience building APIs."),
            "5+ years")
        self.assertEqual(
            extract_experience(
                "Engineer", {},
                "Requires 3-5 years of relevant experience."),
            "3-5 years")

    def test_seniority_from_title_when_no_years(self):
        self.assertEqual(
            extract_experience("Senior Software Engineer", {}, ""), "Senior")
        self.assertEqual(
            extract_experience("Staff Engineer", {}, ""), "Staff / Principal")
        self.assertEqual(
            extract_experience("Software Engineer", {}, ""), "Not specified")

    def test_enrich_backfills_only_missing_fields(self):
        job = {"title": "Senior Engineer", "description": "8+ years of experience.",
               "job_type": "Contract", "experience": "Not specified",
               "industry": "Not specified"}
        enrich_job_fields(job, "Fintech & Payment Companies")
        self.assertEqual(job["job_type"], "Contract")
        self.assertEqual(job["experience"], "8+ years")
        self.assertEqual(job["industry"], "Fintech & Payment Companies")


class MakeJobFieldsTests(unittest.TestCase):
    def test_make_job_extracts_department_type_experience_industry(self):
        source = {"id": "acme", "company": "Acme", "company_id": "co_acme",
                  "board_token": "acme", "industry": "Fintech & Payment Companies"}
        posting = {
            "id": 42, "title": "Senior Backend Engineer",
            "location": {"name": "Bengaluru, India"},
            "departments": [{"name": "Engineering"}],
            "metadata": [{"name": "Employment Type", "value": "Full-time"}],
            "content": "<p>6+ years of experience required.</p>",
            "absolute_url": "https://example.com/jobs/42",
        }
        job = make_job(source, posting, {})
        self.assertEqual(job["department"], "Engineering")
        self.assertEqual(job["job_type"], "Full-time")
        self.assertEqual(job["experience"], "6+ years")
        self.assertEqual(job["industry"], "Fintech & Payment Companies")


class DuplicateGroupingTests(unittest.TestCase):
    def test_same_company_title_location_group_together(self):
        a = {"company": "Zscaler", "title": "Staff Engineer",
             "location": "Bangalore, IND"}
        b = {"company": "zscaler", "title": "Staff  Engineer",
             "location": "Bangalore, IND"}
        c = {"company": "Zscaler", "title": "Staff Engineer",
             "location": "Hyderabad, IND"}
        self.assertEqual(duplicate_group_key(a), duplicate_group_key(b))
        self.assertNotEqual(duplicate_group_key(a), duplicate_group_key(c))


if __name__ == "__main__":
    unittest.main()


class GeminiP0Tests(unittest.TestCase):
    def test_work_mode_from_description_explicit_only(self):
        from fetch_jobs import detect_work_mode_from_text
        self.assertEqual(
            detect_work_mode_from_text("This is a hybrid role, 2 days in office."),
            "Hybrid")
        self.assertEqual(
            detect_work_mode_from_text("We build hybrid cloud products."),
            "Not specified")
        self.assertEqual(
            detect_work_mode_from_text("This position is on-site in Pune."),
            "On-site")
        self.assertEqual(
            detect_work_mode_from_text(
                "", {"working model eligibility": ["1-In Office"]}),
            "On-site")

    def test_categories_expand_real(self):
        from fetch_jobs import classify
        self.assertEqual(classify("Account Executive", []), "Sales")
        self.assertEqual(classify("Product Manager", []), "Product")
        self.assertEqual(classify("UX Designer", []), "Design")
        self.assertEqual(classify("Data Analyst", []), "Data")
        self.assertEqual(classify("Senior Software Engineer", []), "Engineering")
        self.assertEqual(classify("Internal Auditor", []), "Finance")

    def test_description_structured_double_unescape(self):
        from build_public_feed import clean_description
        raw = "&lt;p&gt;Hello &amp;amp; welcome&lt;/p&gt;&lt;ul&gt;&lt;li&gt;One&lt;/li&gt;&lt;li&gt;Two&lt;/li&gt;&lt;/ul&gt;"
        cleaned = clean_description(raw)
        self.assertIn("Hello & welcome", cleaned)
        self.assertIn("\u2022 One", cleaned)
        self.assertNotIn("&amp;", cleaned)
        self.assertLessEqual(len(clean_description("x" * 9000)), 2500)
