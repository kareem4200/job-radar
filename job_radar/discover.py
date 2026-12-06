"""Suggest disabled sources from public careers pages: python -m job_radar.discover urls.txt.

This never edits configuration or verifies/enables feeds. JavaScript-only pages
still require manual browser/network inspection and a healthcheck before activation.
"""
import html
from html.parser import HTMLParser
import json
import re
import sys
from urllib.parse import urljoin, urlsplit

import yaml

from job_radar import http
from job_radar.http import SourceError, public_url


class _Evidence(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links, self.scripts = [], []
        self._json, self._parts = False, []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in {"a", "link"} and attrs.get("href"):
            self.links.append(attrs["href"])
        if tag == "script":
            self._json = attrs.get("type", "").lower().split(";", 1)[0].strip() == "application/ld+json"
            self._parts = []

    def handle_data(self, data):
        if self._json:
            self._parts.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self._json:
            self.scripts.append("".join(self._parts))
            self._json, self._parts = False, []


def _job_posting(value):
    if isinstance(value, dict):
        types = value.get("@type", [])
        types = [types] if isinstance(types, str) else types
        if isinstance(types, list) and any(str(t).rsplit("/", 1)[-1] == "JobPosting" for t in types):
            return True
        return any(_job_posting(child) for child in value.values() if isinstance(child, (dict, list)))
    return isinstance(value, list) and any(_job_posting(child) for child in value)


def _proposal(ats, identifier, **fields):
    return {"name": "CHANGE_ME", "ats": ats, "identifier": identifier, **fields, "enabled": False}


def detect_config(url: str) -> dict | None:
    """Retain region/site information; invalid URLs and HTTP failures raise.

    Detection suggests a candidate, not a verified source. No source is enabled.
    """
    url = public_url(url.strip())
    response = http.get(url, timeout=(5, 15), allow_redirects=True)
    final_url = public_url(response.url or url)
    text = html.unescape(response.text).replace("\\/", "/")
    haystack = final_url + "\n" + text
    patterns = [
        ("greenhouse", r"\b(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/([A-Za-z0-9_-]+)"),
        ("greenhouse", r"\bboards-api\.greenhouse\.io/v1/boards/([A-Za-z0-9_-]+)"),
        ("ashby", r"\bjobs\.ashbyhq\.com/([A-Za-z0-9_-]+)"),
        ("ashby", r"\bapi\.ashbyhq\.com/posting-api/job-board/([A-Za-z0-9_-]+)"),
        ("smartrecruiters", r"\b(?:careers|jobs)\.smartrecruiters\.com/([A-Za-z0-9_-]+)"),
        ("smartrecruiters", r"\bapi\.smartrecruiters\.com/v1/companies/([A-Za-z0-9_-]+)"),
    ]
    for ats, pattern in patterns:
        match = re.search(pattern, haystack)
        if match:
            # EU Greenhouse careers frontends use the global API, not an EU API.
            return _proposal(ats, match.group(1))
    match = re.search(r"\b(?:jobs|api)(\.eu)?\.lever\.co/(?:v0/postings/)?([A-Za-z0-9_-]+)", haystack)
    if match:
        return _proposal("lever", match.group(2), **({"region": "eu"} if match.group(1) else {}))
    match = re.search(r"\b([A-Za-z0-9_-]+)\.jobs\.personio\.(de|com)\b", haystack)
    if match:
        return _proposal("personio", match.group(1), region=match.group(2))
    match = re.search(r"\b([A-Za-z0-9_-]+\.personio\.(de|com))\b", haystack)
    if match:
        return _proposal("personio", match.group(1), region=match.group(2))
    match = re.search(
        r"\b([A-Za-z0-9_-]+)\.(wd\d*)\.myworkdayjobs\.com/"
        r"(?:wday/cxs/[A-Za-z0-9_-]+/|[a-z]{2}-[A-Z]{2}/)?([A-Za-z0-9_-]+)", haystack,
    )
    if match:
        return _proposal("workday", "/".join(match.groups()))
    parsed = urlsplit(final_url)
    evidence = _Evidence()
    evidence.feed(text)
    for target in [final_url] + [urljoin(final_url, link) for link in evidence.links]:
        path = urlsplit(target).path.rstrip("/")
        for suffix, ats in [("/jobs.rss", "teamtailor"), ("/sitemal.xml", "successfactors")]:
            if path.endswith(suffix):
                return _proposal(ats, target.split(suffix, 1)[0])
    if parsed.hostname and parsed.hostname.endswith(".teamtailor.com"):
        return _proposal("teamtailor", f"{parsed.scheme}://{parsed.netloc}")
    for script in evidence.scripts:
        try:
            value = json.loads(script)
        except (ValueError, TypeError):
            continue
        if _job_posting(value):
            return _proposal("html", final_url)
    return None


def detect(url: str) -> tuple[str, str] | None:
    """Compatibility helper; detect_config also preserves provider regions."""
    result = detect_config(url)
    return (result["ats"], result["identifier"]) if result else None


def main() -> None:
    if len(sys.argv) != 2:
        print("Usage: python -m job_radar.discover urls.txt", file=sys.stderr)
        raise SystemExit(1)
    try:
        with open(sys.argv[1], encoding="utf-8") as source:
            urls = [line.strip().split(" #", 1)[0].strip() for line in source if line.strip() and not line.lstrip().startswith("#")]
    except OSError as exc:
        print(f"Cannot read URL file: {exc}", file=sys.stderr)
        raise SystemExit(1) from None
    print("# Disabled proposals only. Verify each feed with healthcheck before enabling.")
    print("# JavaScript-only pages still require manual browser/network inspection.\n")
    failed = False
    for url in urls:
        try:
            result = detect_config(url)
        except (SourceError, ValueError) as exc:
            print(f"# Source discovery failed: {exc}", file=sys.stderr)
            failed = True
            continue
        if result:
            print(yaml.safe_dump([result], sort_keys=False, allow_unicode=True).strip())
        else:
            print("# No supported source evidence found; inspect this page manually.")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
