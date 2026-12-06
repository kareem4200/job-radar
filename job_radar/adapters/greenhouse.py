from job_radar import http
from job_radar.adapters.base import JobAdapter, countries_in, list_field, validate_jobs
from job_radar.config import CompanyConfig
from job_radar.models import RawJob


class GreenhouseAdapter(JobAdapter):
    """EU boards use the same public API host as other boards."""
    ats_name = "greenhouse"
    BASE_URL = "https://boards-api.greenhouse.io/v1/boards/{token}/jobs"

    def fetch_jobs(self, company: CompanyConfig) -> list[RawJob]:
        data = http.json_data(http.get(self.BASE_URL.format(token=company.identifier), params={"content": "true"}))
        jobs = []
        for item in list_field(data, "jobs"):
            jobs.append(RawJob(
                source=self.ats_name, company=company.name, external_id=str(item.get("id") or ""),
                title=item.get("title") or "", location=(item.get("location") or {}).get("name") or "",
                url=item.get("absolute_url") or "", updated_at=item.get("updated_at"),
                department=", ".join(d.get("name", "") for d in item.get("departments") or []) or None,
                description=item.get("content"), countries=countries_in(item),
                requisition_id=str(item.get("requisition_id")) if item.get("requisition_id") else None,
            ))
        return validate_jobs(jobs, company)
