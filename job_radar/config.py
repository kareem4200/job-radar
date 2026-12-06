import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import yaml
from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"


@dataclass
class CompanyConfig:
    name: str
    ats: str  # Registry key: public ATS, html, or a disabled manual category.
    identifier: str  # Provider board token, hostname, or verified source URL.
    region: Optional[str] = None
    enabled: bool = True
    source_id: Optional[str] = None
    poll_interval_seconds: int = 300
    default_country: Optional[str] = None
    category: str = "industry"
    careers_url: Optional[str] = None
    options: dict = field(default_factory=dict)
    status: Optional[str] = None
    verified_at: Optional[str] = None
    legacy_names: list[str] = field(default_factory=list)

    def __post_init__(self):
        if not all(isinstance(v, str) and v.strip() for v in (self.name, self.ats, self.identifier)):
            raise ValueError("Every source needs a nonempty name, ats and identifier")
        if not isinstance(self.enabled, bool):
            raise ValueError(f"{self.name}: enabled must be a YAML boolean")
        if not isinstance(self.poll_interval_seconds, int) or self.poll_interval_seconds < 60:
            raise ValueError(f"{self.name}: poll_interval_seconds must be >= 60")
        if self.category not in {"industry", "research"}:
            raise ValueError(f"{self.name}: invalid category")
        if self.default_country and self.default_country != "DE":
            raise ValueError(f"{self.name}: only verified German-only sources may set default_country: DE")
        if not isinstance(self.options, dict):
            raise ValueError(f"{self.name}: options must be a mapping")
        if not isinstance(self.legacy_names, list) or not all(isinstance(n, str) and n for n in self.legacy_names):
            raise ValueError(f"{self.name}: legacy_names must be a list of names")
        identity = self.identifier.rstrip('/')
        if self.ats in {"unsupported", "unverified"} or identity == "TODO":
            identity = self.name.lower().replace(" ", "-")
        self.source_id = self.source_id or f"{self.ats}:{identity}"


def load_companies(path: Optional[Path] = None) -> list[CompanyConfig]:
    path = path or CONFIG_DIR / "companies.yaml"
    with open(path, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}

    companies = []
    seen = set()
    for entry in raw.get("companies", []):
        company = CompanyConfig(**entry)
        if company.source_id in seen:
            raise ValueError(f"Duplicate source_id: {company.source_id}")
        seen.add(company.source_id)
        companies.append(company)
    return companies


def load_keywords() -> dict:
    path = CONFIG_DIR / "keywords.yaml"
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
DB_PATH = os.getenv("JOB_RADAR_DB_PATH", str(DATA_DIR / "seen_jobs.sqlite3"))

# Shared ranking threshold, applied after independent eligibility gates.
# Lowering it never overrides Germany, role, seniority or robotics-work rules.
MIN_SCORE_TO_ALERT = int(os.getenv("JOB_RADAR_MIN_SCORE", "20"))
