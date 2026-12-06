import re
import xml.etree.ElementTree as ET

from job_radar import http
from job_radar.adapters.base import JobAdapter, validate_jobs
from job_radar.config import CompanyConfig
from job_radar.http import SourceError
from job_radar.models import RawJob


def _local(tag):
    return tag.rsplit("}", 1)[-1]


class SuccessFactorsAdapter(JobAdapter):
    """Public career RSS, with an explicit verified HTML fallback option.

    /sitemal.xml is undocumented. A failure is an outage, not an empty board.
    Configure fallback_url only after verifying that its HTML listing is complete
    (or all jobs are present on one page); generic company HTML is insufficient.
    """
    ats_name = "successfactors"
    DEFAULT_HOST = "career4.successfactors.com"

    def fetch_jobs(self, company: CompanyConfig) -> list[RawJob]:
        if company.identifier.startswith("http"):
            try:
                return self._fetch_rss(company)
            except SourceError as exc:
                if exc.status_code not in {404, 410} or not company.options.get("fallback_url"):
                    raise
                return self._fetch_html_fallback(company)
        return self._fetch_legacy(company)

    @staticmethod
    def _xml(response):
        try:
            return ET.fromstring(response.content)
        except ET.ParseError:
            raise SourceError("SuccessFactors returned HTML or invalid XML") from None

    def _fetch_rss(self, company):
        response = http.get(f"{company.identifier.rstrip('/')}/sitemal.xml")
        root = self._xml(response)
        if _local(root.tag) not in {"rss", "RDF", "feed"}:
            raise SourceError("SuccessFactors RSS root changed")
        jobs = []
        for item in root.iter():
            if _local(item.tag) != "item":
                continue
            fields = {_local(child.tag): (child.text or "").strip() for child in item}
            link = fields.get("link", "")
            segments = link.rstrip("/").split("/")
            identifier = next((segment for segment in reversed(segments) if segment.isdigit()), link)
            jobs.append(RawJob(
                source=self.ats_name, company=company.name, external_id=identifier,
                title=fields.get("title", ""), location=fields.get("location", ""), url=link,
                updated_at=fields.get("date") or fields.get("pubDate") or None,
                department=fields.get("department") or None,
                description=fields.get("description") or None,
                employer=fields.get("company") or None,
                requisition_id=identifier if identifier.isdigit() else None,
            ))
        return validate_jobs(jobs, company)

    def _fetch_html_fallback(self, company):
        from dataclasses import replace
        from job_radar.adapters.html import HTMLAdapter, parse_page
        url = company.options["fallback_url"]
        response = http.get(url)
        page = parse_page(response)
        # Avoid silently baselining just the first 25 rows of a large board.
        if any(re.search(r"[?&](?:startrow|page|offset)=", href) for href, _ in page.links):
            raise SourceError("SuccessFactors HTML fallback is paginated; complete feed required")
        fallback = replace(company, identifier=url, options={
            **company.options,
            "job_link_pattern": company.options.get("fallback_job_pattern", r"/job/.+/\d+/?$"),
            "listing_marker": company.options.get("fallback_listing_marker", r"search|jobs|stellen"),
        })
        jobs = HTMLAdapter().fetch_jobs(fallback)
        for job in jobs:
            job.source = self.ats_name
            numeric = next((segment for segment in reversed(job.url.rstrip("/").split("/")) if segment.isdigit()), None)
            if numeric:
                job.external_id = numeric
                job.requisition_id = numeric
        return validate_jobs(jobs, company)

    def _fetch_legacy(self, company):
        response = http.get(f"https://{company.region or self.DEFAULT_HOST}/career", params={"company": company.identifier, "career_ns": "job_listing_summary", "resultType": "XML"})
        root = self._xml(response)
        if _local(root.tag).lower() not in {"jobs", "job", "joblist", "joblistings", "career"}:
            raise SourceError("SuccessFactors legacy XML root changed")
        jobs = []
        for item in root.iter():
            if _local(item.tag).lower() not in {"job", "jobs"}:
                continue
            fields = {_local(child.tag): (child.text or "").strip() for child in item}
            title = fields.get("jobTitle") or fields.get("title") or fields.get("jobReqTitle")
            if not title:
                continue
            identifier = fields.get("jobReqId") or fields.get("id") or fields.get("jobId") or fields.get("requisitionId") or ""
            jobs.append(RawJob(
                source=self.ats_name, company=company.name, external_id=identifier, title=title,
                location=fields.get("location") or fields.get("city") or fields.get("jobLocation") or "",
                url=fields.get("jobUrl") or fields.get("url") or fields.get("applyUrl") or "",
                description=fields.get("jobDescription") or fields.get("description") or None,
                updated_at=fields.get("postedDate") or fields.get("lastModified") or None,
                department=fields.get("department") or fields.get("businessUnit") or None,
            ))
        return validate_jobs(jobs, company)

    def fetch_description(self, company, job):
        if company.options.get("fallback_url") and job.description is None:
            from job_radar.adapters.html import HTMLAdapter
            return HTMLAdapter().fetch_description(company, job)
        return None
