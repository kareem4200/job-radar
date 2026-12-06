"""Regression cases derived from the September-November alert exports."""
import pytest

from job_radar.config import load_keywords
from job_radar.filters import evaluate_job, score_job, strip_html
from job_radar.geography import country_status
from job_radar.models import RawJob


def job(title, location="Munich", **kwargs):
    return RawJob("test", "Robotics company", "1", title, location, "https://example.com/job/1", **kwargs)


@pytest.mark.parametrize("location", ["Barcelona", "Zurich", "Montreal", "Kyiv", "Mississauga, ON, CA, 123", "Penang, MY"])
def test_foreign_roles_never_qualify_regardless_of_score(location):
    result = evaluate_job(job("Robotics ROS2 SLAM Engineer", location), load_keywords())
    assert not result.eligible
    assert "foreign_location" in result.reasons


def test_structured_multilocation_keeps_german_option():
    result = evaluate_job(job("Robotics Engineer", "Munich, London, Paris", countries=["GB", "FR", "DE"]), load_keywords())
    assert result.eligible


def test_foreign_structured_country_does_not_use_employer_hq_or_city_hint():
    assert country_status(job("Robotics Engineer", "Munich", countries=["CH"])) == "foreign"


@pytest.mark.parametrize("title", [
    "PhD Student - Robot Learning", "Doctoral Student in Robotics", "PhD Thesis in Robotics",
    "Promotion - Flexible Robotik für die Materialhandhabung", "Doktorand Robotik",
    "Wissenschaftlicher Mitarbeiter - Physical AI für Roboterprogrammierung mit Promotionsmöglichkeit",
])
def test_doctoral_roles_survive_student_exclusions(title):
    result = evaluate_job(job(title, "Ditzingen"), load_keywords())
    assert result.eligible, result.reasons
    assert result.track == "phd"


@pytest.mark.parametrize("title", [
    "Automation Engineer - Industrial Robotics & Software Development",
    "Robotics Application Engineer - Laboratory Automation",
    "Automation & Safety Software Engineer for Robots",
    "Member of Technical Staff - Robotics",
    "Robotics Developer", "Mechanical Designer for Robots", "Roboterprogrammierer",
    "Industrial Robot Programmer", "Applikationsingenieur für Roboterprogrammierung",
    "Ingénieur Robotique",
])
def test_real_robotics_and_individual_contributors_remain(title):
    result = evaluate_job(job(title, "Dresden"), load_keywords())
    assert result.eligible, result.reasons


@pytest.mark.parametrize("title", [
    "Staff AI Research Engineer - Robotics", "Staff Robot Control Software Engineer",
    "Teamlead AI Engineering", "Group Lead Robotics Service", "Engineering Manager Robotics",
    "Wissenschaftliche Leitung Robotik", "Leitende Expertin Robotik", "Program Lead Robotics",
    "Interesse an einem Dualen Studium Mechatronik", "Facharbeiter Mechatronik oder Elektrik",
    "Data Operations Coordinator", "Linux Infrastructure Engineer", "Robotics Teleoperation Trainer",
    "Werkstudierende: Embedded Software Robotics", "Werkstudierender Robotik",
    "Staff Safety & Robotics Software Engineer", "Programm Manager - NEURA Research Programm",
    "Patent Attorney / Patent Engineer Robotics",
    "Staff V&V Engineer", "Lead Service Engineering Robotics", "Head Robotics Engineer",
    "IWH Doctoral Programme in Economics (IWH-DPE)",
    "Post-Doktorandin bzw. Post-Doktoranden für Nachhaltige Mobilität und Städtebau",
])
def test_outside_graduate_development_target(title):
    result = evaluate_job(job(title, description="Develop robots using ROS2 SLAM and motion planning."), load_keywords())
    assert not result.eligible


def test_company_boilerplate_and_department_cannot_supply_robotics_evidence():
    j = job("Backend Software Engineer", department="Robotics", description="We are a global leader in robotics. Build ETL pipelines in Python.")
    result = evaluate_job(j, load_keywords())
    assert not result.eligible
    assert "no_robotics_work_evidence" in result.reasons


def test_generic_engineering_is_not_robotics():
    assert not evaluate_job(job("Control Systems Engineer Mechatronik"), load_keywords()).eligible


def test_international_is_not_internship():
    assert evaluate_job(job("International Robotics Software Engineer"), load_keywords()).eligible


def test_unknown_location_is_reviewable_not_a_silent_german_assumption():
    result = evaluate_job(job("Robotics Engineer", "2 Locations"), load_keywords())
    assert not result.eligible and "unknown_location" in result.reasons


def test_dlr_city_in_title_resolves_country():
    result = evaluate_job(job("Research Engineer - Robotic Manipulation (Oberpfaffenhofen)", "n/a"), load_keywords())
    assert result.eligible


def test_ros_aliases_count_once():
    j = job("ROS2 / ROS 2 Engineer")
    score, matched = score_job(j, {"high_value": ["ros2", "ros 2"]})
    assert score == 20 and len(matched) == 1


def test_research_associate_does_not_mean_funded_phd():
    result = evaluate_job(job("Research Associate Robotics"), load_keywords())
    assert result.eligible and result.track == "research"


def test_completed_doctorate_requirement_is_not_a_phd_opening():
    result = evaluate_job(job("Research Scientist Robotics", description="A completed PhD is required. Develop robot navigation."), load_keywords())
    assert not result.eligible and "completed_doctorate_required" in result.reasons


def test_escaped_html_attributes_are_not_robotics_evidence():
    assert strip_html("&lt;p class='robot'&gt;Engineer&lt;/p&gt;") == "Engineer"


@pytest.mark.parametrize("title,location", [
    ("Robotics Software Engineer - German-based company", "Barcelona"),
    ("Robotics Software Engineer for Munich team", "Cambridge, MA"),
])
def test_title_cannot_override_foreign_or_unresolved_actual_location(title, location):
    assert not evaluate_job(job(title, location), load_keywords()).eligible


def test_optional_phd_or_masters_does_not_exclude_msc_candidate():
    result = evaluate_job(job("Robotics Research Engineer", description="You may have a PhD or a Masters degree. Develop robots."), load_keywords())
    assert result.eligible


def test_phd_prefixed_scientist_is_not_a_doctoral_enrollment_vacancy():
    result = evaluate_job(job("PhD Research Scientist Robotics", description="A completed PhD is required."), load_keywords())
    assert not result.eligible and result.track != "phd"


def test_research_staff_does_not_automatically_mean_senior():
    assert evaluate_job(job("Research Staff in Robotics"), load_keywords()).eligible


@pytest.mark.parametrize("title", [
    "PhD positions in robotics and mobile manipulation",
    "PhD positions in robotics and autonomous intelligent systems",
])
def test_bonn_doctoral_standing_calls_with_mixed_postdoc_requirements(title):
    result = evaluate_job(job(title, "Bonn", employment_type="Research recruitment / standing call",
                              description="PhD positions: Masters degree. Postdoctoral positions: a completed PhD is required."), load_keywords())
    assert result.eligible, result.reasons
    assert result.track == "phd"
