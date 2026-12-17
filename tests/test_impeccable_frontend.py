import unittest
from pathlib import Path

HTML = (Path(__file__).resolve().parents[1] / "index.html").read_text(encoding="utf-8")


class ImpeccableFrontendTests(unittest.TestCase):
    def test_home_has_real_search_and_location_controls(self):
        for element_id in ("homeSearchForm", "homeSearchInput", "homeLocationFilter", "homePopularSearches"):
            with self.subTest(element_id=element_id):
                self.assertIn(f'id="{element_id}"', HTML)
        self.assertIn('addEventListener("submit"', HTML)
        self.assertIn('homeLocationFilter', HTML)
        self.assertIn('locationFilter', HTML)

    def test_responsive_navigation_has_internship_and_government_recruiter_paths(self):
        self.assertIn('id="menuBtn"', HTML)
        self.assertIn('aria-expanded="false"', HTML)
        self.assertIn('data-nav-intent="internships"', HTML)
        self.assertIn('data-nav-intent="government-recruiters"', HTML)
        self.assertIn('>Career Tools</a>', HTML)
        self.assertIn('function handleDiscoveryNavigation', HTML)

    def test_search_location_and_discovery_shortcuts_use_real_jobs(self):
        self.assertIn('function populateHomeLocations', HTML)
        self.assertIn('function applyHomeSearch', HTML)
        self.assertIn('canonicalLocations(job).forEach', HTML)
        self.assertIn('job.title', HTML)
        self.assertIn('job.india_eligibility', HTML)

    def test_type_experience_industry_filters_are_data_driven(self):
        # Filters returned once the pipeline extracts real values; each
        # select stays hidden until the feed supplies values for it.
        for fid in ('id="jobTypeFilter"', 'id="experienceFilter"',
                    'id="industryFilter"'):
            self.assertIn(fid, HTML)
        self.assertIn("function fillCountedSelect(", HTML)
        self.assertIn("select.hidden = counts.size === 0", HTML)
        self.assertIn("function groupDuplicateOpenings(", HTML)
        self.assertIn('id="toggleEmptyCompanies"', HTML)

    def test_gemini_p0_frontend_contract(self):
        # Exact company match only: no prefix hijack of sales/cloud/tech/ai.
        self.assertIn("normalized === normalizedQuery", HTML)
        self.assertNotIn("normalized.startsWith(normalizedQuery)", HTML)
        # India-first default with global opt-in.
        self.assertIn('id="includeGlobalJobs"', HTML)
        self.assertIn("India-eligible only", HTML)
        # Closed deep link loads full feed and filters by exact id.
        self.assertIn("deepLinkJobId", HTML)
        self.assertIn("await ensureFullFeed()", HTML)
        # Latest sort posted_at primary.
        self.assertIn("job.posted_at || job.first_detected_at", HTML)
        # Data-driven categories.
        self.assertIn("function buildCategoryFilters()", HTML)

    def test_accessibility_and_reduced_motion_contract_remains(self):
        self.assertIn('class="skip-link"', HTML)
        self.assertIn('aria-label="Main navigation"', HTML)
        self.assertIn('aria-label="Search jobs by title, skill or company"', HTML)
        self.assertIn('@media(prefers-reduced-motion:reduce)', HTML.replace(" ", ""))


if __name__ == "__main__":
    unittest.main(verbosity=2)
