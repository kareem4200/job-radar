from types import SimpleNamespace

import requests

from job_radar import notifier
from job_radar.models import RawJob


def credentials(monkeypatch):
    monkeypatch.setattr(notifier, "TELEGRAM_BOT_TOKEN", "123456:secret_token_for_transport_tests")
    monkeypatch.setattr(notifier, "TELEGRAM_CHAT_ID", "42")


def test_missing_credentials_are_not_reported_as_delivered(monkeypatch):
    monkeypatch.setattr(notifier, "TELEGRAM_BOT_TOKEN", "")
    monkeypatch.setattr(notifier, "TELEGRAM_CHAT_ID", "")
    monkeypatch.setattr(notifier.requests, "post", lambda *a, **k: (_ for _ in ()).throw(AssertionError("network")))
    result = notifier.send_telegram_message("Hello")
    assert not result.delivered and result.retry_after == 3600


def test_transport_error_never_exposes_bot_token(monkeypatch):
    credentials(monkeypatch)
    def failed(*args, **kwargs):
        raise requests.ConnectionError("https://api.telegram.org/bot123456:secret_token_for_transport_tests/sendMessage")
    monkeypatch.setattr(notifier.requests, "post", failed)
    result = notifier.send_telegram_message("Hello")
    assert not result.delivered
    assert "secret" not in result.error and "123456" not in result.error


def test_http_200_with_telegram_ok_false_is_failure(monkeypatch):
    credentials(monkeypatch)
    monkeypatch.setattr(notifier.requests, "post", lambda *a, **k: SimpleNamespace(ok=True, status_code=200, json=lambda: {"ok": False}))
    assert not notifier.send_telegram_message("Hello").delivered


def test_confirmed_telegram_result_and_rate_limit(monkeypatch):
    credentials(monkeypatch)
    monkeypatch.setattr(notifier.requests, "post", lambda *a, **k: SimpleNamespace(ok=True, status_code=200, json=lambda: {"ok": True, "result": {"message_id": 7}}))
    result = notifier.send_telegram_message("Hello")
    assert result.delivered and result.message_id == 7
    monkeypatch.setattr(notifier.requests, "post", lambda *a, **k: SimpleNamespace(ok=False, status_code=429, json=lambda: {"ok": False, "parameters": {"retry_after": 73}}))
    result = notifier.send_telegram_message("Hello")
    assert not result.delivered and result.retry_after == 73


def test_invalid_response_is_unconfirmed(monkeypatch):
    credentials(monkeypatch)
    def invalid():
        raise ValueError("Invalid JSON")
    monkeypatch.setattr(notifier.requests, "post", lambda *a, **k: SimpleNamespace(json=invalid))
    assert not notifier.send_telegram_message("Hello").delivered


def test_url_and_fields_are_html_escaped_and_bounded():
    job = RawJob("test", "Robotics & Co", "1", "<Robot> & Engineer", "Munich",
                 "https://example.org?a=1&b=2", employer="Institute <AI>", funding="E13 & 100%")
    message = notifier.format_job_alert(job, 50, ["robot & control"], "phd")
    assert "&lt;Robot&gt;" in message
    assert "a=1&amp;b=2" in message
    assert "Institute &lt;AI&gt;" in message
    huge = notifier.format_job_alert(
        RawJob("x", "&" * 10000, "1", "<" * 10000, "DE", "https://example.org"),
        50, ["&" * 10000],
    )
    assert len(huge) < 4096


def test_error_truncation_does_not_cut_html_entities():
    message = notifier.format_error_alert(["&" * 1000] * 100)
    assert len(message) < 4096
    assert message.count("&amp;") == message.count("&")


def test_standing_recruitment_is_not_claimed_to_be_new_funded_vacancy():
    job = RawJob("html", "Robot Learning Lab", "content-hash", "Doctoral research opportunities",
                 "Freiburg", "https://example.org/recruitment", employment_type="Research recruitment / standing call")
    message = notifier.format_job_alert(job, 40, ["robot"], "phd")
    assert "Research opportunity" in message and "New job" not in message
