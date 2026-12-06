import json
from unittest.mock import Mock
from job_radar import diagnose
from job_radar.config import CompanyConfig
from job_radar.models import RawJob


def test_diagnostic_enriches_every_job_continues_errors_and_records_decisions(tmp_path, monkeypatch):
    company = CompanyConfig('Lab', 'fake', 'lab')
    jobs = [RawJob('fake', 'Lab', str(i), 'PhD positions in robotics', 'Bonn', 'https://example.com/job') for i in range(3)]
    adapter = Mock()
    adapter.fetch_jobs.return_value = jobs
    adapter.fetch_description.side_effect = [RuntimeError('detail failed'), 'Develop robots.', 'Develop robots.']
    monkeypatch.setitem(diagnose.ADAPTERS, 'fake', adapter)
    path = tmp_path / 'report.jsonl'
    assert diagnose.run_report(path, companies=[company], keywords={'high_value':['robot']}, pause=0) == 1
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    assert len([r for r in rows if r['type'] == 'job_error']) == 1
    assert len([r for r in rows if r['type'] == 'job']) == 2
    assert all(r['decision']['track'] == 'phd' for r in rows if r['type'] == 'job')
    assert rows[-1]['type'] == 'summary'
    assert adapter.fetch_description.call_count == 3


def test_report_redacts_token_and_query_secrets():
    value = diagnose.clean({'error':'123456789:ABCDEFGHIJKLMNOPQRSTUVWXYZ_123456 https://example.com/?token=private&x=1'})
    assert 'ABCDEFGHIJKLMNOPQRSTUVWXYZ' not in value['error']
    assert 'private' not in value['error']
