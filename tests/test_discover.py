from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import yaml

from job_radar import discover
from job_radar.http import SourceError


def page(monkeypatch, text="", url="https://careers.example.org/jobs"):
    getter = Mock(return_value=SimpleNamespace(url=url, text=text))
    monkeypatch.setattr(discover.http, "get", getter)
    return getter


@pytest.mark.parametrize("host", ["boards.eu.greenhouse.io", "job-boards.eu.greenhouse.io", "job-boards.greenhouse.io"])
def test_greenhouse_eu_board_uses_global_api_token(monkeypatch, host):
    page(monkeypatch, text=f'<a href="https://{host}/exampleboard/jobs/123">Apply</a>')
    result = discover.detect_config("https://careers.example.org/jobs")
    assert (result["ats"], result["identifier"]) == ("greenhouse", "exampleboard")
    assert "region" not in result
    assert result["enabled"] is False


@pytest.mark.parametrize("region", ["de", "com"])
def test_personio_region_is_preserved(monkeypatch, region):
    page(monkeypatch, url=f"https://example.jobs.personio.{region}/")
    result = discover.detect_config("https://careers.example.org/jobs")
    assert (result["ats"], result["identifier"], result["region"]) == ("personio", "example", region)


def test_nonstandard_personio_hostname(monkeypatch):
    page(monkeypatch, url="https://robotise-jobs.personio.de/")
    assert discover.detect_config("https://careers.example.org/jobs")["identifier"] == "robotise-jobs.personio.de"


@pytest.mark.parametrize("url", ["https://jobs.eu.lever.co/example", "https://api.eu.lever.co/v0/postings/example?mode=json"])
def test_lever_eu_region(monkeypatch, url):
    page(monkeypatch, text=f'<iframe src="{url}"></iframe>')
    result = discover.detect_config("https://careers.example.org/jobs")
    assert (result["ats"], result["identifier"], result["region"]) == ("lever", "example", "eu")


@pytest.mark.parametrize("url", [
    "https://ag.wd3.myworkdayjobs.com/Airbus",
    "https://ag.wd3.myworkdayjobs.com/en-US/Airbus/job/Germany/example",
    "https://ag.wd3.myworkdayjobs.com/wday/cxs/ag/Airbus/jobs",
])
def test_workday_keeps_complete_tenant_shard_site(monkeypatch, url):
    page(monkeypatch, url=url)
    assert discover.detect_config("https://careers.example.org/jobs")["identifier"] == "ag/wd3/Airbus"


@pytest.mark.parametrize("url,ats,identifier", [
    ("https://api.ashbyhq.com/posting-api/job-board/example", "ashby", "example"),
    ("https://careers.smartrecruiters.com/ExampleGroup", "smartrecruiters", "ExampleGroup"),
    ("https://api.smartrecruiters.com/v1/companies/ExampleGroup/postings", "smartrecruiters", "ExampleGroup"),
    ("https://boards-api.greenhouse.io/v1/boards/example/jobs", "greenhouse", "example"),
])
def test_json_board_patterns(monkeypatch, url, ats, identifier):
    page(monkeypatch, text=f'<a href="{url}">Jobs</a>')
    assert discover.detect("https://careers.example.org/jobs") == (ats, identifier)


def test_relative_teamtailor_rss_link(monkeypatch):
    page(monkeypatch, text='<link type="application/rss+xml" href="/jobs.rss?per_page=200">')
    result = discover.detect_config("https://careers.example.org/jobs")
    assert (result["ats"], result["identifier"]) == ("teamtailor", "https://careers.example.org")


def test_json_ld_nested_job_posting(monkeypatch):
    page(monkeypatch, text='<script type="application/ld+json">{"@graph":[{"@type":["Thing","JobPosting"],"title":"Robotics Engineer"}]}</script>')
    result = discover.detect_config("https://careers.example.org/jobs")
    assert (result["ats"], result["identifier"]) == ("html", "https://careers.example.org/jobs")


def test_javascript_only_or_invalid_json_is_not_an_invented_feed(monkeypatch):
    page(monkeypatch, text='<script type="application/ld+json">bad JSON</script><div id="jobs"></div>')
    assert discover.detect_config("https://careers.example.org/jobs") is None


def test_http_404_is_propagated(monkeypatch):
    monkeypatch.setattr(discover.http, "get", Mock(side_effect=SourceError("HTTP 404", status_code=404)))
    with pytest.raises(SourceError) as caught:
        discover.detect_config("https://careers.example.org/jobs")
    assert caught.value.status_code == 404


@pytest.mark.parametrize("url", ["file:///etc/passwd", "https://user:password@example.org/jobs", "/careers", "http://127.0.0.1/jobs"])
def test_invalid_url_rejected_before_fetch(monkeypatch, url):
    getter = page(monkeypatch)
    with pytest.raises(SourceError):
        discover.detect_config(url)
    getter.assert_not_called()


def test_command_ignores_comments_and_emits_disabled_region_aware_yaml(monkeypatch, tmp_path, capsys):
    path = tmp_path / "urls.txt"
    path.write_text("\n   # comment\n  https://example.jobs.personio.com/  # board\n", encoding="utf-8")
    page(monkeypatch, url="https://example.jobs.personio.com/")
    monkeypatch.setattr(discover.sys, "argv", ["discover", str(path)])
    discover.main()
    captured = capsys.readouterr()
    proposals = yaml.safe_load(captured.out)
    assert len(proposals) == 1
    assert proposals[0]["region"] == "com"
    assert proposals[0]["enabled"] is False
    assert "JavaScript" in captured.out


def test_command_continues_after_failure_and_exits_nonzero(monkeypatch, tmp_path, capsys):
    path = tmp_path / "urls.txt"
    path.write_text("https://missing.example.org/jobs\nhttps://example.jobs.personio.de/\n", encoding="utf-8")
    monkeypatch.setattr(discover.http, "get", Mock(side_effect=[SourceError("HTTP 404"), SimpleNamespace(url="https://example.jobs.personio.de/", text="")]))
    monkeypatch.setattr(discover.sys, "argv", ["discover", str(path)])
    with pytest.raises(SystemExit) as caught:
        discover.main()
    captured = capsys.readouterr()
    assert caught.value.code == 1
    assert yaml.safe_load(captured.out)[0]["enabled"] is False
    assert "HTTP 404" in captured.err
