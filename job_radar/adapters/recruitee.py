from job_radar import http
from job_radar.adapters.base import JobAdapter, countries_in, list_field, validate_jobs
from job_radar.config import CompanyConfig
from job_radar.models import RawJob


class RecruiteeAdapter(JobAdapter):
    """Public offers endpoint on the employer's verified careers domain."""
    ats_name = "recruitee"

    def fetch_jobs(self, company: CompanyConfig) -> list[RawJob]:
        base = company.identifier.rstrip("/")
        data = http.json_data(http.get(f"{base}/api/offers/"))
        jobs = []
        for item in list_field(data, "offers"):
            if item.get("status") and item["status"] != "published":
                continue
            locations = item.get("locations") or []
            labels = [location.get("name") or location.get("city") or "" for location in locations]
            description = "\n".join(filter(None, [item.get("description"), item.get("requirements")]))
            jobs.append(RawJob(
                source=self.ats_name, company=company.name, external_id=str(item.get("id") or ""),
                title=item.get("title") or "", location="; ".join(filter(None, labels)) or item.get("location") or "",
                url=item.get("careers_url") or item.get("careers_apply_url") or "",
                description=description or None, responsibilities=item.get("description"),
                countries=countries_in(locations) or countries_in({"country": item.get("country_code") or item.get("country")}),
                updated_at=item.get("published_at") or item.get("updated_at"), department=item.get("department"),
                employer=item.get("company_name"), deadline=item.get("close_at"), employment_type=item.get("employment_type_code"),
            ))
        return validate_jobs(jobs, company)
