import json
import sqlite3

import pytest

from job_radar.config import CompanyConfig
from job_radar.models import RawJob
from job_radar.storage import Store


def company(name="Example", source_id="personio:example"):
    return CompanyConfig(name, "personio", "example", source_id=source_id)


def job(external_id="1", **changes):
    values = dict(source="personio", company="Example", external_id=external_id,
                  title="Robotics Engineer", location="Munich", url=f"https://example.org/jobs/{external_id}",
                  source_id="personio:example", countries=["DE"])
    values.update(changes)
    return RawJob(**values)


DECISION = dict(eligible=True, score=40, matched=["robot"], reasons=[], track="industry", rule_version="2")


def test_legacy_migration_preserves_rows_and_does_not_realert(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE seen_jobs (fingerprint TEXT PRIMARY KEY,company TEXT NOT NULL,source TEXT NOT NULL,title TEXT NOT NULL,location TEXT,url TEXT,first_seen_at TEXT NOT NULL)")
    legacy = ("personio:Example:1", "Example", "personio", "Original title", "Munich", "https://example.org", "2026-01-01")
    connection.execute("INSERT INTO seen_jobs VALUES (?,?,?,?,?,?,?)", legacy)
    connection.commit()
    connection.close()
    with Store(path) as store:
        assert store.source_initialized(company())
        assert store.record_job(job(), 100) == "legacy"
        assert store.conn.execute("SELECT first_seen FROM job_records").fetchone()[0] == 1767225600
        assert tuple(store.conn.execute("SELECT * FROM seen_jobs WHERE fingerprint=?", (legacy[0],)).fetchone()) == legacy
        assert not store.due_notifications(100)
        assert store.record_job(job("2"), 100) == "pending"


def test_empty_feed_initialization_survives_restart(tmp_path):
    path = tmp_path / "state.sqlite3"
    with Store(path) as store:
        assert not store.source_initialized(company())
        store.source_success(company(), 100)
    with Store(path) as store:
        assert store.source_initialized(company())
        assert not store.source_due(company().source_id, 200)
        assert store.source_due(company().source_id, 400)


def test_source_id_survives_company_display_name_change(tmp_path):
    with Store(tmp_path / "state") as store:
        original = job()
        store.source_success(company(), 100)
        store.record_job(original, 100, baseline=True)
        renamed = job(company="New name")
        assert store.source_initialized(company(name="New name"))
        assert store.record_job(renamed, 400) == "baseline"
        assert store.conn.execute("SELECT COUNT(*) FROM job_records").fetchone()[0] == 1


def test_evaluation_and_message_are_one_transaction(tmp_path, monkeypatch):
    with Store(tmp_path / "state") as store:
        posting = job()
        store.record_job(posting, 100)
        def fail_queue(*args):
            raise RuntimeError("Simulated interruption")
        monkeypatch.setattr(store, "_queue", fail_queue)
        with pytest.raises(RuntimeError):
            store.save_evaluation(posting, DECISION, 100, "message")
        assert store.conn.execute("SELECT status FROM job_records").fetchone()[0] == "pending"
        assert not store.due_notifications(100)


def test_outbox_persists_failed_delivery_and_respects_retry_after(tmp_path):
    path = tmp_path / "state"
    with Store(path) as store:
        posting = job()
        store.record_job(posting, 100)
        store.save_evaluation(posting, DECISION, 100, "message")
        row = store.due_notifications(100)[0]
        store.delivery_failed(row, "Rate limited", 100, retry_after=600)
        assert not store.due_notifications(699)
    with Store(path) as store:
        row = store.due_notifications(700)[0]
        assert row["attempts"] == 1
        store.delivered(row["id"], 700, 42)
        assert not store.due_notifications(10000)
        assert store.summary()["outbox"] == {"delivered": 1}


def test_repeated_evaluation_does_not_queue_duplicate_message(tmp_path):
    with Store(tmp_path / "state") as store:
        posting = job()
        store.record_job(posting, 100)
        store.save_evaluation(posting, DECISION, 100, "message")
        store.save_evaluation(posting, DECISION, 101, "message")
        assert len(store.due_notifications(101)) == 1


def test_failed_detail_evaluation_retains_retry_state_and_cached_data(tmp_path):
    with Store(tmp_path / "state") as store:
        posting = job(description="Robotics task description")
        store.record_job(posting, 100)
        store.evaluation_failed(posting.fingerprint, "Timeout", 100)
        incoming = job(description=None)
        assert store.record_job(incoming, 400) == "deferred"
        assert store.record_job(incoming, 3700) == "pending"
        assert incoming.description == "Robotics task description"
        row = store.conn.execute("SELECT * FROM job_records").fetchone()
        assert row["evaluation_error"] == "Timeout"


def test_source_failure_cooldown_deduplicates_incidents_and_reports_recovery(tmp_path):
    with Store(tmp_path / "state") as store:
        source = company()
        store.source_failure(source, "429", 100, retry_after=1000)
        assert not store.source_due(source.source_id, 1099)
        assert store.source_due(source.source_id, 1100)
        store.source_failure(source, "429 again", 200)
        notices = store.due_notifications(200)
        assert len(notices) == 1
        assert "again" in notices[0]["payload"]
        store.delivered(notices[0]["id"], 200)
        store.source_failure(source, "429", 1000)
        assert not store.due_notifications(1000)
        store.source_success(source, 1200)
        notices = store.due_notifications(1200)
        assert len(notices) == 1 and notices[0]["kind"] == "source_recovery"
        assert store.summary()["sources"][0]["failure_count"] == 0


def test_recovery_cancels_unsent_incident_without_spamming_recovery(tmp_path):
    with Store(tmp_path / "state") as store:
        store.source_failure(company(), "Timeout", 100)
        store.source_success(company(), 200)
        assert not store.due_notifications(200)
        assert store.summary()["outbox"] == {"cancelled": 1}


def test_requisition_groups_translations_but_different_countries_remain_distinct(tmp_path):
    with Store(tmp_path / "state") as store:
        first = job(requisition_id="REQ-42")
        store.record_job(first, 100)
        store.save_evaluation(first, DECISION, 100, "message")
        translated = job("2", title="Ingenieur Robotik", requisition_id="REQ-42")
        assert store.find_duplicate(translated, 101) == first.fingerprint
        abroad = job("3", requisition_id="REQ-42", countries=["CH"], location="Zurich")
        assert store.find_duplicate(abroad, 101) is None


def test_title_alone_never_deduplicates_and_known_distinct_requisitions_survive(tmp_path):
    with Store(tmp_path / "state") as store:
        first = job(description="Design robots. " * 40, requisition_id="A")
        store.record_job(first, 100)
        store.save_evaluation(first, DECISION, 100, "message")
        other = job("2", description=first.description, requisition_id="B")
        assert store.find_duplicate(other, 101) is None
        assert store.find_duplicate(job("3"), 101) is None


def test_same_content_repost_groups_but_other_city_does_not(tmp_path):
    with Store(tmp_path / "state") as store:
        first = job(description="Develop navigation and motion planning for our mobile robot platform. " * 10)
        store.record_job(first, 100)
        store.save_evaluation(first, DECISION, 100, "message")
        assert store.find_duplicate(job("2", description=first.description), 101) == first.fingerprint
        assert store.find_duplicate(job("3", description=first.description, location="Aachen"), 101) is None


def test_rejected_decisions_are_auditable_and_not_queued(tmp_path):
    with Store(tmp_path / "state") as store:
        posting = job()
        store.record_job(posting, 100)
        decision = {**DECISION, "eligible": False, "reasons": ["Country not Germany"]}
        store.save_evaluation(posting, decision, 100, None)
        row = store.conn.execute("SELECT * FROM job_records").fetchone()
        assert row["status"] == "rejected"
        assert json.loads(row["decision"])["reasons"] == ["Country not Germany"]
        assert not store.due_notifications(100)


def test_rejected_material_change_re_evaluates_but_rule_change_alone_does_not(tmp_path):
    with Store(tmp_path / "state") as store:
        posting = job(location="Zurich", countries=["CH"])
        store.record_job(posting, 100)
        store.save_evaluation(posting, {**DECISION, "eligible": False, "reasons": ["foreign_location"]}, 100, None)
        assert store.record_job(job(location="Zurich", countries=["CH"]), 200) == "rejected"
        changed = job(location="Munich", countries=["DE"])
        assert store.record_job(changed, 200) == "pending"
        store.save_evaluation(changed, DECISION, 200, "message")
        assert len(store.due_notifications(200)) == 1
        assert store.record_job(job(title="Updated robotics title"), 300) == "eligible"
        assert len(store.due_notifications(300)) == 1


def test_unknown_location_review_retries_hourly_and_baseline_never_replays(tmp_path):
    with Store(tmp_path / "state") as store:
        posting = job(location="2 Locations", countries=[])
        store.record_job(posting, 100)
        store.save_evaluation(posting, {**DECISION, "eligible": False, "reasons": ["unknown_location"]}, 100, None)
        assert store.record_job(job(location="2 Locations", countries=[]), 400) == "rejected"
        assert store.record_job(job(location="2 Locations", countries=[]), 3700) == "pending"
        initial = job("2")
        store.record_job(initial, 100, baseline=True)
        assert store.record_job(job("2", title="Different robotics title"), 10000) == "baseline"


def test_cached_german_country_does_not_override_changed_foreign_location(tmp_path):
    with Store(tmp_path / "state") as store:
        posting = job()
        store.record_job(posting, 100)
        store.save_evaluation(posting, {**DECISION, "eligible": False, "reasons": ["outside_target_function"]}, 100, None)
        changed = job(title="Robotics Research Engineer", location="Zurich", countries=[])
        assert store.record_job(changed, 200) == "pending"
        assert changed.countries == []
        decision_snapshot = store.conn.execute("SELECT evaluated_snapshot FROM job_records").fetchone()[0]
        assert json.loads(decision_snapshot)["location"] == "Munich"


def test_standing_call_content_updates_are_not_semantically_suppressed(tmp_path):
    with Store(tmp_path / "state") as store:
        original = job(employment_type="Research recruitment / standing call", description="Develop robot learning. " * 40)
        store.record_job(original, 100)
        store.save_evaluation(original, DECISION, 100, "message")
        updated = job("new-content-hash", employment_type=original.employment_type,
                      description=original.description + "New project available.")
        assert store.find_duplicate(updated, 101) is None


def test_teamtailor_slug_change_adopts_old_ledger_identity(tmp_path):
    with Store(tmp_path / "state") as store:
        with store.conn:
            store.conn.execute("INSERT INTO seen_jobs VALUES (?,?,?,?,?,?,?)", (
                "teamtailor:Example:123-old-title", "Example", "teamtailor", "Old title", "Munich",
                "https://example.org/jobs/123-old-title", "2026-01-01",
            ))
        changed = job("123-new-title", source="teamtailor", source_id="teamtailor:https://example.org",
                      requisition_id="123", url="https://example.org/jobs/123-new-title")
        assert store.record_job(changed, 100) == "legacy"
        assert store.conn.execute("SELECT first_seen FROM job_records").fetchone()[0] == 1767225600


def test_teamtailor_baseline_slug_change_remains_baseline(tmp_path):
    with Store(tmp_path / "state") as store:
        first = job("123-old-title", source="teamtailor", source_id="teamtailor:https://example.org",
                    requisition_id="123", url="https://example.org/jobs/123-old-title")
        store.record_job(first, 100, baseline=True)
        changed = job("123-new-title", source="teamtailor", source_id=first.source_id,
                      requisition_id="123", url="https://example.org/jobs/123-new-title")
        assert store.record_job(changed, 400) == "baseline"
        assert not store.due_notifications(400)


def test_legacy_display_name_alias_adopts_history_and_original_timestamp(tmp_path):
    with Store(tmp_path / "state") as store:
        with store.conn:
            store.conn.execute("INSERT INTO seen_jobs VALUES (?,?,?,?,?,?,?)", (
                "personio:Old label:1", "Old label", "personio", "Old title", "Munich", "https://example.org", "2026-01-01",
            ))
        renamed = company(name="New label")
        renamed.legacy_names = ["Old label"]
        assert store.source_initialized(renamed)
        assert store.record_job(job(company="New label"), 100, legacy_names=renamed.legacy_names) == "legacy"
        assert store.conn.execute("SELECT first_seen FROM job_records").fetchone()[0] == 1767225600
        assert store.record_job(job("2", company="New label"), 100, legacy_names=renamed.legacy_names) == "pending"
        assert not store.due_notifications(100)


def test_unchanged_academic_card_reuses_enriched_metadata(tmp_path):
    with Store(tmp_path / 'state.sqlite3') as store:
        raw = job(source='academic', source_id='academic:portal', title='PhD robotics — University — City', location='', countries=[], listing_signature='same-card')
        assert store.record_job(raw, 100) == 'pending'
        raw.title='PhD robotics';raw.location='Mainz';raw.countries=['DE'];raw.employment_type='Doctoral opportunity'
        store.save_evaluation(raw, {**DECISION, 'eligible':False, 'reasons':['no_robotics_work_evidence']}, 100, None)
        fresh=job(source='academic',source_id='academic:portal',title='PhD robotics — University — City',location='',countries=[],listing_signature='same-card')
        assert store.record_job(fresh,200) == 'rejected'
        assert fresh.title=='PhD robotics' and fresh.countries==['DE']
        changed=job(source='academic',source_id='academic:portal',title='PhD Robot Learning — University — City',listing_signature='updated-card')
        assert store.record_job(changed,300) == 'pending'
