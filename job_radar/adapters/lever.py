from job_radar import http
from job_radar.adapters.base import JobAdapter, countries_in, validate_jobs
from job_radar.config import CompanyConfig
from job_radar.http import SourceError
from job_radar.models import RawJob


class LeverAdapter(JobAdapter):
    ats_name = "lever"

    def fetch_jobs(self, company: CompanyConfig) -> list[RawJob]:
        host = "api.eu.lever.co" if company.region == "eu" else "api.lever.co"
        data = http.json_data(http.get(f"https://{host}/v0/postings/{company.identifier}", params={"mode": "json"}))
        if not isinstance(data, list):
            raise SourceError("Lever listing must be a JSON array")
        jobs = []
        for item in data:
            categories = item.get("categories") or {}
            locations = categories.get("allLocations") or [categories.get("location", "")]
            if isinstance(locations, str):
                locations = [locations]
            sections = "\n".join(f"{section.get('text', '')} {section.get('content', '')}" for section in item.get("lists") or [])
            description = "\n".join(filter(None, [item.get("descriptionPlain") or item.get("description"), sections]))
            jobs.append(RawJob(
                source=self.ats_name, company=company.name, external_id=str(item.get("id") or ""),
                title=item.get("text") or "", location="; ".join(filter(None, locations)),
                url=item.get("hostedUrl") or item.get("applyUrl") or "",
                department=categories.get("team") or categories.get("department"),
                description=description or None, responsibilities=sections or None,
                countries=countries_in(item), employment_type=categories.get("commitment"),
            ))
        return validate_jobs(jobs, company)
