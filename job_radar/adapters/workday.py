import time
from urllib.parse import urlsplit

from job_radar import http
from job_radar.adapters.base import JobAdapter, countries_in, list_field, validate_jobs
from job_radar.config import CompanyConfig
from job_radar.http import SourceError
from job_radar.models import RawJob


class WorkdayAdapter(JobAdapter):
    """Undocumented CXS API, with country facets discovered from the response.

    No country UUID is assumed. The country facet is tenant-specific. A board
    without that facet is fully paginated or reported incomplete, never silently
    truncated. Large sources should be polled less often through source config.
    """
    ats_name = "workday"
    PAGE_SIZE = 20
    MAX_PAGES = 150

    @staticmethod
    def _parts(company):
        parts = company.identifier.split("/")
        if len(parts) != 3 or not all(parts):
            raise SourceError("Workday identifier must be tenant/wd/site")
        tenant, wd, site = parts
        base = f"https://{tenant}.{wd}.myworkdayjobs.com"
        return tenant, site, base

    @staticmethod
    def _german_facet(data):
        pending = list(data.get("facets") or [])
        while pending:
            facet = pending.pop(0)
            pending.extend(value for value in facet.get("values") or [] if isinstance(value, dict) and value.get("values"))
            parameter = facet.get("facetParameter")
            if "country" not in str(parameter).lower() and str(facet.get("descriptor", "")).casefold() not in {"country", "land", "country/region"}:
                continue
            values = facet.get("values") or []
            for value in values:
                if str(value.get("descriptor", "")).strip().casefold() in {"germany", "deutschland"} and value.get("id") and parameter:
                    return {parameter: [value["id"]]}
        return {}

    def fetch_jobs(self, company: CompanyConfig) -> list[RawJob]:
        tenant, site, base = self._parts(company)
        url = f"{base}/wday/cxs/{tenant}/{site}/jobs"
        facets = company.options.get("applied_facets") or {}
        if not isinstance(facets, dict):
            raise SourceError("Workday applied_facets must be a mapping")
        def page_at(offset):
            return http.json_data(http.post(url, json={"appliedFacets": facets, "limit": self.PAGE_SIZE, "offset": offset, "searchText": company.options.get("search_text", "")}, headers={"Accept": "application/json"}))
        data = page_at(0)
        list_field(data, "jobPostings")
        german_filter = False
        expected_total = data.get("total") if isinstance(data.get("total"), int) else None
        if not facets and company.options.get("country_filter", True):
            discovered = self._german_facet(data)
            if discovered:
                pending = list(data.get("facets") or [])
                facet_count = None
                selected_ids = {value for values in discovered.values() for value in values}
                while pending:
                    node = pending.pop(0)
                    pending.extend(value for value in node.get("values") or [] if isinstance(value, dict))
                    if node.get("id") in selected_ids and isinstance(node.get("count"), int):
                        facet_count = node["count"]
                facets = discovered
                german_filter = True
                time.sleep(0.25)
                data = page_at(0)
                expected_total = max(value for value in (facet_count, data.get("total")) if isinstance(value, int)) if any(isinstance(value, int) for value in (facet_count, data.get("total"))) else None
        jobs = []
        max_pages = int(company.options.get("max_pages", self.MAX_PAGES))
        if not 1 <= max_pages <= self.MAX_PAGES:
            raise SourceError("Workday max_pages must be between 1 and 150")
        for page in range(max_pages):
            postings = list_field(data, "jobPostings")
            for item in postings:
                path = item.get("externalPath") or ""
                req = (item.get("bulletFields") or [None])[0]
                jobs.append(RawJob(
                    source=self.ats_name, company=company.name, external_id=str(req or path),
                    title=item.get("title") or "", location=item.get("locationsText") or "",
                    url=f"{base}/{site}{path}" if path else "",
                    updated_at=item.get("postedOn"), requisition_id=str(req) if req else None,
                    countries=countries_in(item) or (["DE"] if german_filter else []),
                ))
            if len(postings) < self.PAGE_SIZE:
                if expected_total is not None and len(jobs) < expected_total:
                    raise SourceError(f"Workday listing ended early: expected {expected_total}, received {len(jobs)}")
                return validate_jobs(jobs, company)
            if expected_total is not None and len(jobs) >= expected_total:
                return validate_jobs(jobs, company)
            if page + 1 < max_pages:
                time.sleep(float(company.options.get("page_delay", 0.3)))
                data = page_at((page + 1) * self.PAGE_SIZE)
        raise SourceError("Workday pagination cap reached; refusing an incomplete board")

    def fetch_description(self, company: CompanyConfig, job: RawJob) -> str | None:
        tenant, site, base = self._parts(company)
        prefix = f"{base}/{site}"
        if not job.url.startswith(prefix):
            raise SourceError("Workday detail URL does not belong to configured board")
        data = http.json_data(http.get(f"{base}/wday/cxs/{tenant}/{site}{job.url[len(prefix):]}", headers={"Accept": "application/json"}))
        info = data.get("jobPostingInfo") if isinstance(data, dict) else None
        if not isinstance(info, dict):
            raise SourceError("Workday detail schema changed")
        locations = []
        for value in [info.get("location"), info.get("jobLocation"), *(info.get("additionalLocations") or [])]:
            if isinstance(value, str) and value:
                locations.append(value)
            elif isinstance(value, dict):
                text = value.get("descriptor") or value.get("location") or value.get("name")
                if text:
                    locations.append(str(text))
        if locations:
            job.location = "; ".join(dict.fromkeys(locations))
        job.countries = countries_in(info) or job.countries
        employer = info.get("company") or info.get("companyName")
        if isinstance(employer, dict):
            employer = employer.get("descriptor") or employer.get("name")
        if isinstance(employer, str):
            job.employer = employer
        job.requisition_id = info.get("jobReqId") or job.requisition_id
        job.employment_type = info.get("timeType") or info.get("workerType")
        job.responsibilities = info.get("jobDescription")
        return info.get("jobDescription") or None
