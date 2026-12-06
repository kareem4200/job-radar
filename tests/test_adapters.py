import json
from unittest.mock import Mock

import pytest
import requests

from job_radar import http
from job_radar.adapters.ashby import AshbyAdapter
from job_radar.adapters.greenhouse import GreenhouseAdapter
from job_radar.adapters.html import HTMLAdapter, PageParser
from job_radar.adapters.lever import LeverAdapter
from job_radar.adapters.peonity import PeonityAdapter
from job_radar.adapters.personio import PersonioAdapter
from job_radar.adapters.recruitee import RecruiteeAdapter
from job_radar.adapters.smartrecruiters import SmartRecruitersAdapter
from job_radar.adapters.successfactors import SuccessFactorsAdapter
from job_radar.adapters.teamtailor import TeamtailorAdapter
from job_radar.adapters.workday import WorkdayAdapter
from job_radar.config import CompanyConfig
from job_radar.http import SourceError
from job_radar.models import RawJob


def response(value, url="https://careers.example.org/jobs"):
    result = requests.Response()
    result.status_code = 200
    result.url = url
    result._content = value.encode() if isinstance(value, str) else json.dumps(value).encode()
    return result


def company(ats="html", **kwargs):
    values = {"name": "Acme", "ats": ats, "identifier": "https://careers.example.org/jobs"}
    values.update(kwargs)
    return CompanyConfig(**values)


@pytest.mark.parametrize("adapter, payload", [(AshbyAdapter(), {}), (GreenhouseAdapter(), {}), (LeverAdapter(), {}), (SmartRecruitersAdapter(), {}), (WorkdayAdapter(), {}), (RecruiteeAdapter(), {})])
def test_json_schema_drift_is_never_an_empty_board(adapter, payload, monkeypatch):
    monkeypatch.setattr(http, "get", lambda *a, **k: response(payload))
    monkeypatch.setattr(http, "post", lambda *a, **k: response(payload))
    config = company(adapter.ats_name, identifier="tenant/wd3/site" if adapter.ats_name == "workday" else "acme")
    with pytest.raises(SourceError):
        adapter.fetch_jobs(config)


def test_ashby_secondary_locations_and_unlisted(monkeypatch):
    monkeypatch.setattr(http, "get", lambda *a, **k: response({"jobs": [
        {"id": "1", "title": "Robot Engineer", "location": "Zurich", "address": {"postalAddress": {"addressCountry": "CH"}}, "secondaryLocations": [{"location": "Munich", "address": {"postalAddress": {"addressCountry": "DE"}}}], "jobUrl": "https://jobs.example.org/1"},
        {"id": "2", "isListed": False},
    ]}))
    job, = AshbyAdapter().fetch_jobs(company("ashby", identifier="acme"))
    assert job.countries == ["CH", "DE"]
    assert job.location == "Zurich; Munich"


def test_missing_ids_fail_instead_of_colliding(monkeypatch):
    monkeypatch.setattr(http, "get", lambda *a, **k: response({"jobs": [{"title": "Robot Engineer", "jobUrl": "https://jobs.example.org/1"}]}))
    with pytest.raises(SourceError, match="stable ID"):
        AshbyAdapter().fetch_jobs(company("ashby", identifier="acme"))


def test_personio_valid_empty_vs_html(monkeypatch):
    monkeypatch.setattr(http, "get", lambda *a, **k: response("<workzag-jobs/>"))
    assert PersonioAdapter().fetch_jobs(company("personio", identifier="acme")) == []
    monkeypatch.setattr(http, "get", lambda *a, **k: response("<html><body>Log in</body></html>"))
    with pytest.raises(SourceError):
        PersonioAdapter().fetch_jobs(company("personio", identifier="acme"))


def test_personio_description_omits_company_intro(monkeypatch):
    xml = '<workzag-jobs><position><id>42</id><name>Software Engineer</name><office>Bremen</office><jobDescriptions><jobDescription><name>About us</name><value>We make robots</value></jobDescription><jobDescription><name>Your tasks</name><value>Develop ETL pipelines</value></jobDescription></jobDescriptions></position></workzag-jobs>'
    monkeypatch.setattr(http, "get", lambda *a, **k: response(xml))
    job, = PersonioAdapter().fetch_jobs(company("personio", identifier="acme", region="com"))
    assert "robots" not in job.description
    assert "ETL" in job.description
    assert "personio.com" in job.url


def test_smartrecruiters_detail_omits_company_boilerplate(monkeypatch):
    monkeypatch.setattr(http, "get", lambda *a, **k: response({"jobAd": {"sections": {"companyDescription": {"text": "Global leader in robotics"}, "jobDescription": {"text": "Build ETL pipelines"}, "qualifications": {"text": "Python"}}}, "location": {"country": "de"}, "company": {"name": "Actual Bosch subsidiary"}}))
    job = RawJob("smartrecruiters", "Acme", "1", "Software Engineer", "", "https://jobs.example.org/1")
    description = SmartRecruitersAdapter().fetch_description(company("smartrecruiters", identifier="Acme"), job)
    assert "robotics" not in description
    assert job.countries == ["DE"]
    assert job.employer == "Actual Bosch subsidiary"


def test_smartrecruiters_truncation_is_reported(monkeypatch):
    adapter = SmartRecruitersAdapter()
    adapter.MAX_PAGES = 1
    monkeypatch.setattr(http, "get", lambda *a, **k: response({"content": [{"id": str(i), "name": "Robot Engineer", "location": {}} for i in range(100)], "totalFound": 101}))
    with pytest.raises(SourceError, match="incomplete"):
        adapter.fetch_jobs(company("smartrecruiters", identifier="Acme"))


def test_workday_recursively_discovers_country_facet(monkeypatch):
    first = {"total": 2000, "jobPostings": [], "facets": [{"facetParameter": "locationMainGroup", "values": [{"facetParameter": "locationCountry", "descriptor": "Location Country", "values": [{"descriptor": "Germany", "id": "tenant-specific-id"}]}]}]}
    german = {"total": 1, "jobPostings": [{"externalPath": "/job/Stuttgart/Robot_JR42", "title": "Robot Engineer", "locationsText": "2 Locations", "bulletFields": ["JR42"]}]}
    mock = Mock(side_effect=[response(first), response(german)])
    monkeypatch.setattr(http, "post", mock)
    monkeypatch.setattr("job_radar.adapters.workday.time.sleep", lambda _: None)
    job, = WorkdayAdapter().fetch_jobs(company("workday", identifier="tenant/wd3/site"))
    assert mock.call_args.kwargs["json"]["appliedFacets"] == {"locationCountry": ["tenant-specific-id"]}
    assert job.countries == ["DE"]


def test_workday_detail_enriches_multi_location(monkeypatch):
    monkeypatch.setattr(http, "get", lambda *a, **k: response({"jobPostingInfo": {"location": "Stuttgart", "additionalLocations": ["Bremen"], "jobDescription": "Robot control", "jobReqId": "JR42"}}))
    job = RawJob("workday", "Acme", "JR42", "Robot Engineer", "2 Locations", "https://tenant.wd3.myworkdayjobs.com/site/job/42")
    assert WorkdayAdapter().fetch_description(company("workday", identifier="tenant/wd3/site"), job) == "Robot control"
    assert job.location == "Stuttgart; Bremen"


def test_workday_cap_is_not_silently_truncated(monkeypatch):
    monkeypatch.setattr(http, "post", lambda *a, **k: response({"total": 100, "jobPostings": [{"externalPath": f"/job/{i}", "title": "Robot Engineer"} for i in range(20)]}))
    with pytest.raises(SourceError, match="incomplete"):
        WorkdayAdapter().fetch_jobs(company("workday", identifier="tenant/wd3/site", options={"max_pages": 1}))


def test_successfactors_rdf_namespace_and_stable_id(monkeypatch):
    xml = '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/"><item><title>Robotik (Bremen)</title><link>https://jobs.example.org/job/Bremen-Robotik/123/</link><description>Robot learning</description></item></rdf:RDF>'
    monkeypatch.setattr(http, "get", lambda *a, **k: response(xml))
    job, = SuccessFactorsAdapter().fetch_jobs(company("successfactors"))
    assert job.external_id == "123"
    assert job.requisition_id == "123"


def test_successfactors_html_is_failure(monkeypatch):
    monkeypatch.setattr(http, "get", lambda *a, **k: response("<html><body>Maintenance</body></html>"))
    with pytest.raises(SourceError):
        SuccessFactorsAdapter().fetch_jobs(company("successfactors"))


def test_teamtailor_exposes_slug_independent_requisition(monkeypatch):
    monkeypatch.setattr(http, "get", lambda *a, **k: response('<rss><channel><item><title>Robot Engineer</title><link>https://careers.example.org/jobs/123-robot-engineer</link></item></channel></rss>'))
    job, = TeamtailorAdapter().fetch_jobs(company("teamtailor"))
    assert job.external_id == "123-robot-engineer"
    assert job.requisition_id == "123"


def test_html_unknown_landing_page_is_not_valid_empty(monkeypatch):
    monkeypatch.setattr(http, "get", lambda *a, **k: response("<html><body><h1>Welcome</h1></body></html>"))
    with pytest.raises(SourceError, match="extraction contract"):
        HTMLAdapter().fetch_jobs(company())


def test_html_explicit_empty_contract(monkeypatch):
    monkeypatch.setattr(http, "get", lambda *a, **k: response("<h1>Jobs</h1><p>No open positions.</p>"))
    assert HTMLAdapter().fetch_jobs(company(options={"listing_marker": "Jobs", "empty_marker": "No open positions"})) == []


def test_html_job_links_and_lazy_description(monkeypatch):
    mock = Mock(side_effect=[response('<h1>Careers</h1><a href="/jobs/robot.html">Robotics Software Engineer</a><a href="/privacy">Privacy</a>'), response('<nav>Company robots</nav><h1>Robotics Software Engineer</h1><p>Develop motion planning in Bremen.</p>')])
    monkeypatch.setattr(http, "get", mock)
    config = company(options={"job_link_pattern": r"/jobs/[^/]+\.html$", "listing_marker": "Careers", "country": "DE", "location": "Bremen"})
    job, = HTMLAdapter().fetch_jobs(config)
    assert job.description is None
    assert mock.call_count == 1
    description = HTMLAdapter().fetch_description(config, job)
    assert "motion planning" in description
    assert "Company robots" not in description


def test_json_ld_nested_graph_locations_and_foreign_company_hq(monkeypatch):
    posting = {"@graph": [{"@type": "WebPage"}, {"@type": ["Thing", "JobPosting"], "title": "Robot Engineer", "identifier": {"value": "42"}, "url": "/job/42", "jobLocation": [{"address": {"addressLocality": "Zurich", "addressCountry": "CH"}}], "hiringOrganization": {"name": "German company", "address": {"addressCountry": "DE"}}, "description": "Robot learning"}]}
    monkeypatch.setattr(http, "get", lambda *a, **k: response(f'<script type="application/ld+json">{json.dumps(posting)}</script>'))
    job, = HTMLAdapter().fetch_jobs(company())
    assert job.countries == ["CH"]
    assert job.requisition_id == "42"
    assert job.url == "https://careers.example.org/job/42"


def test_json_ld_expired_jobs_are_valid_empty(monkeypatch):
    posting = {"@type": "JobPosting", "title": "Robot Engineer", "validThrough": "2020-01-01"}
    monkeypatch.setattr(http, "get", lambda *a, **k: response(f'<script type="application/ld+json">{json.dumps(posting)}</script>'))
    assert HTMLAdapter().fetch_jobs(company()) == []


def test_standing_call_requires_positive_marker_and_records_unknown_funding(monkeypatch):
    monkeypatch.setattr(http, "get", lambda *a, **k: response("<h1>PhD opportunities</h1><p>We accept doctoral applications in robot learning.</p>"))
    config = company(category="research", options={"mode": "standing", "title": "PhD opportunity — robot learning", "active_pattern": "accept doctoral applications", "country": "DE", "location": "Freiburg"})
    job, = HTMLAdapter().fetch_jobs(config)
    assert job.funding is None
    assert job.countries == ["DE"]
    # Preview and live enrichment both invoke this hook unconditionally.
    monkeypatch.setattr(http, "get", Mock(side_effect=AssertionError("No separate detail page exists")))
    assert HTMLAdapter().fetch_description(config, job) == job.description
    monkeypatch.setattr(http, "get", lambda *a, **k: response("<p>We accept doctoral applications in robot learning.</p>"))
    config.options["active_pattern"] = "unavailable marker"
    with pytest.raises(SourceError, match="marker missing"):
        HTMLAdapter().fetch_jobs(config)


def test_parser_ignores_large_javascript_and_navigation():
    parser = PageParser()
    parser.feed('<nav>unrelated robots</nav><script>' + 'x' * 100000 + '</script><h1>Jobs</h1><p>Work with robots</p>')
    assert parser.text == "Jobs\nWork with robots"
    assert not parser.json_ld


def test_recruitee_normalizes_locations_without_company_intro(monkeypatch):
    monkeypatch.setattr(http, "get", lambda *a, **k: response({"offers": [{"id": 42, "status": "published", "title": "Autonomy Engineer", "locations": [{"city": "Gilching", "country_code": "DE"}], "careers_url": "https://careers.example.org/o/42", "description": "Build motion planning", "requirements": "C++"}]}))
    job, = RecruiteeAdapter().fetch_jobs(company("recruitee"))
    assert job.countries == ["DE"]
    assert job.responsibilities == "Build motion planning"


def test_peonity_list_and_detail(monkeypatch):
    mock = Mock(side_effect=[response({"success": True, "data": [{"slug": "robot-42", "title": "Robot Engineer", "location_name": "Leingarten"}], "meta": {"total": 1}}), response({"success": True, "data": {"description": "Develop robot control", "locations": [{"city": "Leingarten", "country": "DE"}]}})])
    monkeypatch.setattr(http, "get", mock)
    config = company("peonity", identifier="https://gessmann.peonity.io", careers_url="https://www.gessmann.com/careers", options={"board": "gessmann"})
    job, = PeonityAdapter().fetch_jobs(config)
    assert job.url.endswith("?job=robot-42")
    assert PeonityAdapter().fetch_description(config, job) == "Develop robot control"
    assert job.countries == ["DE"]


def test_standing_research_call_content_changes_have_stable_versioned_identity(monkeypatch):
    bodies = ['<h1>PhD opportunities</h1><p>We accept doctoral applications in robot learning.</p>', '<h1>PhD opportunities</h1><p>We accept doctoral applications in robot learning.</p>', '<h1>PhD opportunities</h1><p>We accept doctoral applications in robot learning and manipulation.</p>']
    mock = Mock(side_effect=[response(body) for body in bodies])
    monkeypatch.setattr(http, "get", mock)
    config = company(category="research", options={"mode": "standing", "title": "PhD opportunity — robot learning", "active_pattern": "accept doctoral applications", "country": "DE", "location": "Freiburg"})
    first, = HTMLAdapter().fetch_jobs(config)
    same, = HTMLAdapter().fetch_jobs(config)
    changed, = HTMLAdapter().fetch_jobs(config)
    assert first.external_id == same.external_id
    assert first.external_id != changed.external_id
    assert first.employment_type == "Research recruitment / standing call"


def test_date_only_deadline_remains_active_through_that_day():
    from datetime import datetime, timezone
    from job_radar.adapters.html import _is_expired
    assert not _is_expired(datetime.now(timezone.utc).date().isoformat())


def test_html_bootstrap_heading_and_content_headers_are_supported(monkeypatch):
    body = '<h1></h1><header><div class="h2 fw-bolder">Robotics Software Engineer (m/w/d)</div></header><h2>Deine Mission</h2><p>Develop robot control.</p>'
    monkeypatch.setattr(http, "get", lambda *a, **k: response(body))
    job = RawJob("html", "Aeon", "42", "Robotics Software Engineer (m/w/d)", "Braunschweig", "https://careers.example.org/jobs/42")
    assert "Develop robot control" in HTMLAdapter().fetch_description(company(), job)
    assert job.title == "Robotics Software Engineer (m/w/d)"


def test_empty_other_section_does_not_hide_real_job_links(monkeypatch):
    body = '<h1>Jobs</h1><header><h2>Absolventen</h2></header><a href="/jobs/robot.html">Robot Engineer</a><h2>Studenten</h2><p>Keine Nachrichten verfügbar.</p>'
    monkeypatch.setattr(http, "get", lambda *a, **k: response(body))
    jobs = HTMLAdapter().fetch_jobs(company(options={"listing_marker": "Absolventen", "empty_marker": "Keine Nachrichten verfügbar", "job_link_pattern": r"/jobs/[^/]+\.html$"}))
    assert len(jobs) == 1


def test_workday_later_total_does_not_shrink_initial_count(monkeypatch):
    def page(offset, total):
        return response({"total": total, "jobPostings": [{"externalPath": f"/job/{i}", "title": "Robot Engineer"} for i in range(offset, min(offset + 20, 45))]})
    mock = Mock(side_effect=[page(0, 45), page(20, 40), page(40, 45)])
    monkeypatch.setattr(http, "post", mock)
    monkeypatch.setattr("job_radar.adapters.workday.time.sleep", lambda _: None)
    jobs = WorkdayAdapter().fetch_jobs(company("workday", identifier="tenant/wd3/site"))
    assert len(jobs) == 45
    assert mock.call_count == 3


def test_workday_country_facet_count_detects_page_total_understatement(monkeypatch):
    first = {"total": 2000, "jobPostings": [], "facets": [{"facetParameter": "locationCountry", "values": [{"descriptor": "Germany", "id": "de-id", "count": 25}]}]}
    german_first = {"total": 20, "jobPostings": [{"externalPath": f"/job/{i}", "title": "Robot Engineer"} for i in range(20)]}
    german_second = {"total": 25, "jobPostings": [{"externalPath": f"/job/{i}", "title": "Robot Engineer"} for i in range(20, 25)]}
    monkeypatch.setattr(http, "post", Mock(side_effect=[response(first), response(german_first), response(german_second)]))
    monkeypatch.setattr("job_radar.adapters.workday.time.sleep", lambda _: None)
    assert len(WorkdayAdapter().fetch_jobs(company("workday", identifier="tenant/wd3/site"))) == 25


def test_workday_short_page_before_expected_total_is_failure(monkeypatch):
    monkeypatch.setattr(http, "post", lambda *a, **k: response({"total": 100, "jobPostings": [{"externalPath": "/job/1", "title": "Robot Engineer"}]}))
    with pytest.raises(SourceError, match="ended early"):
        WorkdayAdapter().fetch_jobs(company("workday", identifier="tenant/wd3/site"))


def test_smartrecruiters_short_page_before_expected_total_is_failure(monkeypatch):
    monkeypatch.setattr(http, "get", lambda *a, **k: response({"totalFound": 100, "content": [{"id": "1", "name": "Robot Engineer", "location": {}}]}))
    with pytest.raises(SourceError, match="ended early"):
        SmartRecruitersAdapter().fetch_jobs(company("smartrecruiters", identifier="Acme"))


def test_jsonld_remote_germany_requirement_is_employment_location(monkeypatch):
    posting = {"@type": "JobPosting", "title": "Robot Engineer", "identifier": "42", "url": "/job/42", "jobLocationType": "TELECOMMUTE", "applicantLocationRequirements": {"@type": "Country", "name": "Germany"}, "hiringOrganization": {"name": "Foreign headquarters", "address": {"addressCountry": "US"}}, "description": "Robot learning"}
    monkeypatch.setattr(http, "get", lambda *a, **k: response(f'<script type="application/ld+json">{json.dumps(posting)}</script>'))
    job, = HTMLAdapter().fetch_jobs(company())
    assert job.countries == ["DE"]
    assert job.location == "Remote; Germany"


def _pdf_fixture(*texts):
    pypdf = pytest.importorskip("pypdf")
    from io import BytesIO
    from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
    writer = pypdf.PdfWriter()
    for text in texts:
        page = writer.add_blank_page(width=595, height=842)
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")})
        resources = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})})
        page[NameObject("/Resources")] = resources
        stream = DecodedStreamObject()
        literal = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream.set_data(f"BT /F1 12 Tf 50 750 Td ({literal}) Tj ET".encode())
        page[NameObject("/Contents")] = writer._add_object(stream)
    target = BytesIO()
    writer.write(target)
    return target.getvalue()


def _pdf_response(body):
    result = requests.Response()
    result.status_code = 200
    result.url = "https://careers.example.org/jobs/robot.pdf"
    result._content = body
    return result


def test_pdf_detail_extracts_multiple_pages(monkeypatch):
    body = _pdf_fixture("Robotics Software Engineer - Develop ROS2 motion planning in Karlsruhe.", "Requirements: C++ and Python. Design robot navigation and manipulation algorithms.")
    monkeypatch.setattr(http, "get", lambda *a, **k: _pdf_response(body))
    job = RawJob("html", "Acme", "42", "Robotics Software Engineer", "Karlsruhe", "https://careers.example.org/jobs/robot.pdf")
    text = HTMLAdapter().fetch_description(company(), job)
    assert "motion planning" in text and "manipulation" in text
    assert job.responsibilities == text
    assert job.title == "Robotics Software Engineer"


def test_pdf_magic_is_verified_before_parsing(monkeypatch):
    monkeypatch.setattr(http, "get", lambda *a, **k: _pdf_response(b"<html>Login required</html>"))
    job = RawJob("html", "Acme", "42", "Robot Engineer", "Karlsruhe", "https://careers.example.org/jobs/robot.pdf")
    with pytest.raises(SourceError, match="non-PDF"):
        HTMLAdapter().fetch_description(company(), job)


def test_image_only_pdf_requires_review_instead_of_silent_empty_description(monkeypatch):
    body = _pdf_fixture("")
    monkeypatch.setattr(http, "get", lambda *a, **k: _pdf_response(body))
    job = RawJob("html", "Acme", "42", "Robot Engineer", "Karlsruhe", "https://careers.example.org/jobs/robot.pdf")
    with pytest.raises(SourceError, match="OCR or manual review"):
        HTMLAdapter().fetch_description(company(), job)


def test_html_newsletter_h1_does_not_replace_actual_job_title(monkeypatch):
    body = '<h1>News, Entwicklungen, Produkte</h1><h1>Contact us!</h1><h1>Inbetriebnehmer (m/w/d) im Innen- und Außendienst</h1><h2>Deine Aufgaben</h2><p>Deploy mobile robots at customer sites.</p>'
    monkeypatch.setattr(http, "get", lambda *a, **k: response(body))
    job = RawJob("html", "SAFELOG", "42", "Inbetriebnehmer (m/w/d) im", "Markt Schwaben", "https://careers.example.org/jobs/42")
    text = HTMLAdapter().fetch_description(company(), job)
    assert job.title == "Inbetriebnehmer (m/w/d) im Innen- und Außendienst"
    assert "News, Entwicklungen" not in text


def test_html_unrelated_h1_does_not_confirm_a_job_detail(monkeypatch):
    monkeypatch.setattr(http, "get", lambda *a, **k: response('<h1>News, Entwicklungen, Produkte</h1><p>Newsletter and contact information</p>'))
    job = RawJob("html", "SAFELOG", "42", "Robot Engineer", "Markt Schwaben", "https://careers.example.org/jobs/42")
    with pytest.raises(SourceError, match="role title"):
        HTMLAdapter().fetch_description(company(), job)


def test_legacy_html_charset_preserves_german_role_and_location(monkeypatch):
    value = response("")
    value._content = '<h1>Jobs in München</h1><p>Keine Nachrichten verfügbar.</p>'.encode("iso-8859-1")
    value.headers["Content-Type"] = "text/html; charset=iso-8859-1"
    monkeypatch.setattr(http, "get", lambda *a, **k: value)
    assert HTMLAdapter().fetch_jobs(company(options={"listing_marker": "München", "empty_marker": "Keine Nachrichten verfügbar"})) == []


def test_verified_title_class_supports_listing_and_detail_wording_variants(monkeypatch):
    body = '<h1></h1><div class="h2 fw-bolder">Werkstudierende: Embedded Software (m/w/d)</div><h2>Deine Aufgaben</h2><p>Develop embedded firmware for robots.</p>'
    monkeypatch.setattr(http, "get", lambda *a, **k: response(body))
    job = RawJob("html", "Aeon", "42", "Werkstudent Embedded Software Engineering / Robotik (m/w/d)", "Braunschweig", "https://careers.example.org/jobs/42")
    config = company(options={"detail_title_class": "h2"})
    assert "embedded firmware" in HTMLAdapter().fetch_description(config, job)
    assert job.title == "Werkstudierende: Embedded Software (m/w/d)"


def test_verified_title_container_ignores_forms_and_matches_actual_role(monkeypatch):
    body = '<form><h1>News, Entwicklungen, Produkte</h1></form><section class="teaser"><div><h1>Elektroniker / Mechatroniker (m/w/d) in der Fertigung</h1></div><p>Build mobile robots.</p></section><h1>Contact us</h1>'
    monkeypatch.setattr(http, "get", lambda *a, **k: response(body))
    job = RawJob("html", "SAFELOG", "42", "Elektroniker / Mechatroniker (m/w/d) in der Roboterfertigung", "Markt Schwaben", "https://careers.example.org/jobs/42")
    config = company(options={"detail_title_container_class": "teaser", "detail_title_tag": "h1"})
    text = HTMLAdapter().fetch_description(config, job)
    assert job.title == "Elektroniker / Mechatroniker (m/w/d) in der Fertigung"
    assert "News, Entwicklungen" not in text


def test_verified_title_structure_must_be_unique(monkeypatch):
    body = '<div class="h2">Robot Engineer</div><div class="h2">Newsletter</div><p>Work with robots.</p>'
    monkeypatch.setattr(http, "get", lambda *a, **k: response(body))
    job = RawJob("html", "Acme", "42", "Robot Engineer", "Bremen", "https://careers.example.org/jobs/42")
    with pytest.raises(SourceError, match="unique role"):
        HTMLAdapter().fetch_description(company(options={"detail_title_class": "h2"}), job)
