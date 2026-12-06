"""Read-only, exhaustive source/role diagnostics. Never opens SQLite or sends alerts."""
import argparse
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import hashlib
import re
import sys
import time

from job_radar.adapters import ADAPTERS
from job_radar.config import MIN_SCORE_TO_ALERT, load_companies, load_keywords
from job_radar.filters import evaluate_job
from job_radar.main import _enrich, _prepare


def clean(value):
    """Redact credential-shaped strings and URL query secrets, including errors."""
    text = json.dumps(value, ensure_ascii=False)
    text = re.sub(r'\b\d{6,}:[A-Za-z0-9_-]{20,}\b', '[REDACTED]', text)
    text = re.sub(r'(?i)([?&](?:token|api_key|apikey|secret|password|access_token)=)[^&\s"\\]*', r'\1[REDACTED]', text)
    return json.loads(text)


def run_report(output, *, companies=None, keywords=None, pause=0.25, excerpt=1800):
    companies = load_companies() if companies is None else companies
    keywords = load_keywords() if keywords is None else keywords
    counts = Counter()
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    # Line-buffered JSONL retains completed records if interrupted mid-source.
    with output.open('w', encoding='utf-8', buffering=1) as stream:
        def emit(kind, **values):
            stream.write(json.dumps(clean({'type': kind, **values}), ensure_ascii=False) + '\n')
        emit('header', format_version=1, checked_at=datetime.now(timezone.utc).isoformat(),
             python=platform.python_version(), threshold=MIN_SCORE_TO_ALERT,
             rules_sha256=hashlib.sha256(Path(__file__).with_name('filters.py').read_bytes()).hexdigest(),
             scope='All configured sources; all jobs enriched on enabled sources; disabled sources inventoried only',
             database_access=False, telegram_sends=False,
             limitations='Cannot prove absence of bugs, missed vacancies, or correctness of every eligibility decision.')
        try:
            for company in companies:
                if not company.enabled:
                    counts['disabled'] += 1
                    emit('disabled', company=company.name, ats=company.ats,
                         status=company.status, identifier=company.identifier)
                    continue
                counts['sources'] += 1
                started = time.monotonic()
                print(f"Checking {company.name} ...", flush=True)
                emit('source_start', company=company.name, source_id=company.source_id, ats=company.ats)
                try:
                    adapter = ADAPTERS[company.ats]
                    jobs = adapter.fetch_jobs(company)
                except Exception as exc:
                    counts['source_errors'] += 1
                    emit('source_error', company=company.name, error=f'{type(exc).__name__}: {exc}')
                    continue
                errors = 0
                for index, job in enumerate(jobs):
                    if index and index % 25 == 0:
                        print(f"  {company.name}: {index}/{len(jobs)} job checks completed", flush=True)
                    counts['jobs'] += 1
                    if index and pause:
                        time.sleep(pause)
                    stage = 'prepare'
                    try:
                        _prepare(company, job)
                        stage = 'enrich'
                        _enrich(adapter, company, job)
                        stage = 'evaluate'
                        decision = evaluate_job(job, keywords)
                        counts['eligible' if decision.eligible else 'ineligible'] += 1
                        snapshot = asdict(job)
                        for field in ('description', 'responsibilities'):
                            text = snapshot.get(field) or ''
                            snapshot[field + '_characters'] = len(text)
                            snapshot[field] = text[:excerpt]
                        emit('job', company=company.name, job=snapshot, decision=asdict(decision))
                    except Exception as exc:
                        errors += 1
                        counts['job_errors'] += 1
                        emit('job_error', company=company.name, external_id=job.external_id,
                             title=job.title, url=job.url, stage=stage,
                             error=f'{type(exc).__name__}: {exc}')
                        # Respect provider cooldown: don't hammer every detail after a 429.
                        if getattr(exc, 'status_code', None) == 429:
                            remaining = len(jobs) - index - 1
                            counts['unexamined_jobs'] += remaining
                            emit('source_incomplete', company=company.name, unexamined_jobs=remaining,
                                 reason='Rate limited; remaining details deferred. Rerun this source after cooldown.',
                                 retry_after=getattr(exc, 'retry_after', None))
                            break
                emit('source_end', company=company.name, listed=len(jobs), job_errors=errors,
                     seconds=round(time.monotonic() - started, 2))
        except KeyboardInterrupt:
            counts['interrupted'] += 1
            emit('interrupted', message='Partial report retained; not all sources examined')
        emit('summary', **dict(counts))
    print(f"Saved {output.resolve()}\nSummary: {dict(counts)}", flush=True)
    return int(any(counts[k] for k in ('source_errors', 'job_errors', 'interrupted', 'unexamined_jobs')))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', default='/tmp/job-radar-diagnostic.jsonl')
    parser.add_argument('--company', help='optional company substring for a targeted rerun')
    parser.add_argument('--pause', type=float, default=0.25, help='minimum pause between job detail checks')
    parser.add_argument('--excerpt', type=int, default=1800, help='maximum description/responsibility characters per job')
    args = parser.parse_args(argv)
    if args.pause < 0 or args.excerpt < 0:
        parser.error('pause and excerpt must be nonnegative')
    companies = load_companies()
    if args.company:
        companies = [c for c in companies if args.company.casefold() in c.name.casefold()]
        if not companies:
            parser.error('No companies match')
    return run_report(args.output, companies=companies, pause=args.pause, excerpt=args.excerpt)


if __name__ == '__main__':
    sys.exit(main())
