"""One-shot polling and a resident watcher using durable local state."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import time

from job_radar import storage
from job_radar.adapters import ADAPTERS
from job_radar.config import DB_PATH, load_companies, load_keywords
from job_radar.filters import evaluate_job
from job_radar.geography import country_status
from job_radar.notifier import DeliveryResult, format_job_alert, send_telegram_message

_LAST_TELEGRAM_ATTEMPT = 0.0


def _safe_error(exc: Exception) -> str:
    """Never include request bodies or Telegram credential URLs in state/logs."""
    value = str(exc)
    value = re.sub(r"https?://api\.telegram\.org/bot[^/\s]+", "https://api.telegram.org/bot[redacted]", value)
    value = re.sub(r"\b\d{6,}:[A-Za-z0-9_-]{20,}\b", "[redacted]", value)
    return f"{type(exc).__name__}: {value[:500]}"


@contextmanager
def _run_lock(path: str):
    """Serialize local one-shot and watcher processes sharing the same database."""
    lock_path = Path(str(path) + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    acquired = False
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            acquired = True
        except BlockingIOError:
            pass
        yield acquired
    finally:
        if acquired:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
        os.close(descriptor)


def _prepare(company, job) -> None:
    job.source_id = company.source_id
    if not job.external_id or str(job.external_id).casefold() in {"none", "null"}:
        raise ValueError("Posting has no valid external ID")
    if not job.title or not job.url.startswith(("http://", "https://")):
        raise ValueError("Posting has no title or public URL")
    if not job.countries and company.default_country and country_status(job) == "unknown":
        job.countries = [company.default_country]


def _enrich(adapter, company, job) -> None:
    # Most adapters' default hook is a no-op. Calling it for pending jobs also
    # refreshes changed rejected postings and metadata-only detail enrichment.
    description = adapter.fetch_description(company, job)
    if description is not None:
        job.description = description


def _drain_outbox(store, now: float, budget: int, *, clock=None, source_ids=None) -> tuple[int, int, int]:
    global _LAST_TELEGRAM_ATTEMPT
    sent = failures = attempted = 0
    for row in store.due_notifications(now, budget, source_ids):
        # Pace across companies/cycles as well as within a single batch.
        pause = 1.05 - (time.monotonic() - _LAST_TELEGRAM_ATTEMPT)
        if pause > 0:
            time.sleep(pause)
        _LAST_TELEGRAM_ATTEMPT = time.monotonic()
        try:
            result = send_telegram_message(row["payload"])
        except Exception as exc:
            result = DeliveryResult(False, _safe_error(exc))
        attempted += 1
        outcome_time = clock() if clock else now
        if result.delivered:
            store.delivered(row["id"], outcome_time, result.message_id)
            sent += 1
        else:
            store.delivery_failed(row, result.error or "Delivery unconfirmed", outcome_time, result.retry_after)
            failures += 1
            print(f"[job-radar][delivery] {result.error or 'Delivery unconfirmed'}")
    return sent, failures, attempted


def _preview(companies, keywords) -> int:
    """Fetch and evaluate current openings without opening or creating a DB."""
    failures = 0
    for company in companies:
        adapter = ADAPTERS.get(company.ats)
        if adapter is None:
            print(f"[review][error] {company.name}: unknown ATS {company.ats}")
            failures += 1
            continue
        try:
            jobs = adapter.fetch_jobs(company)
        except Exception as exc:
            print(f"[review][error] {company.name}: {_safe_error(exc)}")
            failures += 1
            continue
        for job in jobs:
            try:
                _prepare(company, job)
                _enrich(adapter, company, job)
                decision = evaluate_job(job, keywords)
                print(json.dumps({
                    "company": job.company, "title": job.title, "location": job.location,
                    "countries": job.countries, "url": job.url, "eligible": decision.eligible,
                    "score": decision.score, "track": decision.track, "reasons": decision.reasons,
                    "matched": decision.matched, "country_status": decision.country_status,
                }, ensure_ascii=False))
            except Exception as exc:
                print(f"[review][error] {company.name} {job.external_id}: {_safe_error(exc)}")
                failures += 1
    return int(bool(failures))


def run(
    *, companies=None, keywords=None, dry_run: bool = False,
    review_initial: bool = False, replay: bool = False, force: bool = False,
    db_path: str | None = None, now: float | None = None, max_alerts: int = 20,
) -> int:
    """Poll due sources, persist decisions and retry confirmed-pending messages.

    First-time sources baseline silently, including valid empty feeds. Legacy
    seen rows are adopted without replay. Reviewing/replaying current openings
    is explicitly read-only; it never converts a historical backlog into alerts.
    """
    companies = [c for c in (load_companies() if companies is None else companies) if c.enabled]
    source_ids = [c.source_id for c in companies]
    keywords = load_keywords() if keywords is None else keywords
    if replay and not (dry_run or review_initial):
        raise ValueError("--replay requires --dry-run or --review-initial")
    if dry_run or review_initial:
        return _preview(companies, keywords)
    if max_alerts < 1:
        raise ValueError("max_alerts must be positive")
    path = str(db_path if db_path is not None else DB_PATH)
    clock = time.time if now is None else lambda: now
    timestamp = clock()
    total_new = total_sent = errors = attempted = checked = baselines = 0
    with _run_lock(path) as acquired:
        if not acquired:
            print("[job-radar] Another process owns this database; skipped overlapping run")
            return 0
        with storage.Store(path) as store:
            sent, failed, used = _drain_outbox(store, timestamp, max_alerts, clock=clock, source_ids=source_ids)
            total_sent += sent
            errors += failed
            attempted += used
            for company in companies:
                timestamp = clock()
                if not force and not store.source_due(company.source_id, timestamp):
                    continue
                checked += 1
                adapter = ADAPTERS.get(company.ats)
                try:
                    if adapter is None:
                        raise ValueError(f"Unknown ATS '{company.ats}'")
                    jobs = adapter.fetch_jobs(company)
                except Exception as exc:
                    message = _safe_error(exc)
                    print(f"[job-radar][source] {company.name}: {message}")
                    try:
                        retry_after = max(0, float(getattr(exc, "retry_after", 0) or 0))
                    except (TypeError, ValueError):
                        retry_after = 0
                    store.source_failure(company, message, clock(), retry_after)
                    errors += 1
                    continue
                baseline = not store.source_initialized(company)
                if baseline:
                    baselines += 1
                for job in jobs:
                    try:
                        timestamp = clock()
                        _prepare(company, job)
                        status = store.record_job(job, timestamp, baseline=baseline, legacy_names=getattr(company, "legacy_names", ()))
                        if status != "pending":
                            continue
                        total_new += 1
                        _enrich(adapter, company, job)
                        decision = evaluate_job(job, keywords)
                        duplicate = store.find_duplicate(job, timestamp) if decision.eligible else None
                        payload = format_job_alert(job, decision.score, decision.matched, decision.track) if decision.eligible else None
                        store.save_evaluation(job, decision, clock(), payload, duplicate)
                    except Exception as exc:
                        message = _safe_error(exc)
                        # No successful evaluation is stored on a detail error:
                        # a later source poll retries this posting.
                        if getattr(job, "source_id", None):
                            store.evaluation_failed(job.fingerprint, message, clock(), getattr(exc, "retry_after", 0) or 0)
                        print(f"[job-radar][job] {company.name} {job.external_id}: {message}")
                        errors += 1
                # A valid empty feed is initialized too. A new job on its next
                # poll must alert, rather than becoming another silent baseline.
                timestamp = clock()
                store.source_success(company, timestamp)
                if attempted < max_alerts:
                    sent, failed, used = _drain_outbox(store, timestamp, max_alerts - attempted, clock=clock, source_ids=source_ids)
                    total_sent += sent
                    errors += failed
                    attempted += used
            # Source errors queued after the final successful company are also
            # delivered; incident notifications share the same bounded budget.
            if attempted < max_alerts:
                sent, failed, used = _drain_outbox(store, clock(), max_alerts - attempted, clock=clock, source_ids=source_ids)
                total_sent += sent
                errors += failed
            state = store.summary()
            print(
                f"[job-radar] checked={checked}/{len(companies)} baseline_sources={baselines} "
                f"evaluated_new={total_new} alerts_sent={total_sent} "
                f"pending_delivery={state['outbox'].get('pending', 0)} errors={errors}"
            )
    return int(bool(errors))


def _status(path: str) -> int:
    """Inspect persisted state without migration or database creation."""
    if not Path(path).exists():
        print("[job-radar] No state database exists yet")
        return 0
    connection = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        tables = {r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        result = {"database": str(Path(path).resolve())}
        result["sources"] = [dict(r) for r in connection.execute("SELECT * FROM source_state ORDER BY company")] if "source_state" in tables else []
        result["outbox"] = {r[0]: r[1] for r in connection.execute("SELECT status,COUNT(*) FROM notification_outbox GROUP BY status")} if "notification_outbox" in tables else {}
        print(json.dumps(result, ensure_ascii=False, indent=2))
    finally:
        connection.close()
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="poll once (default)")
    mode.add_argument("--watch", action="store_true", help="run continuously; use persistent local storage")
    mode.add_argument("--status", action="store_true", help="read source health and delivery queue without polling")
    parser.add_argument("--interval", type=int, default=120, help="watcher wake interval, seconds (source schedules still apply)")
    parser.add_argument("--company", help="company name substring")
    parser.add_argument("--ats", help="only this adapter")
    parser.add_argument("--dry-run", action="store_true", help="fetch/evaluate current openings; no DB writes or Telegram")
    parser.add_argument("--review-initial", action="store_true", help="preview current backlog; no DB writes or Telegram")
    parser.add_argument("--review", action="store_true", help="alias for --review-initial")
    parser.add_argument("--replay", action="store_true", help="re-evaluate current listings; requires a read-only review mode")
    parser.add_argument("--force", action="store_true", help="ignore persisted source poll times for this run")
    parser.add_argument("--max-alerts", type=int, default=20, help="maximum Telegram attempts per cycle")
    args = parser.parse_args()
    if args.interval < 60 or args.max_alerts < 1:
        parser.error("--interval must be >=60 and --max-alerts must be positive")
    if args.replay and not (args.dry_run or args.review_initial or args.review):
        parser.error("--replay requires --dry-run or --review")
    if args.watch and (args.dry_run or args.review_initial or args.review):
        parser.error("read-only reviews run once; omit --watch")
    if args.status:
        sys.exit(_status(DB_PATH))
    try:
        while True:
            companies = load_companies()
            if args.company:
                companies = [c for c in companies if args.company.casefold() in c.name.casefold()]
            if args.ats:
                companies = [c for c in companies if c.ats == args.ats]
            result = run(
                companies=companies, dry_run=args.dry_run,
                review_initial=args.review_initial or args.review, replay=args.replay,
                force=args.force, max_alerts=args.max_alerts,
            )
            if not args.watch:
                sys.exit(result)
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("[job-radar] Watcher stopped")
    except Exception as exc:
        print(f"[job-radar][fatal] {_safe_error(exc)}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
