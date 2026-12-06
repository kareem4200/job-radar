from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from unittest.mock import Mock

import pytest
import requests

from job_radar.http import HttpClient, RateLimitError, SourceError, public_url, retry_after_seconds


def response(status=200, headers=None, body=b'{}'):
    value = requests.Response()
    value.status_code = status
    value.url = "https://careers.example.org/jobs"
    value.headers.update(headers or {})
    value._content = body
    return value


def client_with(*responses):
    session = Mock()
    session.headers = {}
    session.request.side_effect = responses
    return HttpClient(session=session), session


def test_429_is_immediate_and_preserves_retry_after(monkeypatch):
    sleep = Mock()
    monkeypatch.setattr("job_radar.http.time.sleep", sleep)
    client, session = client_with(response(429, {"Retry-After": "120"}))
    with pytest.raises(RateLimitError) as caught:
        client.request("GET", "https://careers.example.org/jobs")
    assert caught.value.retry_after == 120
    assert session.request.call_count == 1
    sleep.assert_not_called()


def test_transient_retry_is_bounded(monkeypatch):
    monkeypatch.setattr("job_radar.http.time.sleep", lambda _: None)
    client, session = client_with(response(503), response(503), response())
    with pytest.raises(SourceError):
        client.request("GET", "https://careers.example.org/jobs")
    assert session.request.call_count == 2


def test_long_retry_after_becomes_scheduler_cooldown(monkeypatch):
    sleep = Mock()
    monkeypatch.setattr("job_radar.http.time.sleep", sleep)
    client, _ = client_with(response(503, {"Retry-After": "180"}))
    with pytest.raises(SourceError) as caught:
        client.request("GET", "https://careers.example.org/jobs")
    assert caught.value.retry_after == 180
    sleep.assert_not_called()


def test_transport_error_does_not_expose_url_or_request_exception(monkeypatch):
    monkeypatch.setattr("job_radar.http.time.sleep", lambda _: None)
    client, _ = client_with(requests.Timeout("secret_token"), requests.Timeout("secret_token"))
    with pytest.raises(SourceError) as caught:
        client.request("GET", "https://careers.example.org/jobs?token=secret_token")
    assert "secret_token" not in str(caught.value)


def test_conditional_cache_reuses_body_on_304():
    original = response(headers={"ETag": '"version-1"'})
    client, session = client_with(original, response(304))
    assert client.request("GET", "https://careers.example.org/jobs") is original
    assert client.request("GET", "https://careers.example.org/jobs") is original
    assert session.request.call_args.kwargs["headers"]["If-None-Match"] == '"version-1"'


def test_retry_after_accepts_http_date():
    future = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=120))
    assert 115 <= retry_after_seconds(future) <= 120
    assert retry_after_seconds("bad", default=60) == 60


@pytest.mark.parametrize("url", ["file:///etc/passwd", "http://localhost/jobs", "http://127.0.0.1/jobs", "http://169.254.169.254/latest", "https://user:password@example.org/jobs"])
def test_source_url_requires_public_http_without_credentials(url):
    with pytest.raises(SourceError):
        public_url(url)
