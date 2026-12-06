from job_radar import http
from job_radar.adapters.base import JobAdapter, countries_in, list_field, validate_jobs
from job_radar.config import CompanyConfig
from job_radar.models import RawJob


class AshbyAdapter(JobAdapter):
    ats_name = "ashby"
    BASE_URL = "https://api.ashbyhq.com/posting-api/job-board/{name}"

    def fetch_jobs(self, company: CompanyConfig) -> list[RawJob]:
        data = http.json_data(http.get(self.BASE_URL.format(name=company.identifier)))
        jobs = []
        for item in list_field(data, "jobs"):
            if item.get("isListed") is False:
                continue
            locations = [item.get("location", "")]
            for extra in item.get("secondaryLocations") or []:
                location = extra.get("location") or extra.get("name") or ""
                if location and location not in locations:
                    locations.append(location)
            jobs.append(RawJob(
                source=self.ats_name, company=company.name, external_id=str(item.get("id") or ""),
                title=item.get("title") or "", location="; ".join(filter(None, locations)),
                url=item.get("jobUrl") or item.get("applyUrl") or "",
                updated_at=item.get("publishedAt"), department=item.get("department") or item.get("team"),
                description=item.get("descriptionPlain") or item.get("descriptionHtml"),
                countries=countries_in(item), employment_type=item.get("employmentType"),
            ))
        return validate_jobs(jobs, company)
