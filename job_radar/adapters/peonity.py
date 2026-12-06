from urllib.parse import quote, urlencode

from job_radar import http
from job_radar.adapters.base import JobAdapter, countries_in, list_field, validate_jobs
from job_radar.config import CompanyConfig
from job_radar.http import SourceError
from job_radar.models import RawJob


class PeonityAdapter(JobAdapter):
    """Public jobboard API verified from the employer's careers widget."""
    ats_name = "peonity"

    @staticmethod
    def _api(company):
        board = company.options.get("board")
        if not board or not company.careers_url:
            raise SourceError("Peonity requires verified board and official careers_url")
        return f"{company.identifier.rstrip('/')}/api/v1/public/jobboards/{quote(str(board), safe='')}/jobs"

    def fetch_jobs(self, company: CompanyConfig) -> list[RawJob]:
        data = http.json_data(http.get(self._api(company)))
        if not isinstance(data, dict) or data.get("success") is not True:
            raise SourceError("Peonity did not confirm a successful listing")
        records = list_field(data, "data")
        total = (data.get("meta") or {}).get("total")
        if isinstance(total, int) and total > len(records):
            raise SourceError("Peonity listing truncated; pagination must be verified")
        jobs = []
        for item in records:
            slug = item.get("slug") or ""
            separator = "&" if "?" in company.careers_url else "?"
            locations = item.get("location_names")
            if isinstance(locations, list):
                location = "; ".join(str(value) for value in locations)
            else:
                location = item.get("location_name") or ""
            jobs.append(RawJob(
                source=self.ats_name, company=company.name, external_id=slug,
                title=item.get("public_title") or item.get("title") or "", location=location,
                url=f"{company.careers_url}{separator}{urlencode({'job': slug})}",
                updated_at=item.get("publish_date"), department=item.get("category"),
                countries=countries_in(item.get("locations")),
            ))
        return validate_jobs(jobs, company)

    def fetch_description(self, company, job):
        data = http.json_data(http.get(f"{self._api(company)}/{quote(job.external_id, safe='')}"))
        if not isinstance(data, dict) or data.get("success") is not True or not isinstance(data.get("data"), dict):
            raise SourceError("Peonity detail schema changed")
        item = data["data"]
        job.countries = countries_in(item.get("locations")) or job.countries
        locations = item.get("locations") or []
        if locations:
            job.location = "; ".join(", ".join(str(value[key]) for key in ("city", "country") if value.get(key)) for value in locations)
        job.responsibilities = item.get("description")
        return item.get("description") or None
