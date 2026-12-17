![JobRadar India banner](assets/banner.svg)

# JobRadar India

![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)
![By Vansh Thakur](https://img.shields.io/badge/By-Vansh%20Thakur-blue.svg)
![GitHub Pages](https://img.shields.io/badge/Hosted-GitHub%20Pages-green.svg)

**Find jobs that are still open.** JobRadar India re-checks employer career boards every six hours and shows India, remote and global roles with clear verification status, so you never waste an evening applying to a listing that already closed.

**Live site:** https://vanshrajput578.github.io/jobradar-india/

![JobRadar India screenshot](https://image.thum.io/get/width/1200/https://vanshrajput578.github.io/jobradar-india/)

## Features

- **Verified listings** — jobs collected directly from public employer boards (Greenhouse), re-checked every 6 hours by GitHub Actions
- **Clear status** — Active on source board / Needs verification / Not listed on latest check
- **India + Remote + Global** — location intelligence with India-eligibility reasoning per job
- **Search & filters** — role, company, category, work mode, saved searches with alerts on open
- **Saved jobs & application tracker** — applied, interviews, offers, follow-up calendar
- **Career workspace** — resume builder, job match analyzer, cover letter builder, interview practice, skill gap checklist
- **Company directory** — browse companies with vacancy status shown separately
- **Private by design** — saved data stays in your browser (localStorage), export/import backup, no account needed
- **PWA** — installable, works offline for the app shell, dark/light theme, mobile responsive

## How verification works

A job is marked **active** when its ID appears in the latest successful fetch of its source. A previously known job is marked **closed / not listed** only when its source fetch succeeds and the ID is absent. A failed source never closes jobs; prior availability and last successful verification time are retained. Closed records are retained and never automatically deleted. This is a source-board observation, not a guarantee about the employer's intent.

## Architecture

- **Frontend:** single-file HTML/CSS/JavaScript (`index.html`), hosted on GitHub Pages
- **Collector:** `fetch_jobs.py` runs in GitHub Actions every six hours and on manual dispatch
- **Sources:** `sources.json` lists public Greenhouse company boards
- **Data:** `jobs.json` (full database), `jobs_public.json` (compact full feed), and the split feed built by `build_public_feed.py` for fast mobile loading: `jobs_active_index.json` (active jobs only, no descriptions — loaded first) plus `jobs_descriptions.json` (id → description map, fetched lazily when a job detail or description search needs it)
- **Audits:** `duplicate_audit.json` (possible duplicates for manual review), `expiry_audit.json` (source checks and status transitions)
- **Tests:** `tests/` — verification rules, company matching, location intelligence, frontend contract

## Local development

```bash
# Run tests
python -m unittest discover -s tests -v

# Run the collector (fetches live boards, rewrites data files)
python fetch_jobs.py
python build_public_feed.py

# Serve the site locally
python -m http.server 8000
# open http://localhost:8000
```

No API keys are needed. Sources are public job boards.

## Hosting limitations

GitHub Pages is static hosting. Saved searches are checked when the site is opened, not continuously in the background. Cloud login/sync, guaranteed push/email alerts, server-side AI and real-time vacancy guarantees require a backend or external service. The resume and match tools are local utilities; match scores are keyword overlap estimates, not ATS predictions. Always verify vacancy availability on the employer's official page before applying.

## Roadmap

- More company boards and providers beyond Greenhouse
- Smaller/faster public feed for slow mobile networks
- Better filters: experience, salary where listed, fresher-friendly roles

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Bug reports and new source suggestions are welcome via GitHub Issues.

## License

MIT © 2026 Vansh Thakur. See [LICENSE](LICENSE).
