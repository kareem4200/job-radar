"""Conservative public HTML/JSON-LD reader with explicit source contracts.

A successful HTTP request is not an empty job board. Sources without a known
JobPosting shape, verified link pattern, or explicit empty marker fail closed.
Standing calls are labelled opportunities, never guaranteed funded contracts.
"""
from datetime import datetime, time as datetime_time, timezone
import hashlib
from io import BytesIO
from html.parser import HTMLParser
import json
import re
from urllib.parse import urldefrag, urljoin, urlsplit

from job_radar import http
from job_radar.adapters.base import JobAdapter, countries_in, validate_jobs
from job_radar.config import CompanyConfig
from job_radar.http import SourceError
from job_radar.models import RawJob


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.links = []
        self.headings = []
        self.heading_elements = []
        self._elements = []
        self.json_ld = []
        self._ignored = 0
        self._ignored_tags = []
        self._anchor = None
        self._heading = None
        self._script = None
        self._script_parts = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        ancestors = {name for _, attributes in self._elements for name in attributes.get("class", "").split()}
        if tag not in {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}:
            self._elements.append((tag, attrs))
        if tag == "script":
            self._script = attrs.get("type", "").lower()
            self._script_parts = []
        if tag in {"script", "style", "nav", "footer", "aside", "noscript", "form"}:
            self._ignored_tags.append(tag)
            self._ignored += 1
        if self._ignored:
            return
        if self._heading is not None and tag == self._heading[0]:
            self._heading[3] += 1
        if tag == "a":
            self._anchor = [attrs.get("href", ""), []]
        semantic_heading = tag if re.fullmatch(r"h[1-6]", tag) else next((name for name in attrs.get("class", "").split() if re.fullmatch(r"h[1-6]", name)), None)
        if semantic_heading and self._heading is None:
            self._heading = [tag, [], semantic_heading, 1, attrs, ancestors]
        if tag in {"p", "li", "br", "div", "section", "h1", "h2", "h3", "h4", "tr"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        for index in range(len(self._elements) - 1, -1, -1):
            if self._elements[index][0] == tag:
                del self._elements[index:]
                break
        if tag == "script" and self._script == "application/ld+json":
            self.json_ld.append("".join(self._script_parts))
        if tag == "script":
            self._script = None
            self._script_parts = []
        if self._ignored_tags and tag == self._ignored_tags[-1]:
            self._ignored_tags.pop()
            self._ignored -= 1
            return
        if self._ignored:
            return
        if tag == "a" and self._anchor is not None:
            href, text = self._anchor
            self.links.append((href, " ".join("".join(text).split())))
            self._anchor = None
        if self._heading is not None and tag == self._heading[0]:
            self._heading[3] -= 1
            if self._heading[3] == 0:
                title = " ".join("".join(self._heading[1]).split())
                self.headings.append((self._heading[2], title))
                self.heading_elements.append({"tag": self._heading[0], "semantic_tag": self._heading[2], "classes": self._heading[4].get("class", "").split(), "ancestor_classes": self._heading[5], "text": title})
                self._heading = None
        if tag in {"p", "li", "div", "section", "h1", "h2", "h3", "h4", "tr"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._script == "application/ld+json":
            self._script_parts.append(data)
        if self._ignored:
            return
        self.parts.append(data)
        if self._anchor is not None:
            self._anchor[1].append(data)
        if self._heading is not None:
            self._heading[1].append(data)

    @property
    def text(self):
        return "\n".join(" ".join(line.split()) for line in "".join(self.parts).splitlines() if line.strip())


def parse_page(response):
    parser = PageParser()
    declared = re.search(r"charset=[\"\']?([\w-]+)", response.headers.get("Content-Type", ""), re.I)
    if declared is None:
        declared = re.search(r"charset=[\"\']?([\w-]+)", response.content[:4096].decode("ascii", errors="ignore"), re.I)
    encoding = declared.group(1) if declared else "utf-8"
    try:
        content = response.content.decode(encoding, errors="replace")
    except LookupError:
        content = response.content.decode("utf-8", errors="replace")
    parser.feed(content)
    return parser


def job_postings(value):
    if isinstance(value, dict):
        types = value.get("@type", [])
        if isinstance(types, str):
            types = [types]
        if any(str(kind).rsplit("/", 1)[-1] == "JobPosting" for kind in types):
            yield value
        else:
            for child in value.values():
                if isinstance(child, (dict, list)):
                    yield from job_postings(child)
    elif isinstance(value, list):
        for child in value:
            yield from job_postings(child)


def _address_text(value):
    if isinstance(value, list):
        return "; ".join(filter(None, (_address_text(item) for item in value)))
    if isinstance(value, str):
        return value
    if not isinstance(value, dict):
        return ""
    address = value.get("address", value)
    if isinstance(address, str):
        return address
    if not isinstance(address, dict):
        return value.get("name", "")
    return ", ".join(str(address[key]) for key in ("addressLocality", "addressRegion", "addressCountry") if isinstance(address.get(key), str) and address[key]) or str(value.get("name") or "")


def _is_expired(value):
    if not value:
        return False
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(value)):
            deadline = datetime.combine(datetime.fromisoformat(str(value)).date(), datetime_time.max, tzinfo=timezone.utc)
        else:
            deadline = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=timezone.utc)
        return deadline < datetime.now(timezone.utc)
    except ValueError:
        return False


class HTMLAdapter(JobAdapter):
    ats_name = "html"

    def _json_jobs(self, page, company, base):
        result = []
        found = False
        for block in page.json_ld:
            try:
                value = json.loads(block)
            except (ValueError, TypeError):
                raise SourceError("Invalid JobPosting JSON-LD") from None
            for item in job_postings(value):
                found = True
                if _is_expired(item.get("validThrough")):
                    continue
                url = urljoin(base, item.get("url") or base)
                identifier = item.get("identifier")
                if isinstance(identifier, dict):
                    identifier = identifier.get("value") or identifier.get("@id")
                locations = item.get("jobLocation") or []
                remote_regions = item.get("applicantLocationRequirements") or []
                countries = countries_in(locations) + [code for code in countries_in(remote_regions) if code not in countries_in(locations)]
                location = _address_text(locations)
                if item.get("jobLocationType") == "TELECOMMUTE":
                    location = f"Remote; {location or _address_text(remote_regions)}".strip("; ")
                organization = item.get("hiringOrganization") or {}
                salary = item.get("baseSalary")
                result.append(RawJob(
                    source=self.ats_name, company=company.name, external_id=str(identifier or urldefrag(url)[0]),
                    title=str(item.get("title") or ""), location=location,
                    url=url, description=item.get("description"), responsibilities=item.get("responsibilities"),
                    updated_at=item.get("datePosted"), countries=countries,
                    requisition_id=str(identifier) if identifier else None,
                    employer=organization.get("name") if isinstance(organization, dict) else str(organization),
                    deadline=item.get("validThrough"), employment_type=str(item.get("employmentType") or "") or None,
                    funding=json.dumps(salary, ensure_ascii=False) if salary else None,
                ))
        return found, result

    def fetch_jobs(self, company: CompanyConfig) -> list[RawJob]:
        response = http.get(company.identifier)
        page = parse_page(response)
        found, jobs = self._json_jobs(page, company, response.url)
        if found:
            return validate_jobs(jobs, company)
        options = company.options
        text = page.text
        if options.get("listing_marker") and not re.search(options["listing_marker"], text, re.I):
            raise SourceError("HTML listing marker missing; page may have changed")
        is_empty = bool(options.get("empty_marker") and re.search(options["empty_marker"], text, re.I))
        if options.get("mode") == "standing":
            if is_empty:
                return []
            if not options.get("active_pattern") or not options.get("title"):
                raise SourceError("Standing source requires title and active_pattern")
            if options.get("closed_pattern") and re.search(options["closed_pattern"], text, re.I):
                return []
            if not re.search(options["active_pattern"], text, re.I):
                raise SourceError("Standing opportunity marker missing")
            country = options.get("country") or company.default_country
            description = text
            if options.get("description_pattern"):
                match = re.search(options["description_pattern"], text, re.I | re.S)
                if not match:
                    raise SourceError("Opportunity description marker missing")
                description = match.group(1) if match.lastindex else match.group(0)
            call_id = str(options.get("job_id") or urldefrag(response.url)[0])
            if company.category == "research":
                call_id += ":" + hashlib.sha256(" ".join(description.split()).encode()).hexdigest()[:16]
            jobs = [RawJob(
                source=self.ats_name, company=company.name,
                external_id=call_id,
                title=options["title"], location=options.get("location") or "",
                url=response.url, description=description, responsibilities=description,
                countries=[country] if country else [],
                employment_type=options.get("employment_type") or ("Research recruitment / standing call" if company.category == "research" else None), funding=options.get("funding"), deadline=options.get("deadline"),
            )]
            return validate_jobs(jobs, company)
        pattern = options.get("job_link_pattern")
        if not pattern:
            if is_empty:
                return []
            raise SourceError("No JobPosting data or verified HTML extraction contract")
        allowed_hosts = set(options.get("allowed_hosts") or [urlsplit(response.url).hostname])
        links = {}
        for href, title in page.links:
            link = urldefrag(urljoin(response.url, href))[0]
            if urlsplit(link).hostname not in allowed_hosts or not re.search(pattern, link):
                continue
            if not title:
                continue
            if link not in links or len(title) > len(links[link]):
                links[link] = title
        if not links:
            if is_empty:
                return []
            raise SourceError("No matching job links or verified empty marker")
        jobs = [RawJob(
            source=self.ats_name, company=company.name, external_id=link,
            title=title, location=options.get("location") or "", url=link,
            countries=[options["country"]] if options.get("country") else [],
        ) for link, title in links.items()]
        return validate_jobs(jobs, company)

    def _pdf_description(self, company, job):
        response = http.get(job.url)
        if not response.content.lstrip().startswith(b"%PDF-"):
            raise SourceError("PDF detail URL returned a non-PDF response")
        try:
            from pypdf import PdfReader
        except ImportError:
            raise SourceError("PDF source requires the pypdf runtime dependency") from None
        try:
            reader = PdfReader(BytesIO(response.content), strict=False)
            if reader.is_encrypted and not reader.decrypt(""):
                raise SourceError("Job PDF is encrypted; manual review required")
            if len(reader.pages) > 50:
                raise SourceError("Job PDF exceeds the 50-page extraction limit")
            parts = []
            size = 0
            for page in reader.pages:
                text = page.extract_text() or ""
                size += len(text)
                if size > 2_000_000:
                    raise SourceError("Job PDF exceeds the text extraction limit")
                parts.append(text)
            text = "\n".join(parts).strip()
        except SourceError:
            raise
        except Exception:
            raise SourceError("Job PDF could not be parsed; manual review required") from None
        if len(re.sub(r"\s+", "", text)) < 40:
            raise SourceError("Job PDF has no usable text; OCR or manual review required")
        if company.options.get("detail_title_pattern"):
            match = re.search(company.options["detail_title_pattern"], text, re.I | re.M)
            if not match:
                raise SourceError("PDF role title marker missing")
            job.title = (match.group(1) if match.lastindex else match.group(0)).strip()
        elif re.fullmatch(r"(?:download|pdf|stellenanzeige|job description|mehr erfahren)(?:\s*\(?pdf\)?)?", job.title.strip(), re.I):
            headings = [line.strip() for line in text.splitlines() if re.search(r"engineer|entwickl|doktorand|doctoral|ph\.?d|wissenschaft", line, re.I)]
            if not headings:
                raise SourceError("PDF listing has no usable role title")
            job.title = headings[0]
        if company.options.get("detail_closed_pattern") and re.search(company.options["detail_closed_pattern"], text, re.I):
            raise SourceError("PDF role is marked closed or unavailable")
        location = re.search(r"(?:^|\n)\s*(?:location|standort|arbeitsort)\s*:\s*([^\n]+)", text, re.I)
        if location:
            job.location = location.group(1).strip()
        job.responsibilities = text
        return text

    def fetch_description(self, company: CompanyConfig, job: RawJob) -> str | None:
        # Standing calls are fully extracted and validated by fetch_jobs().
        # They have a configured descriptive title, not a separate role heading.
        if company.options.get("mode") == "standing":
            if not job.description:
                raise SourceError("Standing call has no validated listing description")
            return job.description
        if urlsplit(job.url).path.lower().endswith(".pdf"):
            return self._pdf_description(company, job)
        response = http.get(job.url)
        page = parse_page(response)
        found, records = self._json_jobs(page, company, response.url)
        if found:
            exact = [record for record in records if record.external_id == job.external_id or urldefrag(record.url)[0] == urldefrag(job.url)[0]]
            record = exact[0] if exact else records[0] if len(records) == 1 else None
            if record is None:
                raise SourceError("Job detail no longer contains a unique active posting")
            for field in ("title", "location", "countries", "requisition_id", "employer", "deadline", "employment_type", "funding", "responsibilities"):
                value = getattr(record, field)
                if value:
                    setattr(job, field, value)
            return record.description
        if re.search(company.options.get("detail_closed_pattern", r"this (?:job|position) (?:is|has been) (?:closed|filled)|position is no longer available"), page.text, re.I):
            raise SourceError("Job detail is closed or unavailable")
        generic_heading = re.compile(r"^(?:careers?|jobs?|stellen(?:angebote)?|open positions|vacancies|karriere)$", re.I)
        candidate = " ".join(job.title.casefold().split())
        pattern = company.options.get("detail_title_pattern")
        if pattern:
            match = re.search(pattern, page.text, re.I | re.M)
            if not match:
                raise SourceError("HTML role title marker missing")
            headings = [(match.group(1) if match.lastindex else match.group(0)).strip()]
        elif any(company.options.get(key) for key in ("detail_title_class", "detail_title_container_class", "detail_title_tag")):
            elements = page.heading_elements
            if company.options.get("detail_title_class"):
                elements = [element for element in elements if company.options["detail_title_class"] in element["classes"]]
            if company.options.get("detail_title_container_class"):
                elements = [element for element in elements if company.options["detail_title_container_class"] in element["ancestor_classes"]]
            if company.options.get("detail_title_tag"):
                elements = [element for element in elements if element["tag"] == company.options["detail_title_tag"]]
            headings = list(dict.fromkeys(element["text"] for element in elements if element["text"] and not generic_heading.fullmatch(element["text"])))
            if len(headings) != 1:
                raise SourceError("HTML title structure did not identify one unique role")
        else:
            # Never trust the first h1: newsletter/contact modals frequently
            # precede the actual vacancy. Require agreement with the listing.
            headings = [text for tag, text in page.headings
                        if tag in {"h1", "h2", "h3"} and text and candidate
                        and (candidate in " ".join(text.casefold().split())
                             or " ".join(text.casefold().split()) in candidate)
                        and not generic_heading.fullmatch(text)]
        if not headings or not page.text.strip():
            raise SourceError("HTML job detail has no role title agreeing with its listing")
        job.title = headings[0]
        text = page.text
        position = text.find(job.title)
        if position >= 0:
            text = text[position:]
        job.responsibilities = text
        return text
