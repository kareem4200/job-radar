import re
import xml.etree.ElementTree as ET

from job_radar import http
from job_radar.adapters.base import JobAdapter, validate_jobs
from job_radar.config import CompanyConfig
from job_radar.http import SourceError
from job_radar.models import RawJob


class TeamtailorAdapter(JobAdapter):
    ats_name = "teamtailor"

    def fetch_jobs(self, company: CompanyConfig) -> list[RawJob]:
        base = company.identifier.rstrip("/")
        if not base.startswith("http"):
            base = f"https://{base}"
        response = http.get(f"{base}/jobs.rss", params={"per_page": "200"})
        try:
            root = ET.fromstring(response.content)
        except ET.ParseError:
            raise SourceError("Teamtailor returned invalid RSS") from None
        if root.tag.rsplit("}", 1)[-1] not in {"rss", "RDF", "feed"}:
            raise SourceError("Teamtailor RSS root changed")
        items = [item for item in root.iter() if item.tag.rsplit("}", 1)[-1] == "item"]
        if len(items) >= 200:
            raise SourceError("Teamtailor reached 200-entry feed cap; completeness unverified")
        jobs = []
        for item in items:
            fields = {child.tag.rsplit("}", 1)[-1]: (child.text or "").strip() for child in item}
            link = fields.get("link", "")
            # Keep the legacy segment as ID so existing committed history is
            # adopted without re-alerting; requisition_id is slug independent.
            identifier = link.rstrip("/").split("/")[-1]
            match = re.search(r"/jobs/(\d+)(?:-|/|$)", link)
            jobs.append(RawJob(
                source=self.ats_name, company=company.name, external_id=identifier,
                title=fields.get("title", ""), location=fields.get("location", ""), url=link,
                updated_at=fields.get("pubDate") or None,
                description=fields.get("description") or None,
                requisition_id=match.group(1) if match else None,
            ))
        return validate_jobs(jobs, company)
