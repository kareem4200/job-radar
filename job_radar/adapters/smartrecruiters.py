import time

from job_radar import http
from job_radar.adapters.base import JobAdapter, countries_in, list_field, validate_jobs
from job_radar.config import CompanyConfig
from job_radar.http import SourceError
from job_radar.models import RawJob


class SmartRecruitersAdapter(JobAdapter):
    ats_name = "smartrecruiters"
    BASE_URL = "https://api.smartrecruiters.com/v1/companies/{cid}/postings"
    PAGE_SIZE = 100
    MAX_PAGES = 100

    def fetch_jobs(self, company: CompanyConfig) -> list[RawJob]:
        url = self.BASE_URL.format(cid=company.identifier)
        jobs = []
        expected_total = None
        for page in range(self.MAX_PAGES):
            params = {"limit": self.PAGE_SIZE, "offset": page * self.PAGE_SIZE}
            if company.region:
                params["country"] = company.region
            data = http.json_data(http.get(url, params=params))
            content = list_field(data, "content")
            if page == 0 and isinstance(data.get("totalFound"), int):
                expected_total = data["totalFound"]
            for item in content:
                loc = item.get("location") or {}
                company_info = item.get("company") or {}
                jobs.append(RawJob(
                    source=self.ats_name, company=company.name, external_id=str(item.get("id") or ""),
                    title=item.get("name") or "", location=", ".join(str(loc.get(key)) for key in ("city", "region", "country") if loc.get(key)),
                    url=item.get("applyUrl") or f"https://careers.smartrecruiters.com/{company.identifier}/{item.get('id')}",
                    updated_at=item.get("releasedDate") or item.get("createdOn"),
                    department=(item.get("department") or {}).get("label") or (item.get("function") or {}).get("label"),
                    countries=countries_in(loc), employer=company_info.get("name"),
                    requisition_id=str(item.get("refNumber")) if item.get("refNumber") else None,
                ))
            if len(content) < self.PAGE_SIZE:
                if expected_total is not None and len(jobs) < expected_total:
                    raise SourceError(f"SmartRecruiters listing ended early: expected {expected_total}, received {len(jobs)}")
                return validate_jobs(jobs, company)
            if expected_total is not None and len(jobs) >= expected_total:
                return validate_jobs(jobs, company)
            time.sleep(0.15)
        raise SourceError("SmartRecruiters pagination cap reached; refusing an incomplete board")

    def fetch_description(self, company: CompanyConfig, job: RawJob) -> str | None:
        data = http.json_data(http.get(f"{self.BASE_URL.format(cid=company.identifier)}/{job.external_id}"))
        if not isinstance(data, dict) or "jobAd" not in data:
            raise SourceError("SmartRecruiters detail schema changed")
        sections = (data.get("jobAd") or {}).get("sections") or {}
        # Company introduction is not evidence that the actual role is robotic.
        text = "\n".join(block.get("text") or "" for key in ("jobDescription", "qualifications", "additionalInformation") if isinstance(block := sections.get(key), dict)).strip()
        job.responsibilities = (sections.get("jobDescription") or {}).get("text") or None
        job.employer = (data.get("company") or {}).get("name") or job.employer
        job.countries = countries_in(data.get("location")) or job.countries
        job.requisition_id = str(data.get("refNumber")) if data.get("refNumber") else job.requisition_id
        return text or None
