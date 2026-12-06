import json
from unittest.mock import Mock
import pytest
from job_radar import http
from job_radar.adapters.academic import AcademicAdapter
from job_radar.config import CompanyConfig
from job_radar.http import SourceError


def response(text, url):
    return Mock(text=text, content=text.encode(), url=url, headers={})


def company(provider='academics'):
    return CompanyConfig('Portal','academic','https://portal.example/stellenanzeigen', options={'provider':provider})


def test_pagination_allows_featured_repeats_but_collects_new_ids(monkeypatch):
    pages = [response('<a href="/jobs/robot-1">Robotics Engineer</a><a href="?page=2">Nächste Seite</a>', 'https://portal.example/stellenanzeigen'),
             response('<a href="/jobs/robot-1">Robotics Engineer</a><a href="/jobs/robot-2">Robotics PhD</a>', 'https://portal.example/stellenanzeigen?page=2')]
    monkeypatch.setattr(http,'get',Mock(side_effect=pages))
    assert {j.external_id for j in AcademicAdapter().fetch_jobs(company())} == {'1','2'}


def test_ignored_page_parameter_is_not_success(monkeypatch):
    page = response('<a href="/jobs/robot-1">Robotics Engineer</a><a href="?page=2">Nächste Seite</a>', 'https://portal.example/stellenanzeigen')
    monkeypatch.setattr(http,'get',Mock(return_value=page))
    with pytest.raises(SourceError,match='no progress'):
        AcademicAdapter().fetch_jobs(company())


def test_daad_keeps_required_detail_context_but_identity_is_stable(monkeypatch):
    text='<a href="/phd-germany/detail/robot-learning-123/?phd-id=123&amp;phd-offset=4">MoreMore about PhD robot learning</a>'
    monkeypatch.setattr(http,'get',Mock(return_value=response(text,'https://portal.example/stellenanzeigen')))
    job, = AcademicAdapter().fetch_jobs(company('daad'))
    assert job.external_id == '123'
    assert 'phd-id=123' in job.url and 'phd-offset=4' in job.url


def test_daad_rejects_wrong_advert_even_if_http_success(monkeypatch):
    listing='<a href="/phd-germany/detail/robot-learning-123/?phd-id=123">PhD robot learning</a>'
    monkeypatch.setattr(http,'get',Mock(return_value=response(listing,'https://portal.example/stellenanzeigen')))
    config=company('daad'); job,=AcademicAdapter().fetch_jobs(config)
    monkeypatch.setattr(http,'get',Mock(return_value=response('<h1>Literature and Philosophy</h1>LocationBerlin\nRequired Degree\nMaster\nDescription\nResearch role',job.url)))
    with pytest.raises(SourceError,match='does not agree'):
        AcademicAdapter().fetch_description(config,job)


def test_academics_structured_country_is_job_location_not_hq(monkeypatch):
    config=company(); listing='<a href="/jobs/robot-1">PhD robotics</a>'
    monkeypatch.setattr(http,'get',Mock(return_value=response(listing,config.identifier)))
    job,=AcademicAdapter().fetch_jobs(config)
    posting={'@type':'JobPosting','title':'PhD robotics','description':'Develop robot navigation', 'jobLocation':{'address':{'addressLocality':'Zurich','addressCountry':'CH'}},'hiringOrganization':{'name':'German employer','address':{'addressCountry':'DE'}}}
    monkeypatch.setattr(http,'get',Mock(return_value=response('<script type="application/ld+json">'+json.dumps(posting)+'</script>',job.url)))
    job.description=AcademicAdapter().fetch_description(config,job)
    assert job.countries == ['CH']


def test_unknown_or_broken_listing_fails_visibly(monkeypatch):
    monkeypatch.setattr(http,'get',Mock(return_value=response('<h1>Maintenance</h1>',company().identifier)))
    with pytest.raises(SourceError,match='no verified vacancies'):
        AcademicAdapter().fetch_jobs(company())


def test_academics_fallback_verifies_identity_and_excludes_related_jobs(monkeypatch):
    config=company(); listing='<a href="/jobs/backend-123">Backend Software Engineer</a>'
    monkeypatch.setattr(http,'get',Mock(return_value=response(listing,config.identifier)))
    job,=AcademicAdapter().fetch_jobs(config)
    detail='<meta name="description" content="University bietet Stelle als Backend Software Engineer in Mainz - jetzt bewerben!"><div data-job-id="123"><h1>Backend Software Engineer</h1><p>Develop backend software.</p><h2>Ähnliche Jobs</h2>Develop robot navigation in another position.</div>'
    monkeypatch.setattr(http,'get',Mock(return_value=response(detail,job.url)))
    text=AcademicAdapter().fetch_description(config,job)
    assert job.location=='Mainz' and job.employer=='University'
    assert 'robot navigation' not in text


def test_academics_fallback_refuses_wrong_job_id(monkeypatch):
    config=company(); monkeypatch.setattr(http,'get',Mock(return_value=response('<a href="/jobs/robot-123">PhD robotics</a>',config.identifier)))
    job,=AcademicAdapter().fetch_jobs(config)
    monkeypatch.setattr(http,'get',Mock(return_value=response('<div data-job-id="456"></div>',job.url)))
    with pytest.raises(SourceError,match='identity marker'):
        AcademicAdapter().fetch_description(config,job)


def test_multiple_location_fallback_does_not_infer_germany(monkeypatch):
    config=company(); monkeypatch.setattr(http,'get',Mock(return_value=response('<a href="/jobs/robot-123">PhD robotics</a>',config.identifier)))
    job,=AcademicAdapter().fetch_jobs(config)
    detail='<meta name="description" content="University bietet Stelle als PhD robotics an verschiedenen Orten - jetzt bewerben!"><div data-job-id="123">Develop robot navigation.</div>'
    monkeypatch.setattr(http,'get',Mock(return_value=response(detail,job.url)))
    AcademicAdapter().fetch_description(config,job)
    assert not job.countries and job.location=='Multiple locations (see advert)'
