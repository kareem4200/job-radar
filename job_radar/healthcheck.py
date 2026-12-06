"""Read-only source verification: public requests, no database or Telegram."""
import argparse
import json
import time
from datetime import datetime, timezone

from job_radar.adapters import ADAPTERS
from job_radar.config import load_companies, load_keywords
from job_radar.filters import evaluate_job, score_job
from job_radar.geography import country_status


def check_source(company, sample_size=0):
    started = time.monotonic()
    result = {"company": company.name, "source_id": company.source_id,
              "ats": company.ats, "identifier": company.identifier,
              "checked_at": datetime.now(timezone.utc).isoformat()}
    try:
        adapter = ADAPTERS[company.ats]
        jobs = adapter.fetch_jobs(company)
        result.update(status="ok" if jobs else "empty", count=len(jobs))
        if sample_size:
            keywords = load_keywords()
            samples = []
            for job in sorted(jobs, key=lambda j: score_job(j, keywords)[0], reverse=True)[:sample_size]:
                job.source_id = company.source_id
                if job.description is None or country_status(job) == "unknown":
                    description = adapter.fetch_description(company, job)
                    if description is not None:
                        job.description = description
                if not job.countries and country_status(job) == "unknown" and company.default_country:
                    job.countries = [company.default_country]
                decision = evaluate_job(job, keywords)
                samples.append({"title": job.title, "location": job.location, "countries": job.countries,
                                "url": job.url, "score": decision.score, "eligible": decision.eligible,
                                "track": decision.track, "reasons": decision.reasons,
                                "matched": decision.matched})
            result["samples"] = samples
    except Exception as exc:
        result.update(status="error", error=str(exc)[:500])
    result["seconds"] = round(time.monotonic() - started, 2)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ats")
    parser.add_argument("--company", help="case-insensitive substring")
    parser.add_argument("--include-disabled", action="store_true", help="include disabled sources with implemented adapters")
    parser.add_argument("--sample", action="store_true", help="enrich and evaluate top candidates like the live pipeline")
    parser.add_argument("--sample-size", type=int, default=3)
    parser.add_argument("--json", action="store_true", help="machine-readable verification results")
    args = parser.parse_args(argv)
    companies = [c for c in load_companies() if (c.enabled or args.include_disabled) and c.ats in ADAPTERS]
    if args.ats:
        companies = [c for c in companies if c.ats == args.ats]
    if args.company:
        companies = [c for c in companies if args.company.lower() in c.name.lower()]
    results = []
    for company in companies:
        result = check_source(company, max(0, args.sample_size) if args.sample else 0)
        results.append(result)
        if not args.json:
            print(f"{result['status']:5} {company.name:35} jobs={result.get('count', '-')} {result['seconds']}s")
            if result.get("error"):
                print("      " + result["error"])
            for sample in result.get("samples", []):
                print(f"      {'ALERT' if sample['eligible'] else 'REVIEW/REJECT'} {sample['score']:3} "
                      f"{sample['title']} | {sample['location']} | {','.join(sample['reasons'])}")
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    elif not results:
        print("No configured sources matched; manual-application entries are preserved in companies.yaml.")
    return 1 if not results or any(r["status"] == "error" for r in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
