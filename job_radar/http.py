"""Bounded, reusable public-source HTTP client.

429s are returned to the scheduler immediately; Retry-After is a durable
source cooldown, never a long sleep inside one fetch. No response bodies or
request URLs are included in errors (URLs can contain credentials).
"""
from collections import OrderedDict
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import ipaddress
import time
from urllib.parse import urlsplit

import requests


class SourceError(RuntimeError):
    def __init__(self, message, *, status_code=None, retry_after=None):
        super().__init__(message)
        self.status_code = status_code
        self.retry_after = retry_after


class RateLimitError(SourceError):
    def __init__(self, message="Source rate limited", retry_after=900):
        super().__init__(message, status_code=429, retry_after=float(retry_after))


def retry_after_seconds(value, default=900):
    if not value:
        return float(default)
    try:
        return max(1.0, float(value))
    except (ValueError, TypeError):
        try:
            date = parsedate_to_datetime(value)
            if date.tzinfo is None:
                date = date.replace(tzinfo=timezone.utc)
            return max(1.0, (date - datetime.now(timezone.utc)).total_seconds())
        except (ValueError, TypeError, OverflowError):
            return float(default)


def public_url(url):
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise SourceError("Source requires an absolute public HTTP(S) URL without credentials")
    host = parsed.hostname.lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".local"):
        raise SourceError("Local source URLs are not permitted")
    try:
        if not ipaddress.ip_address(host).is_global:
            raise SourceError("Private source addresses are not permitted")
    except ValueError:
        pass
    return url


class HttpClient:
    def __init__(self, session=None, *, retries=1, timeout=(5, 20), cache_size=32):
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": "job-radar/0.2 (+public careers monitoring)", "Accept": "application/json, application/xml, text/html;q=0.9, */*;q=0.8"})
        self.retries = retries
        self.timeout = timeout
        self.cache_size = cache_size
        self.cache = OrderedDict()

    def request(self, method, url, **kwargs):
        public_url(url)
        host = urlsplit(url).hostname
        kwargs.setdefault("timeout", self.timeout)
        headers = dict(kwargs.pop("headers", {}))
        cache_key = (url, repr(sorted((kwargs.get("params") or {}).items())))
        cached = self.cache.get(cache_key) if method.upper() == "GET" else None
        if cached is not None:
            if cached.headers.get("ETag"):
                headers.setdefault("If-None-Match", cached.headers["ETag"])
            if cached.headers.get("Last-Modified"):
                headers.setdefault("If-Modified-Since", cached.headers["Last-Modified"])
        for attempt in range(self.retries + 1):
            try:
                response = self.session.request(method, url, headers=headers, **kwargs)
            except requests.RequestException:
                if attempt < self.retries:
                    time.sleep(1)
                    continue
                raise SourceError(f"Transport failure from {host}") from None
            public_url(response.url or url)
            if response.status_code == 304:
                if cached is None:
                    raise SourceError(f"Unexpected HTTP 304 from {host}")
                return cached
            if response.status_code == 429:
                raise RateLimitError(f"HTTP 429 from {host}", retry_after_seconds(response.headers.get("Retry-After")))
            if response.status_code in {500, 502, 503, 504} and attempt < self.retries:
                delay = retry_after_seconds(response.headers.get("Retry-After"), default=1)
                if delay <= 2:
                    time.sleep(delay)
                    continue
                raise SourceError(f"HTTP {response.status_code} from {host}", status_code=response.status_code, retry_after=delay)
            if response.status_code >= 400:
                raise SourceError(f"HTTP {response.status_code} from {host}", status_code=response.status_code)
            if response.status_code < 200 or response.status_code >= 300:
                raise SourceError(f"Unexpected HTTP {response.status_code} from {host}")
            if len(response.content) > 25_000_000:
                raise SourceError(f"Oversized source response from {host}")
            if method.upper() == "GET" and (response.headers.get("ETag") or response.headers.get("Last-Modified")):
                self.cache[cache_key] = response
                self.cache.move_to_end(cache_key)
                while len(self.cache) > self.cache_size:
                    self.cache.popitem(last=False)
            return response
        raise SourceError(f"No response from {host}")


CLIENT = HttpClient()


def get(url, **kwargs):
    return CLIENT.request("GET", url, **kwargs)


def post(url, **kwargs):
    return CLIENT.request("POST", url, **kwargs)


def json_data(response):
    try:
        return response.json()
    except (ValueError, TypeError):
        raise SourceError("Source returned invalid JSON") from None
