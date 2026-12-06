"""Verified nationwide academic portals, with complete advertised pagination."""
from datetime import datetime
from html.parser import HTMLParser
import re
import time
import hashlib
from urllib.parse import urljoin, urlsplit, urlunsplit

from job_radar import http
from job_radar.adapters.base import JobAdapter, validate_jobs
from job_radar.adapters.html import HTMLAdapter, parse_page
from job_radar.http import SourceError
from job_radar.models import RawJob


class Links(HTMLParser):
    """Include pagination nav, deliberately excluded by the role-text parser."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self.current = None
        self.meta = {}
        self.job_ids = set()
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'a': self.current = [attrs, []]
        if tag == 'meta': self.meta[attrs.get('name') or attrs.get('property')] = attrs.get('content', '')
        if attrs.get('data-job-id'): self.job_ids.add(attrs['data-job-id'])
    def handle_data(self, data):
        if self.current is not None: self.current[1].append(data)
    def handle_endtag(self, tag):
        if tag == 'a' and self.current is not None:
            attrs, text = self.current
            self.links.append((attrs, ' '.join(''.join(text).split())))
            self.current = None


class AcademicAdapter(JobAdapter):
    ats_name = 'academic'

    def fetch_jobs(self, company):
        provider = company.options.get('provider')
        if provider not in {'academics', 'daad'}:
            raise SourceError('Unknown academic portal provider')
        pattern = r'/jobs/[^/?]+-\d+$' if provider == 'academics' else r'/phd-germany/detail/'
        url = company.identifier
        visited = set()
        jobs = {}
        for _ in range(100):
            if url in visited: raise SourceError('Academic pagination cycle')
            visited.add(url)
            response = http.get(url)
            page = parse_page(response)
            raw = Links(); raw.feed(response.text)
            page_jobs = {}
            for attrs, text in raw.links:
                href = urljoin(response.url, attrs.get('href', ''))
                if urlsplit(href).hostname != urlsplit(company.identifier).hostname or not re.search(pattern, href):
                    continue
                if not text: continue
                parts = urlsplit(href)
                # Offsets are navigation context, not vacancy identity.
                # DAAD's server requires offset context as well as phd-id to
                # resolve the advertised detail. Neither is used as our ID.
                identity_query = parts.query if provider == 'daad' else ''
                canonical = urlunsplit((parts.scheme, parts.netloc, parts.path, identity_query, ''))
                match = re.search(r'(\d+)/?$', parts.path)
                if not match: raise SourceError('Academic vacancy has no stable identifier')
                identifier = match.group(1)
                title = re.sub(r'^More\s*More about\s*', '', text).strip()
                if len(title) > len(page_jobs.get(identifier, ('', ''))[0]):
                    page_jobs[identifier] = (title, canonical)
            if not page_jobs:
                raise SourceError('Academic listing has no verified vacancies; schema/empty state requires review')
            if not (page_jobs.keys() - jobs.keys()):
                raise SourceError('Academic pagination made no progress; source may ignore page parameter')
            for identifier, (title, link) in page_jobs.items():
                jobs[identifier] = RawJob(self.ats_name, company.name, identifier, title, '', link,
                                         source_id=company.source_id,
                                         listing_signature=hashlib.sha256(title.encode()).hexdigest())
            next_urls = set()
            for attrs, text in raw.links:
                label = ' '.join((attrs.get('rel',''), attrs.get('class',''), attrs.get('aria-label',''), text)).lower()
                if any(marker in label for marker in ('next', 'nächste', 'naechste')) and attrs.get('href'):
                    target = urljoin(response.url, attrs['href'])
                    if urlsplit(target).hostname == urlsplit(company.identifier).hostname and urlsplit(target).path == urlsplit(company.identifier).path:
                        next_urls.add(target)
            if len(next_urls) > 1: raise SourceError('Ambiguous academic next-page links')
            if not next_urls: return validate_jobs(list(jobs.values()), company)
            url = next_urls.pop()
            time.sleep(.25)
        raise SourceError('Academic pagination cap reached')

    def fetch_description(self, company, job):
        response = http.get(job.url)
        page = parse_page(response)
        found, records = HTMLAdapter()._json_jobs(page, company, response.url)
        if found:
            if len(records) != 1: raise SourceError('Academic detail has no unique active JobPosting')
            record = records[0]
            for field in ('title','location','countries','employer','deadline','employment_type','funding','responsibilities'):
                value = getattr(record, field)
                if value: setattr(job, field, value)
            return record.description
        if company.options.get('provider') == 'academics':
            raw = Links(); raw.feed(response.text)
            if job.external_id not in raw.job_ids:
                raise SourceError('academics detail identity marker missing or mismatched')
            meta = re.fullmatch(r'(.*?) bietet Stelle als (.*?) (?:in (.*?)|an verschiedenen Orten) - jetzt bewerben!', raw.meta.get('description', ''))
            if not meta:
                raise SourceError('academics detail has neither JobPosting nor verified employer/role/location metadata')
            job.employer, job.title, job.location = meta.groups()
            job.location = job.location or 'Multiple locations (see advert)'
            job.updated_at = raw.meta.get('date')
            # Related-job recommendations are not this vacancy's duties.
            body = page.text
            for marker in ('Ähnliche Jobs', 'Weitere Aktionen', 'Arbeitsort'):
                body = body.split(marker, 1)[0]
            deadline = re.search(r'Bewerbungsfrist:\s*(\d{2}\.\d{2}\.\d{4})', body)
            if deadline:
                job.deadline = datetime.strptime(deadline.group(1), '%d.%m.%Y').date().isoformat()
            return body
        headings = [text for tag,text in page.headings if tag == 'h1' and text != 'Cookie Consent']
        if len(headings) != 1: raise SourceError('DAAD detail has no unique opportunity heading')
        position_type = re.search(r'Type of Position\s*\n([^\n]+)', page.text)
        type_text = position_type.group(1).strip() if position_type else ''
        title = re.sub(r'\s+' + re.escape(type_text) + r'$', '', headings[0]) if type_text else headings[0]
        heading_words = set(re.findall(r'\w+', title.casefold()))
        listing_words = set(re.findall(r'\w+', job.title.casefold()))
        if not heading_words or len(heading_words & listing_words) / len(heading_words) < .7:
            raise SourceError('DAAD detail title does not agree with requested listing')
        job.title = title
        body = page.text[page.text.find(headings[0]):]
        if 'Description' not in body or 'Required Degree' not in body:
            raise SourceError('DAAD opportunity detail schema changed')
        location = re.search(r'Location\s*([^\n]+)', body)
        if not location: raise SourceError('DAAD employment location missing')
        job.location = location.group(1).strip()
        job.employment_type = ('Doctoral opportunity (verify programme versus employment)' if type_text == 'Full PhD'
                               else 'Research opportunity: ' + (type_text or 'verify doctoral eligibility'))
        funding = re.search(r'Financing\s*\n([^\n]+)', body)
        job.funding = 'Financing: ' + funding.group(1) if funding else None
        deadline = re.search(r'Application Deadline\s*\n?(\d{1,2}\.\s*\w+\s+\d{4})', body)
        if deadline:
            try: job.deadline = datetime.strptime(deadline.group(1), '%d. %b %Y').date().isoformat()
            except ValueError: pass
        description = body.split('Description', 1)[1]
        job.responsibilities = description
        return description
