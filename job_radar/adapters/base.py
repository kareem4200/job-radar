from abc import ABC, abstractmethod
import re
from urllib.parse import urlsplit

from job_radar.config import CompanyConfig
from job_radar.http import SourceError
from job_radar.models import RawJob


def country_code(value):
    if isinstance(value, dict):
        value = value.get("value") or value.get("name") or value.get("countryCode") or value.get("@id") or ""
    value = str(value or "").strip()
    aliases = {"germany": "DE", "deutschland": "DE", "deu": "DE", "switzerland": "CH", "schweiz": "CH", "france": "FR", "united kingdom": "GB", "uk": "GB", "united states": "US", "usa": "US", "canada": "CA", "china": "CN", "austria": "AT", "spain": "ES", "netherlands": "NL", "italy": "IT", "poland": "PL", "india": "IN", "ukraine": "UA", "malaysia": "MY"}
    return aliases.get(value.casefold(), value.upper() if re.fullmatch(r"[A-Za-z]{2}", value) else "")


def countries_in(value):
    found = []
    if isinstance(value, dict):
        types = value.get("@type", [])
        types = [types] if isinstance(types, str) else types
        if "Country" in types:
            code = country_code(value.get("name") or value.get("identifier"))
            if code:
                found.append(code)
        for key, child in value.items():
            if key in {"addressCountry", "country", "countryCode", "countryAlpha2", "country_code"}:
                code = country_code(child)
                if code and code not in found:
                    found.append(code)
            elif isinstance(child, (dict, list)):
                found.extend(code for code in countries_in(child) if code not in found)
    elif isinstance(value, list):
        for child in value:
            found.extend(code for code in countries_in(child) if code not in found)
    return found


def list_field(data, key):
    if not isinstance(data, dict) or key not in data or not isinstance(data[key], list):
        raise SourceError(f"Listing schema changed: expected '{key}' array")
    return data[key]


def validate_jobs(jobs, company):
    ids = set()
    for job in jobs:
        if not str(job.external_id or "").strip() or str(job.external_id) in {"None", "null"} or not job.title.strip():
            raise SourceError("Listing contains a job without a stable ID/title")
        if not job.url or urlsplit(job.url).scheme not in {"http", "https"}:
            raise SourceError("Listing contains a job without a public URL")
        if job.external_id in ids:
            raise SourceError("Listing contains repeated job IDs; source may ignore pagination")
        ids.add(job.external_id)
        job.source_id = company.source_id
    return jobs


class JobAdapter(ABC):
    """Normalize a complete public listing; failures must never look empty."""
    ats_name: str

    @abstractmethod
    def fetch_jobs(self, company: CompanyConfig) -> list[RawJob]:
        ...

    def fetch_description(self, company: CompanyConfig, job: RawJob) -> str | None:
        return None
