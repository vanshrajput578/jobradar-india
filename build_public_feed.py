#!/usr/bin/env python3
"""Build lightweight public job feeds for the GitHub Pages frontend.

Outputs:
- jobs_public.json        full compact feed (all jobs, with descriptions);
                          kept for backward compatibility / closed-job lookup.
- jobs_active_index.json  active jobs only, WITHOUT any description field;
                          this is what the frontend loads first.
- jobs_descriptions.json  {job_id: description} map for active jobs only;
                          fetched lazily when a job detail is opened or a
                          description search is needed.
"""
import html
import json
import re
from pathlib import Path

from fetch_jobs import enrich_job_fields

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "jobs.json"
COMPANY_MASTER = ROOT / "company_master.json"
TARGET = ROOT / "jobs_public.json"
INDEX_TARGET = ROOT / "jobs_active_index.json"
DESCRIPTIONS_TARGET = ROOT / "jobs_descriptions.json"
DESCRIPTION_LIMIT = 2500

PUBLIC_FIELDS = (
    "id", "source_id", "company_id", "title", "company", "location", "region",
    "category", "department", "industry", "job_type", "experience", "work_mode",
    "city", "state", "country", "location_confidence",
    "india_eligibility", "india_eligibility_reason", "india_eligibility_confidence", "demo",
    "first_detected_at", "posted_at", "application_url", "source_url",
    "availability_status", "verification_status", "last_verified_at",
    "description",
)


def clean_description(value):
    """Structured plain text: double-unescape entities, keep line breaks."""
    text = html.unescape(html.unescape(str(value or "")))
    text = re.sub(r"<(script|style)\b[^>]*>[\s\S]*?</\1>", " ", text, flags=re.I)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"</(p|div|h[1-6]|ul|ol|tr)>", "\n", text, flags=re.I)
    text = re.sub(r"<li[^>]*>", "\n\u2022 ", text, flags=re.I)
    text = re.sub(r"</li>", "", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    cleaned = "\n".join(line for line in lines if line)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return cleaned[:DESCRIPTION_LIMIT]

def write_json(path, payload):
    path.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    return path.stat().st_size


def active_stats(active_jobs):
    """Region / work-mode counts computed from active jobs only."""
    def count(predicate):
        return sum(1 for job in active_jobs if predicate(job))

    def mode(job):
        return str(job.get("work_mode") or "").strip().lower()

    return {
        "india_jobs": count(lambda j: j.get("region") == "India"),
        "global_jobs": count(lambda j: j.get("region") == "Global"),
        "remote_jobs": count(lambda j: "remote" in mode(j)),
        "hybrid_jobs": count(lambda j: "hybrid" in mode(j)),
        "onsite_jobs": count(lambda j: mode(j) in ("on-site", "onsite", "on site")),
        "unspecified_jobs": count(
            lambda j: not mode(j) or mode(j) == "not specified"
        ),
    }


def main():
    if not SOURCE.is_file():
        raise SystemExit("jobs.json is missing")
    data = json.loads(SOURCE.read_text(encoding="utf-8"))
    jobs = data.get("jobs")
    if not isinstance(jobs, list):
        raise SystemExit("jobs.json does not contain a jobs list")
    if not COMPANY_MASTER.is_file():
        raise SystemExit("company_master.json is missing")
    master = json.loads(COMPANY_MASTER.read_text(encoding="utf-8"))
    source_to_company = {}
    company_industry = {}
    for company in master.get("companies", []):
        categories = [str(c).strip() for c in company.get("categories", []) if str(c).strip()]
        if company.get("company_id") and categories:
            company_industry[str(company["company_id"])] = categories[0]
        company_id = str(company.get("company_id") or "").strip()
        for source_id in company.get("source_ids", []):
            source_id = str(source_id or "").strip()
            if source_id:
                previous = source_to_company.get(source_id)
                if previous and previous != company_id:
                    raise SystemExit(f"Source {source_id} maps to multiple company IDs")
                source_to_company[source_id] = company_id

    compact_jobs = []
    for job in jobs:
        if not isinstance(job, dict):
            continue
        item = {key: job[key] for key in PUBLIC_FIELDS if key in job and key != "description"}
        source_id = str(job.get("source_id") or "").strip()
        canonical_company_id = source_to_company.get(source_id)
        existing_company_id = str(job.get("company_id") or "").strip()
        if existing_company_id and canonical_company_id and existing_company_id != canonical_company_id:
            raise SystemExit(f"Job {job.get('id')} has a company_id that conflicts with source {source_id}")
        if canonical_company_id:
            item["company_id"] = canonical_company_id
        elif existing_company_id:
            item["company_id"] = existing_company_id
        # Backfill type/experience/industry from the real posting text and
        # curated company category; values stay "Not specified" when the
        # source does not state them.
        item["description"] = job.get("description") or ""
        enrich_job_fields(item, company_industry.get(item.get("company_id", ""), ""))
        item["description"] = clean_description(job.get("description"))
        compact_jobs.append(item)

    if len(compact_jobs) != len(jobs):
        raise SystemExit("Public feed job count does not match source database")

    # 1) Backward-compatible full feed (all jobs, descriptions inline).
    output = {key: value for key, value in data.items() if key != "jobs"}
    output["total_jobs"] = len(compact_jobs)
    output["jobs"] = compact_jobs
    public_size = write_json(TARGET, output)

    # 2) Split feed: active-only index without descriptions + lazy map.
    active_jobs = [
        job for job in compact_jobs
        if str(job.get("availability_status") or "").strip().lower() == "active"
    ]
    closed_count = sum(
        1 for job in compact_jobs
        if str(job.get("availability_status") or "").strip().lower() == "closed"
    )
    unverified_count = len(compact_jobs) - len(active_jobs) - closed_count

    index_jobs = [
        {key: value for key, value in job.items() if key != "description"}
        for job in active_jobs
    ]
    if any("description" in job for job in index_jobs):
        raise SystemExit("Active index must not contain a description field")

    index_output = {key: value for key, value in data.items() if key != "jobs"}
    index_output.update(active_stats(active_jobs))
    index_output["total_jobs"] = len(index_jobs)
    index_output["active_jobs"] = len(index_jobs)
    index_output["closed_jobs"] = closed_count
    index_output["unverified_jobs"] = unverified_count
    index_output["jobs"] = index_jobs
    index_size = write_json(INDEX_TARGET, index_output)

    descriptions = {}
    for job in active_jobs:
        job_id = str(job.get("id") or "").strip()
        if not job_id:
            raise SystemExit("Active job is missing an id for the descriptions map")
        if job_id in descriptions:
            raise SystemExit(f"Duplicate active job id in descriptions map: {job_id}")
        descriptions[job_id] = job.get("description") or ""
    descriptions_size = write_json(DESCRIPTIONS_TARGET, descriptions)

    print(f"Built jobs_public.json: {len(compact_jobs)} jobs, {public_size:,} bytes")
    print(f"Built jobs_active_index.json: {len(index_jobs)} active jobs "
          f"(no descriptions), {index_size:,} bytes")
    print(f"Built jobs_descriptions.json: {len(descriptions)} descriptions, "
          f"{descriptions_size:,} bytes")
    if public_size:
        saved = public_size - index_size
        print(f"First-load saving vs jobs_public.json: {saved:,} bytes "
              f"({saved / public_size:.1%} smaller)")


if __name__ == "__main__":
    main()
