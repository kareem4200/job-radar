"""Durable polling, evaluation and delivery state.

The original seen_jobs ledger is retained; upgrades only add tables.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import re
import sqlite3
from dataclasses import asdict, fields
from difflib import SequenceMatcher
from pathlib import Path

from job_radar.config import DB_PATH
from job_radar.models import RawJob

SCHEMA = """
CREATE TABLE IF NOT EXISTS seen_jobs (
 fingerprint TEXT PRIMARY KEY, company TEXT NOT NULL, source TEXT NOT NULL,
 title TEXT NOT NULL, location TEXT, url TEXT, first_seen_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS seen_company ON seen_jobs(company);
CREATE TABLE IF NOT EXISTS source_state (
 source_id TEXT PRIMARY KEY, company TEXT NOT NULL, initialized INTEGER NOT NULL DEFAULT 0,
 last_attempt REAL, last_success REAL, next_poll REAL NOT NULL DEFAULT 0,
 failure_count INTEGER NOT NULL DEFAULT 0, last_error TEXT,
 incident_started REAL, incident_notified REAL
);
CREATE TABLE IF NOT EXISTS job_records (
 job_key TEXT PRIMARY KEY, source_id TEXT NOT NULL, external_id TEXT NOT NULL,
 company TEXT NOT NULL, snapshot TEXT NOT NULL, first_seen REAL NOT NULL,
 last_seen REAL NOT NULL, status TEXT NOT NULL, evaluated_at REAL,
 rule_version TEXT, decision TEXT, evaluation_error TEXT, duplicate_of TEXT, evaluated_snapshot TEXT,
 evaluation_next_attempt REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS jobs_by_source ON job_records(source_id, status);
CREATE TABLE IF NOT EXISTS notification_outbox (
 id INTEGER PRIMARY KEY AUTOINCREMENT, dedup_key TEXT NOT NULL UNIQUE,
 kind TEXT NOT NULL, source_id TEXT NOT NULL, payload TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0,
 next_attempt REAL NOT NULL DEFAULT 0, created_at REAL NOT NULL,
 delivered_at REAL, last_error TEXT, telegram_message_id INTEGER
);
CREATE INDEX IF NOT EXISTS outbox_due ON notification_outbox(status, next_attempt);
"""


def _iso(timestamp: float) -> str:
    return dt.datetime.fromtimestamp(timestamp, dt.timezone.utc).isoformat()


def _plain(value: str | None) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", " ", value or "")).casefold()
    return re.sub(r"\s+", " ", text).strip()


def _job_from_snapshot(snapshot: str) -> RawJob:
    allowed = {f.name for f in fields(RawJob)}
    return RawJob(**{k: v for k, v in json.loads(snapshot).items() if k in allowed})


class Store:
    def __init__(self, path: str | Path | None = None):
        path = str(path if path is not None else DB_PATH)
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path, timeout=30)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA busy_timeout=30000")
        # A single portable file is intentional: Actions persists this in Git.
        self.conn.executescript(SCHEMA)
        columns = {row[1] for row in self.conn.execute("PRAGMA table_info(job_records)")}
        if "evaluation_next_attempt" not in columns:
            self.conn.execute("ALTER TABLE job_records ADD COLUMN evaluation_next_attempt REAL NOT NULL DEFAULT 0")
        if "evaluated_snapshot" not in columns:
            self.conn.execute("ALTER TABLE job_records ADD COLUMN evaluated_snapshot TEXT")
        self.conn.commit()

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc):
        self.conn.close()

    def source_initialized(self, company) -> bool:
        row = self.conn.execute(
            "SELECT initialized FROM source_state WHERE source_id=?", (company.source_id,)
        ).fetchone()
        if row and row["initialized"]:
            return True
        # Adopt the old ledger without re-alerting historical jobs.
        names = list(dict.fromkeys([company.name, *getattr(company, "legacy_names", [])]))
        placeholders = ",".join("?" for _ in names)
        return self.conn.execute(
            f"SELECT 1 FROM seen_jobs WHERE company IN ({placeholders}) AND source=? LIMIT 1",
            [*names, company.ats],
        ).fetchone() is not None

    def source_due(self, source_id: str, now: float) -> bool:
        row = self.conn.execute(
            "SELECT next_poll FROM source_state WHERE source_id=?", (source_id,)
        ).fetchone()
        return row is None or row["next_poll"] <= now

    def source_success(self, company, now: float) -> None:
        previous = self.conn.execute(
            "SELECT * FROM source_state WHERE source_id=?", (company.source_id,)
        ).fetchone()
        with self.conn:
            if previous and previous["incident_started"] is not None:
                notified = self.conn.execute(
                    "SELECT 1 FROM notification_outbox WHERE source_id=? AND kind='source_error' "
                    "AND status='delivered' AND created_at>=? LIMIT 1",
                    (company.source_id, previous["incident_started"]),
                ).fetchone()
                self.conn.execute(
                    "UPDATE notification_outbox SET status='cancelled' WHERE source_id=? "
                    "AND kind='source_error' AND status='pending'", (company.source_id,)
                )
                if notified:
                    self._queue(
                        f"recovery:{company.source_id}:{previous['incident_started']}",
                        "source_recovery", company.source_id,
                        f"✅ <b>Source recovered</b>\n{html.escape(company.name[:150])}", now,
                    )
            self.conn.execute(
                "INSERT INTO source_state(source_id,company,initialized,last_attempt,last_success,next_poll) "
                "VALUES (?,?,1,?,?,?) ON CONFLICT(source_id) DO UPDATE SET company=excluded.company, "
                "initialized=1,last_attempt=excluded.last_attempt,last_success=excluded.last_success,"
                "next_poll=excluded.next_poll,failure_count=0,last_error=NULL,incident_started=NULL,incident_notified=NULL",
                (company.source_id, company.name, now, now, now + company.poll_interval_seconds),
            )

    def source_failure(self, company, error: str, now: float, retry_after: float = 0) -> None:
        old = self.conn.execute(
            "SELECT * FROM source_state WHERE source_id=?", (company.source_id,)
        ).fetchone()
        failures = (old["failure_count"] if old else 0) + 1
        incident = old["incident_started"] if old and old["incident_started"] is not None else now
        last_notice = old["incident_notified"] if old else None
        delay = max(company.poll_interval_seconds, min(21600, 300 * 2 ** min(failures - 1, 7)), retry_after)
        payload = (
            f"⚠️ <b>Job source unavailable</b>\n{html.escape(company.name[:150])}\n"
            f"{html.escape(error[:500])}\nNext retry after {_iso(now + delay)}"
        )
        with self.conn:
            pending = self.conn.execute(
                "SELECT id FROM notification_outbox WHERE source_id=? AND kind='source_error' "
                "AND status='pending' LIMIT 1", (company.source_id,)
            ).fetchone()
            if pending:
                self.conn.execute("UPDATE notification_outbox SET payload=? WHERE id=?", (payload, pending["id"]))
            elif last_notice is None or now - last_notice >= 86400:
                self._queue(
                    f"incident:{company.source_id}:{incident}:{int(now // 86400)}",
                    "source_error", company.source_id, payload, now,
                )
                last_notice = now
            self.conn.execute(
                "INSERT INTO source_state(source_id,company,last_attempt,next_poll,failure_count,last_error,incident_started,incident_notified) "
                "VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(source_id) DO UPDATE SET company=excluded.company,"
                "last_attempt=excluded.last_attempt,next_poll=excluded.next_poll,failure_count=excluded.failure_count,"
                "last_error=excluded.last_error,incident_started=excluded.incident_started,incident_notified=excluded.incident_notified",
                (company.source_id, company.name, now, now + delay, failures, error[:1000], incident, last_notice),
            )

    def record_job(self, job: RawJob, now: float, *, baseline: bool = False, legacy_names=()) -> str:
        """Store before evaluating; interrupted evaluations remain pending."""
        previous = self.conn.execute("SELECT * FROM job_records WHERE job_key=?", (job.fingerprint,)).fetchone()
        if previous:
            cached = json.loads(previous["snapshot"])
            # Portal cards have abbreviated titles and omit detail locations.
            # Reusing unchanged card metadata prevents re-fetching every
            # rejected detail on every poll merely because enrichment expanded it.
            if job.source == 'academic' and job.listing_signature and job.listing_signature == cached.get('listing_signature'):
                for name in ('title', 'location', 'countries', 'employment_type'):
                    if cached.get(name):
                        setattr(job, name, cached[name])
            for name in ("description", "responsibilities", "requisition_id", "employer", "deadline", "funding"):
                if hasattr(job, name) and not getattr(job, name) and cached.get(name):
                    setattr(job, name, cached[name])
            material_fields = ("title", "location", "countries", "description", "responsibilities", "employer", "deadline", "funding", "employment_type")
            changed = any(cached.get(name) != getattr(job, name, None) for name in material_fields)
            previous_decision = json.loads(previous["decision"] or "{}")
            review_reasons = {"unknown_location", "missing_detail"}
            uncertain = bool(review_reasons.intersection(previous_decision.get("reasons", [])))
            if not job.description and {"no_robotics_work_evidence", "below_threshold"}.intersection(previous_decision.get("reasons", [])):
                uncertain = True
            status = previous["status"]
            if status in {"rejected", "duplicate"} and (changed or (uncertain and now >= previous["evaluation_next_attempt"])):
                status = "pending"
            with self.conn:
                self.conn.execute(
                    "UPDATE job_records SET snapshot=?,last_seen=?,status=?,company=? WHERE job_key=?",
                    (json.dumps(asdict(job), ensure_ascii=False), now, status, job.company, job.fingerprint),
                )
            if status == "pending" and not changed and now < previous["evaluation_next_attempt"]:
                return "deferred"
            return status
        names = list(dict.fromkeys([job.company, *legacy_names]))
        legacy = [f"{job.source}:{name}:{job.external_id}" for name in names]
        fingerprints = list(dict.fromkeys([job.fingerprint, *legacy]))
        placeholders = ",".join("?" for _ in fingerprints)
        seen = self.conn.execute(
            f"SELECT first_seen_at FROM seen_jobs WHERE fingerprint IN ({placeholders}) ORDER BY first_seen_at LIMIT 1", fingerprints
        ).fetchone()
        # Teamtailor historically used the entire '<number>-<slug>' segment
        # as its external ID. Adopt the numeric URL identity from the old
        # ledger when a title edit changes only that slug.
        inherited_baseline = None
        requisition = getattr(job, "requisition_id", None)
        if not seen and job.source == "teamtailor" and requisition and str(requisition).isdigit():
            names_sql = ",".join("?" for _ in names)
            seen = self.conn.execute(
                f"SELECT first_seen_at FROM seen_jobs s WHERE company IN ({names_sql}) AND source='teamtailor' "
                "AND (url LIKE ? OR url LIKE ?) AND NOT EXISTS "
                "(SELECT 1 FROM job_records j WHERE j.job_key=s.fingerprint) ORDER BY first_seen_at LIMIT 1",
                [*names, f"%/jobs/{requisition}-%", f"%/jobs/{requisition}"],
            ).fetchone()
            if not seen:
                for candidate in self.conn.execute(
                    "SELECT first_seen,status,snapshot FROM job_records WHERE source_id=? AND status IN ('baseline','legacy')",
                    (job.source_id,),
                ):
                    if json.loads(candidate["snapshot"]).get("requisition_id") == requisition:
                        inherited_baseline = candidate
                        break
        status = "legacy" if seen else "baseline" if baseline else "pending"
        if inherited_baseline:
            status = inherited_baseline["status"]
        first_seen = inherited_baseline["first_seen"] if inherited_baseline else now
        if seen:
            try:
                stamp = dt.datetime.fromisoformat(seen["first_seen_at"].replace("Z", "+00:00"))
                first_seen = stamp.replace(tzinfo=dt.timezone.utc).timestamp() if stamp.tzinfo is None else stamp.timestamp()
            except (TypeError, ValueError):
                pass
        with self.conn:
            self.conn.execute(
                "INSERT INTO job_records(job_key,source_id,external_id,company,snapshot,first_seen,last_seen,status) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (job.fingerprint, job.source_id, job.external_id, job.company,
                 json.dumps(asdict(job), ensure_ascii=False), first_seen, now, status),
            )
            self.conn.execute(
                "INSERT OR IGNORE INTO seen_jobs VALUES (?,?,?,?,?,?,?)",
                (job.fingerprint, job.company, job.source, job.title, job.location, job.url, _iso(now)),
            )
        return status

    def evaluation_failed(self, job_key: str, error: str, now: float | None = None, retry_after: float = 0) -> None:
        import time
        now = time.time() if now is None else now
        with self.conn:
            self.conn.execute(
                "UPDATE job_records SET evaluation_error=?,evaluation_next_attempt=? WHERE job_key=? AND status='pending'",
                (error[:1000], now + max(3600, retry_after), job_key),
            )

    def find_duplicate(self, job: RawJob, now: float) -> str | None:
        """Group explicit requisitions or near-identical content, never title alone."""
        if "standing call" in (getattr(job, "employment_type", None) or "").casefold():
            # The source deliberately changes identity when relevant standing
            # recruitment text changes; those updates must remain visible.
            return None
        location = _plain(job.location)
        countries = sorted(c.casefold() for c in getattr(job, "countries", []) or [])
        requisition = getattr(job, "requisition_id", None)
        description = _plain(getattr(job, "responsibilities", None) or job.description)
        for row in self.conn.execute(
            "SELECT job_key,snapshot FROM job_records WHERE source_id=? AND job_key<>? "
            "AND status='eligible' AND last_seen>=?",
            (job.source_id, job.fingerprint, now - 30 * 86400),
        ):
            candidate = _job_from_snapshot(row["snapshot"])
            other_req = getattr(candidate, "requisition_id", None)
            other_countries = sorted(c.casefold() for c in getattr(candidate, "countries", []) or [])
            if requisition and other_req:
                if requisition == other_req and (countries == other_countries if countries else location == _plain(candidate.location)):
                    return row["job_key"]
                continue
            if requisition or other_req or _plain(job.title) != _plain(candidate.title) or location != _plain(candidate.location):
                continue
            other_desc = _plain(getattr(candidate, "responsibilities", None) or candidate.description)
            if len(description) >= 300 and len(other_desc) >= 300 and SequenceMatcher(None, description, other_desc, autojunk=False).ratio() >= .97:
                return row["job_key"]
        return None

    def save_evaluation(self, job: RawJob, decision, now: float, payload: str | None, duplicate_of: str | None = None) -> None:
        data = asdict(decision) if not isinstance(decision, dict) else dict(decision)
        status = "duplicate" if duplicate_of else "eligible" if data["eligible"] else "rejected"
        with self.conn:
            self.conn.execute(
                "UPDATE job_records SET snapshot=?,status=?,evaluated_at=?,rule_version=?,decision=?,"
                "evaluation_error=NULL,duplicate_of=?,evaluation_next_attempt=?,evaluated_snapshot=? WHERE job_key=?",
                (json.dumps(asdict(job), ensure_ascii=False), status, now, data.get("rule_version", "2"),
                 json.dumps(data, ensure_ascii=False), duplicate_of, now + 3600,
                 json.dumps(asdict(job), ensure_ascii=False), job.fingerprint),
            )
            if status == "eligible" and payload:
                self._queue(f"job:{job.fingerprint}", "job", job.source_id, payload, now)

    def _queue(self, dedup_key: str, kind: str, source_id: str, payload: str, now: float) -> None:
        self.conn.execute(
            "INSERT OR IGNORE INTO notification_outbox(dedup_key,kind,source_id,payload,created_at) VALUES (?,?,?,?,?)",
            (dedup_key, kind, source_id, payload, now),
        )

    def due_notifications(self, now: float, limit: int = 20, source_ids: list[str] | None = None) -> list[sqlite3.Row]:
        if source_ids == []:
            return []
        clause = ""
        parameters = [now]
        if source_ids is not None:
            clause = " AND source_id IN (" + ",".join("?" for _ in source_ids) + ")"
            parameters.extend(source_ids)
        parameters.append(limit)
        return self.conn.execute(
            "SELECT * FROM notification_outbox WHERE status='pending' AND next_attempt<=? " + clause +
            " ORDER BY CASE kind WHEN 'job' THEN 0 ELSE 1 END,id LIMIT ?", parameters
        ).fetchall()

    def delivered(self, notification_id: int, now: float, message_id: int | None = None) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE notification_outbox SET status='delivered',attempts=attempts+1,delivered_at=?,"
                "last_error=NULL,telegram_message_id=? WHERE id=?", (now, message_id, notification_id)
            )

    def delivery_failed(self, row, error: str, now: float, retry_after: float = 0) -> None:
        delay = max(60, min(21600, 60 * 2 ** min(row["attempts"], 9)), retry_after)
        with self.conn:
            self.conn.execute(
                "UPDATE notification_outbox SET attempts=attempts+1,last_error=?,next_attempt=? WHERE id=?",
                (error[:1000], now + delay, row["id"]),
            )

    def summary(self) -> dict:
        return {
            "sources": [dict(r) for r in self.conn.execute("SELECT * FROM source_state ORDER BY company")],
            "jobs": {r[0]: r[1] for r in self.conn.execute("SELECT status,COUNT(*) FROM job_records GROUP BY status")},
            "outbox": {r[0]: r[1] for r in self.conn.execute("SELECT status,COUNT(*) FROM notification_outbox GROUP BY status")},
        }


# Compatibility helpers for the original ledger.
def has_any_seen() -> bool:
    with Store() as store:
        return store.conn.execute("SELECT 1 FROM seen_jobs LIMIT 1").fetchone() is not None


def has_any_seen_for_company(company: str) -> bool:
    with Store() as store:
        return store.conn.execute("SELECT 1 FROM seen_jobs WHERE company=? LIMIT 1", (company,)).fetchone() is not None


def is_new(fingerprint: str) -> bool:
    with Store() as store:
        return store.conn.execute("SELECT 1 FROM seen_jobs WHERE fingerprint=?", (fingerprint,)).fetchone() is None


def mark_seen(job: RawJob, seen_at: str) -> None:
    with Store() as store, store.conn:
        store.conn.execute(
            "INSERT OR IGNORE INTO seen_jobs VALUES (?,?,?,?,?,?,?)",
            (job.fingerprint, job.company, job.source, job.title, job.location, job.url, seen_at),
        )
