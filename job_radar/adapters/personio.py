import re
import xml.etree.ElementTree as ET

from job_radar import http
from job_radar.adapters.base import JobAdapter, country_code, validate_jobs
from job_radar.config import CompanyConfig
from job_radar.http import SourceError
from job_radar.models import RawJob


class PersonioAdapter(JobAdapter):
    ats_name = "personio"

    def fetch_jobs(self, company: CompanyConfig) -> list[RawJob]:
        host = company.identifier if "." in company.identifier else f"{company.identifier}.jobs.personio.{'com' if company.region == 'com' else 'de'}"
        response = http.get(f"https://{host}/xml", params={"language": "en"})
        try:
            root = ET.fromstring(response.content)
        except ET.ParseError:
            raise SourceError("Personio returned invalid XML") from None
        if root.tag.rsplit("}", 1)[-1] != "workzag-jobs":
            raise SourceError("Personio XML root changed; expected workzag-jobs")
        jobs = []
        for position in root.findall("position"):
            identifier = (position.findtext("id") or "").strip()
            parts = []
            for section in position.iter("jobDescription"):
                name = (section.findtext("name") or "").strip()
                if re.search(r"about us|who we are|über uns|ueber uns|company description", name, re.I):
                    continue
                value = (section.findtext("value") or "").strip()
                if value:
                    parts.append(f"{name}\n{value}".strip())
            description = "\n".join(parts) or None
            locations = [(position.findtext("office") or "").strip()]
            locations += [(node.text or "").strip() for node in position.findall("./additionalOffices/office")]
            country = country_code(position.findtext("country"))
            jobs.append(RawJob(
                source=self.ats_name, company=company.name, external_id=identifier,
                title=(position.findtext("name") or "").strip(), location="; ".join(filter(None, locations)),
                url=f"https://{host}/job/{identifier}?language=en",
                department=(position.findtext("department") or "").strip() or None,
                description=description, responsibilities=description,
                countries=[country] if country else [], employment_type=position.findtext("employmentType"),
            ))
        return validate_jobs(jobs, company)
