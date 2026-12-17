import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "index.html").read_text(encoding="utf-8")
SW = (ROOT / "sw.js").read_text(encoding="utf-8")


class FrontendContractTests(unittest.TestCase):
    def test_job_discovery_keeps_hooks_and_uses_compact_filter_layout(self):
        for element_id in (
            "searchInput", "searchBtn", "jobList", "jobCount",
            "locationFilter", "companyFilter", "workFilter",
            "indiaEligibilityFilter", "statusFilter", "sortFilter",
        ):
            with self.subTest(element_id=element_id):
                self.assertIn(f'id="{element_id}"', HTML)
        self.assertIn('id="advancedFilters"', HTML)
        self.assertIn('class="quick-filter-group"', HTML)

    def test_job_card_has_clear_semantic_regions(self):
        for class_name in (
            "job-card", "job-card__top", "job-card__identity",
            "job-card__meta", "job-card__actions",
        ):
            with self.subTest(class_name=class_name):
                self.assertIn(class_name, HTML)

    def test_company_directory_and_all_navigation_hooks_remain(self):
        for element_id in (
            "view-home", "view-jobs", "view-saved", "view-tracker",
            "view-tools", "view-companies", "view-company-profile",
            "view-verification", "view-about", "companyDirectorySearch",
            "companyDirectoryCategory", "companyGrid", "companyProfileJobs",
            "themeBtn", "menuBtn", "moreBtn", "navigation",
        ):
            with self.subTest(element_id=element_id):
                self.assertIn(f'id="{element_id}"', HTML)
        self.assertIn("function routeFromHash()", HTML)
        self.assertIn('addEventListener("hashchange", routeFromHash)', HTML)


    def test_job_and_company_results_are_paginated(self):
        self.assertIn('id="jobPagination"', HTML)
        self.assertIn('id="companyPagination"', HTML)
        self.assertIn("const JOBS_PER_PAGE = 12", HTML)
        self.assertIn("const COMPANIES_PER_PAGE = 12", HTML)
        self.assertIn("function renderPager(", HTML)
        self.assertIn("rows.slice(start, start + JOBS_PER_PAGE)", HTML)
        self.assertIn("rows.slice(start, start + COMPANIES_PER_PAGE)", HTML)

    def test_company_sort_and_search_controls_are_wired(self):
        self.assertIn('id="companyDirectorySort"', HTML)
        self.assertIn('value="jobs">Most active listings', HTML)
        self.assertIn('companyDirectorySort").onchange', HTML)
        self.assertIn('companyDirectorySearch").oninput', HTML)

    def test_saved_jobs_empty_state_has_a_working_discovery_action(self):
        self.assertIn("Your shortlist starts here", HTML)
        self.assertIn('id="browseJobsFromSaved"', HTML)
        self.assertIn('showView("jobs")', HTML)

    def test_unified_visual_system_and_theme_are_present(self):
        self.assertIn("JobRadar India — unified flagship interface layer", HTML)
        self.assertIn("body.dark{", HTML)
        self.assertIn('localStorage.getItem("jobradar-theme")', HTML)
        self.assertIn("prefers-color-scheme: dark", HTML)
        self.assertIn("@media(prefers-reduced-motion:reduce)", HTML.replace(" ", ""))
        for hook in ("heroCanvas", "heroFeed", "hmJobs"):
            with self.subTest(hook=hook):
                self.assertIn(f'id="{hook}"', HTML)

    def test_jobs_page_has_sidebar_layout_and_company_avatar(self):
        self.assertIn('class="jobs-layout"', HTML)
        self.assertIn('class="jobs-filters"', HTML)
        self.assertIn("job-card__avatar", HTML)

    def test_split_feed_files_are_active_only_without_descriptions(self):
        index = json.loads((ROOT / "jobs_active_index.json").read_text(encoding="utf-8"))
        descriptions = json.loads((ROOT / "jobs_descriptions.json").read_text(encoding="utf-8"))
        public = json.loads((ROOT / "jobs_public.json").read_text(encoding="utf-8"))
        self.assertTrue(index["jobs"])
        self.assertTrue(all(job["availability_status"] == "active" for job in index["jobs"]))
        self.assertTrue(all("description" not in job for job in index["jobs"]))
        self.assertEqual(set(descriptions), {str(job["id"]) for job in index["jobs"]})
        self.assertEqual(index["total_jobs"], len(index["jobs"]))
        self.assertGreaterEqual(len(public["jobs"]), len(index["jobs"]))
        # Frontend loads the split index first and descriptions lazily.
        self.assertIn('assetUrl("jobs_active_index.json")', HTML)
        self.assertIn('assetUrl("jobs_descriptions.json")', HTML)
        self.assertIn("function assetUrl(name)", HTML)
        self.assertIn('assetUrl("jobs_descriptions.json")', HTML)
        self.assertIn('cache: "no-cache"', HTML)
        self.assertIn("ensureDescription(job)", HTML)
        self.assertIn("loadDescriptions()", HTML)

    def test_no_base_tag_and_no_native_confirm(self):
        self.assertNotIn("<base", HTML)
        self.assertNotIn("document.baseURI", HTML)
        self.assertNotIn("if(!confirm(", HTML)
        self.assertIn('id="confirmModal"', HTML)
        self.assertIn("function confirmDialog(", HTML)

    def test_active_only_counters_and_perf_helpers(self):
        self.assertIn("function getActiveJobs(", HTML)
        self.assertIn("function computeJobStats(", HTML)
        self.assertIn("const jobStats = computeJobStats();", HTML)
        self.assertIn("function debounce(", HTML)
        self.assertIn('$("searchInput").oninput = debounce(', HTML)
        self.assertIn('$("trackerSearch").oninput = debounce(', HTML)
        self.assertIn('$("companyDirectorySearch").oninput = debounce(', HTML)
        self.assertEqual(HTML.count("new Intl.DateTimeFormat"), 1)
        self.assertIn("const DATE_FMT = new Intl.DateTimeFormat", HTML)
        self.assertIn("let savedIdSet = new Set(", HTML)
        self.assertIn("company._search = ", HTML)
        self.assertEqual(HTML.count("function clearFilters()"), 1)

    def test_saved_pagination_range_text(self):
        self.assertIn('id="savedRange"', HTML)
        self.assertIn(
            '$("savedRange").textContent = "Showing " + (start + 1) + "–" '
            '+ Math.min(start + JOBS_PER_PAGE, rows.length) + " of " + rows.length + " saved jobs"',
            HTML,
        )
        self.assertIn('id="savedPagination"', HTML)

    def test_modal_labels_focus_trap_and_scroll_lock(self):
        for field_id in ("appJob", "appCompany", "appStatus", "appDate", "interviewDate", "appNotes"):
            with self.subTest(field_id=field_id):
                self.assertIn(f'<label for="{field_id}">', HTML)
        self.assertIn("function openOverlay(", HTML)
        self.assertIn("function trapOverlayKeydown(", HTML)
        self.assertIn("child.inert = true", HTML)
        self.assertIn('document.body.classList.add("modal-open")', HTML)

    def test_ui_ux_chips_copy_relative_csv_and_stale(self):
        self.assertIn('id="activeFilterChips"', HTML)
        self.assertIn("function renderActiveFilterChips()", HTML)
        self.assertIn('"Copy link"', HTML)
        self.assertIn("function relativeTime(", HTML)
        self.assertIn('id="exportTrackerCsv"', HTML)
        self.assertIn("jobradar-applications.csv", HTML)
        self.assertIn('id="staleBanner"', HTML)
        self.assertIn("function updateStaleBanner(", HTML)
        self.assertIn("12 * 60 * 60 * 1000", HTML)
        # Cleanup: no intro overlay, scroll bar, snapshot duplicate or dead filters.
        for gone in ("jrIntro", "scrollProgress", 'id="market-insights"',
                     "Job Market Snapshot", "Welcome to"):
            self.assertNotIn(gone, HTML)
        self.assertIn(".filter{min-height:44px}", HTML)

    def test_service_worker_v22_network_first_split_feed(self):
        self.assertIn("jobradar-shell-v22", SW)
        self.assertIn("/jobs_active_index.json", SW)
        self.assertIn("/jobs_descriptions.json", SW)



    def test_gemini_review_fixes(self):
        # Description retry/fallback, never blank details.
        self.assertIn("loadDescriptions(true)", HTML)
        self.assertIn("Description could not be loaded here", HTML)
        self.assertNotIn("descriptionsLoaded = true; // do not retry", HTML)
        # SVG location pin, no unicode pin; duplicate pills deduped.
        self.assertIn("LOCATION_PIN_SVG", HTML)
        self.assertNotIn("\u2316", HTML)
        self.assertIn("seenPills", HTML)
        # Latest 6, clean locations, company dedup + live vacancy + grammar.
        self.assertIn("})).slice(0,6)", HTML)
        self.assertIn("function cleanLocationText(value)", HTML)
        self.assertIn("function dedupeCompanyMaster(rows)", HTML)
        self.assertIn("plural(liveActive, \"open listing\")", HTML)
        self.assertIn("job.company_id || normalizeCompanyKey(job.company)", HTML)

    def test_palette_is_solid_stride_mint_sage_no_gradient_no_purple_blue(self):
        # Vansh order 2026-12-17: Stride mint/sage palette, gradient/purple/blue/burnt-orange nahi.
        for banned in ("linear-gradient", "radial-gradient", "conic-gradient",
                       "createConicGradient", "#4a3ce0", "#0e0b30", "#ffb320", "#e8833a", "#f7f3ea", "232,131,58"):
            with self.subTest(banned=banned):
                self.assertNotIn(banned, HTML)
        for token in ("--bg:#dff0e4", "--bg-2:#cfe8d8", "--ink:#12261c",
                      "--brand:#4a7a5c", "--mark:#12261c", "background:#12261c",
                      "--surface:#ffffff"):
            with self.subTest(token=token):
                self.assertIn(token, HTML)


if __name__ == "__main__":
    unittest.main(verbosity=2)

    def test_canonical_location_filter_and_audit_fixes(self):
        self.assertIn("function canonicalLocations(job)", HTML)
        self.assertIn("canonicalLocations(job).includes(location)", HTML)
        self.assertIn('option.textContent = loc + " (" + count + ")"', HTML)
        self.assertIn('<option value="jobs">Most active listings</option><option value="name">', HTML)
        self.assertNotIn("[Add specific evidence", HTML)
        self.assertIn("Preview only", HTML)
