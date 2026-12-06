from dataclasses import dataclass

import pytest

from job_radar import main
from job_radar.config import CompanyConfig
from job_radar.models import RawJob
from job_radar.notifier import DeliveryResult
from job_radar.storage import Store


@dataclass
class Decision:
    eligible: bool = True
    score: int = 40
    matched: list = None
    reasons: list = None
    track: str = "industry"
    country_status: str = "germany"
    rule_version: str = "2"

    def __post_init__(self):
        self.matched = ["robot"]
        self.reasons = []


class Adapter:
    def __init__(self):
        self.jobs = []
        self.failure = None
        self.detail_failure = None
        self.fetches = 0

    def fetch_jobs(self, company):
        self.fetches += 1
        if self.failure:
            raise self.failure
        return self.jobs

    def fetch_description(self, company, job):
        if self.detail_failure:
            raise self.detail_failure
        return "We develop robot navigation."


@pytest.fixture
def setup(tmp_path, monkeypatch):
    source = CompanyConfig("Example", "test", "example", default_country="DE")
    adapter = Adapter()
    sent = []
    monkeypatch.setattr(main, "ADAPTERS", {"test": adapter})
    monkeypatch.setattr(main, "evaluate_job", lambda *args: Decision())
    monkeypatch.setattr(main.time, "sleep", lambda *args: None)
    def send(text):
        sent.append(text)
        return DeliveryResult(True, message_id=len(sent))
    monkeypatch.setattr(main, "send_telegram_message", send)
    return source, adapter, sent, tmp_path / "state.sqlite3"


def posting(external_id="1", **changes):
    values = dict(source="test", company="Example", external_id=external_id, title="Robotics Engineer",
                  location="Munich", url=f"https://example.org/jobs/{external_id}")
    values.update(changes)
    return RawJob(**values)


def poll(setup, **kwargs):
    source, _, _, path = setup
    return main.run(companies=[source], keywords={}, db_path=path, **kwargs)


def test_empty_initial_source_then_first_vacancy_alerts(setup):
    source, adapter, sent, path = setup
    assert poll(setup, now=100) == 0
    adapter.jobs = [posting()]
    assert poll(setup, now=400) == 0
    assert len(sent) == 1
    with Store(path) as store:
        assert store.summary()["outbox"] == {"delivered": 1}


def test_first_existing_backlog_baselines_silently_then_new_job_alerts(setup):
    source, adapter, sent, path = setup
    adapter.jobs = [posting()]
    assert poll(setup, now=100) == 0
    assert not sent
    adapter.jobs.append(posting("2"))
    assert poll(setup, now=400) == 0
    assert len(sent) == 1
    assert poll(setup, now=700) == 0
    assert len(sent) == 1


def test_verified_default_country_never_overrides_explicit_foreign_location(setup):
    source, adapter, sent, path = setup
    foreign = posting(location="Zurich")
    main._prepare(source, foreign)
    assert foreign.countries == []
    assert main.country_status(foreign) == "foreign"


def test_country_enrichment_occurs_even_when_description_already_present(setup):
    source, adapter, sent, path = setup
    source.default_country = None
    poll(setup, now=100)
    adapter.jobs = [posting(location="2 Locations", description="Develop robots.")]
    calls = []
    def enrich(company, job):
        calls.append(job.external_id)
        job.location = "Munich"
        job.countries = ["DE"]
        return job.description
    adapter.fetch_description = enrich
    assert poll(setup, now=400) == 0
    assert calls == ["1"]
    assert len(sent) == 1


def test_metadata_only_detail_does_not_destroy_existing_description(setup):
    source, adapter, sent, path = setup
    source.default_country = None
    poll(setup, now=100)
    adapter.jobs = [posting(location="2 Locations", description="Develop robot navigation.")]
    def enrich(company, job):
        job.location = "Munich"
        job.countries = ["DE"]
        return None
    adapter.fetch_description = enrich
    assert poll(setup, now=400) == 0
    with Store(path) as store:
        row = store.conn.execute("SELECT snapshot FROM job_records").fetchone()
        assert "Develop robot navigation" in row[0]


def test_failed_delivery_retries_without_reevaluating_seen_job(setup, monkeypatch):
    source, adapter, sent, path = setup
    poll(setup, now=100)
    adapter.jobs = [posting()]
    monkeypatch.setattr(main, "send_telegram_message", lambda *args: DeliveryResult(False, "Timeout", 500))
    assert poll(setup, now=400) == 1
    with Store(path) as store:
        assert store.summary()["outbox"] == {"pending": 1}
    monkeypatch.setattr(main, "send_telegram_message", lambda text: sent.append(text) or DeliveryResult(True))
    assert poll(setup, now=800) == 0
    assert not sent
    assert poll(setup, now=900) == 0
    assert len(sent) == 1


def test_description_failure_stays_pending_and_retries(setup):
    source, adapter, sent, path = setup
    poll(setup, now=100)
    adapter.jobs = [posting()]
    adapter.detail_failure = TimeoutError("Detail timeout")
    assert poll(setup, now=400) == 1
    assert not sent
    with Store(path) as store:
        assert store.summary()["jobs"] == {"pending": 1}
    adapter.detail_failure = None
    assert poll(setup, now=700) == 0
    assert not sent
    assert poll(setup, now=4000) == 0
    assert len(sent) == 1


def test_dry_run_and_initial_review_never_create_db_or_send(setup):
    source, adapter, sent, path = setup
    adapter.jobs = [posting()]
    assert poll(setup, now=100, dry_run=True) == 0
    assert poll(setup, now=100, review_initial=True) == 0
    assert not path.exists()
    assert not path.with_suffix(".sqlite3.lock").exists()
    assert not sent


def test_source_cooldown_and_incident_recovery(setup):
    source, adapter, sent, path = setup
    adapter.failure = TimeoutError("Source timeout")
    assert poll(setup, now=100) == 1
    assert adapter.fetches == 1 and len(sent) == 1
    assert poll(setup, now=200) == 0
    assert adapter.fetches == 1
    assert poll(setup, now=400) == 1
    assert len(sent) == 1
    adapter.failure = None
    assert poll(setup, now=1000) == 0
    assert len(sent) == 2 and "recovered" in sent[-1]


def test_lock_prevents_overlapping_poll(setup):
    source, adapter, sent, path = setup
    with main._run_lock(path) as acquired:
        assert acquired
        assert poll(setup, now=100) == 0
    assert adapter.fetches == 0
    assert not path.exists()


def test_replay_requires_read_only_mode(setup):
    with pytest.raises(ValueError, match="requires"):
        poll(setup, now=100, replay=True)


def test_unexpected_delivery_exception_remains_queued(setup, monkeypatch):
    source, adapter, sent, path = setup
    poll(setup, now=100)
    adapter.jobs = [posting()]
    def failed(*args):
        raise RuntimeError("Delivery failed")
    monkeypatch.setattr(main, "send_telegram_message", failed)
    assert poll(setup, now=400) == 1
    with Store(path) as store:
        assert store.summary()["outbox"] == {"pending": 1}


def test_different_source_failure_does_not_stop_healthy_source(setup, monkeypatch):
    source, adapter, sent, path = setup
    second = CompanyConfig("Other", "broken", "other")
    class Broken:
        def fetch_jobs(self, source):
            raise TimeoutError("Unavailable")
    monkeypatch.setattr(main, "ADAPTERS", {"test": adapter, "broken": Broken()})
    assert main.run(companies=[second, source], keywords={}, db_path=path, now=100) == 1
    assert adapter.fetches == 1
    with Store(path) as store:
        assert store.source_initialized(source)


def test_bounded_outbox_does_not_drop_remaining_notifications(setup):
    source, adapter, sent, path = setup
    poll(setup, now=100)
    adapter.jobs = [posting(str(i)) for i in range(5)]
    assert poll(setup, now=400, max_alerts=2) == 0
    assert len(sent) == 2
    with Store(path) as store:
        assert store.summary()["outbox"] == {"delivered": 2, "pending": 3}
    assert poll(setup, now=401, max_alerts=2) == 0
    assert len(sent) == 4


def test_company_filter_does_not_deliver_other_sources_pending_messages(setup):
    source, adapter, sent, path = setup
    with Store(path) as store, store.conn:
        store._queue("other:1", "job", "other:source", "Another employer's job", 100)
    assert poll(setup, now=100) == 0
    assert not sent
    with Store(path) as store:
        assert store.summary()["outbox"] == {"pending": 1}
    assert main.run(companies=[], keywords={}, db_path=path, now=200) == 0
    assert not sent


def test_renamed_legacy_company_suppresses_history_but_alerts_new_job(setup):
    source, adapter, sent, path = setup
    source.legacy_names = ["Old label"]
    with Store(path) as store, store.conn:
        store.conn.execute("INSERT INTO seen_jobs VALUES (?,?,?,?,?,?,?)", (
            "test:Old label:1", "Old label", "test", "Robotics Engineer", "Munich", "https://example.org/jobs/1", "2026-01-01",
        ))
    adapter.jobs = [posting("1"), posting("2")]
    assert poll(setup, now=100) == 0
    assert len(sent) == 1 and "jobs/2" in sent[0]
    with Store(path) as store:
        assert store.summary()["jobs"] == {"eligible": 1, "legacy": 1}
