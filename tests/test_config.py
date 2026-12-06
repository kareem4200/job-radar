from pathlib import Path
import json

import pytest

from job_radar.adapters import ADAPTERS
from job_radar.config import CompanyConfig, ROOT, load_companies


def test_enabled_sources_have_successful_adapter_verification():
    verified = {r["source_id"]: r for r in json.loads((ROOT / "docs/verified-sources.json").read_text())}
    for source in load_companies():
        if source.enabled:
            assert source.ats in ADAPTERS
            assert verified[source.source_id]["status"] in {"ok", "empty"}, source.name


def test_manual_todo_sources_do_not_collide():
    one = CompanyConfig("One manual employer", "unsupported", "TODO", enabled=False)
    two = CompanyConfig("Another manual employer", "unsupported", "TODO", enabled=False)
    assert one.source_id != two.source_id


def test_display_rename_preserves_explicit_source_identity():
    one = CompanyConfig("Old label", "personio", "company", source_id="stable-source")
    two = CompanyConfig("New label", "personio", "company", source_id="stable-source", legacy_names=["Old label"])
    assert one.source_id == two.source_id


def test_duplicate_source_ids_fail_before_polling(tmp_path):
    path = tmp_path / "companies.yaml"
    path.write_text("companies:\n- {name: A, ats: personio, identifier: duplicate}\n- {name: B, ats: personio, identifier: duplicate}\n")
    with pytest.raises(ValueError, match="Duplicate source_id"):
        load_companies(path)


@pytest.mark.parametrize("options", [{"enabled": "false"}, {"poll_interval_seconds": 0}, {"default_country": "CH"}])
def test_misconfiguration_does_not_silently_change_scope(options):
    with pytest.raises(ValueError):
        CompanyConfig("Source", "personio", "source", **options)
