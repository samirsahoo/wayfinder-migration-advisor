"""Business value agent tests.

The motivating case is the contradiction nobody catches by eye: a profile whose
stated driver is "reduce time-to-market from 6 months to 6 weeks" paired with a
REHOST recommendation. Rehosting does not change deployment cadence, so that
roadmap cannot deliver the thing it was commissioned for -- and before this
agent, `business_drivers` was parsed and read by nobody.
"""

from __future__ import annotations

import pytest

from wayfinder.agents import business_value
from wayfinder.models import ArchitectureRecommendation, MigrationPattern


def _architecture(pattern: MigrationPattern) -> ArchitectureRecommendation:
    return ArchitectureRecommendation(
        target_cloud="AWS",
        migration_pattern=pattern,
        candidate_services=["svc"],
        well_architected_notes={},
        summary="",
    )


def _run(make_profile, narrator, drivers, pattern=MigrationPattern.REFACTOR):
    return business_value.run(
        make_profile(business_drivers=drivers), _architecture(pattern), narrator
    )


# --- driver classification ------------------------------------------------


@pytest.mark.parametrize(
    "driver,category",
    [
        ("reduce time-to-market for new products from 6 months to 6 weeks", "time-to-market"),
        ("ship features faster", "time-to-market"),
        ("cut infrastructure cost by 30%", "cost"),
        ("reduce total cost of ownership", "cost"),
        ("scale independently during peak sales events", "scalability"),
        ("handle 10x traffic growth", "scalability"),
        ("improve resilience and disaster recovery", "resilience"),
        ("increase uptime", "resilience"),
        ("meet new regulatory reporting obligations", "compliance"),
        ("enable real-time risk analytics", "analytics"),
        ("adopt managed cloud database to remove DBA on-call burden", "talent"),
        ("stop losing engineers to legacy maintenance", "talent"),
    ],
)
def test_each_driver_category_is_recognised(make_profile, narrator, driver, category):
    finding = _run(make_profile, narrator, [driver])
    assert len(finding.assessments) == 1
    assert finding.assessments[0].category == category, driver


def test_an_unclassifiable_driver_is_reported_not_dropped(make_profile, narrator):
    """Silently dropping a driver would make the report claim full coverage of
    the business case while ignoring part of it."""
    finding = _run(make_profile, narrator, ["make the logo bigger"])
    assert finding.unclassified_drivers == ["make the logo bigger"]
    assert len(finding.assessments) == 1
    assert finding.assessments[0].category == "unclassified"


def test_every_declared_driver_appears_in_the_assessment(make_profile, narrator):
    drivers = ["cut cost by 30%", "ship faster", "make the logo bigger"]
    finding = _run(make_profile, narrator, drivers)
    assert [a.driver for a in finding.assessments] == drivers


def test_no_declared_drivers_produces_an_empty_assessment_not_a_crash(make_profile, narrator):
    finding = _run(make_profile, narrator, [])
    assert finding.assessments == []
    assert finding.unmet_drivers == []
    assert finding.unclassified_drivers == []
    assert finding.summary.strip()


def test_duplicate_drivers_are_assessed_once(make_profile, narrator):
    """Review Focus item 3. A driver listed twice must not double-count, which
    would overstate how much of the business case a pattern delivers."""
    finding = _run(make_profile, narrator, ["cut cost by 30%", "cut cost by 30%"])
    assert len(finding.assessments) == 1


# --- the pattern-delivery contradiction -----------------------------------


def test_rehost_cannot_deliver_time_to_market(make_profile, narrator):
    """The motivating case: rehosting moves a system without changing how it is
    built or released, so a cadence goal is not delivered. A roadmap that
    claims otherwise is selling something it does not have."""
    driver = "reduce time-to-market for new products from 6 months to 6 weeks"
    finding = _run(make_profile, narrator, [driver], MigrationPattern.REHOST)
    assert finding.assessments[0].delivered is False
    assert driver in finding.unmet_drivers


def test_refactor_does_deliver_time_to_market(make_profile, narrator):
    driver = "reduce time-to-market for new products from 6 months to 6 weeks"
    finding = _run(make_profile, narrator, [driver], MigrationPattern.REFACTOR)
    assert finding.assessments[0].delivered is True
    assert finding.unmet_drivers == []


def test_rehost_does_deliver_infrastructure_cost(make_profile, narrator):
    """Rehosting is not useless -- it does capture infrastructure savings. The
    agent has to discriminate, not simply mark rehost as bad."""
    finding = _run(make_profile, narrator, ["cut infrastructure cost by 30%"], MigrationPattern.REHOST)
    assert finding.assessments[0].delivered is True


@pytest.mark.parametrize(
    "pattern,driver,delivered",
    [
        (MigrationPattern.REHOST, "enable real-time risk analytics", False),
        (MigrationPattern.REFACTOR, "enable real-time risk analytics", True),
        (MigrationPattern.REPLATFORM, "remove DBA on-call burden", True),
        (MigrationPattern.REHOST, "remove DBA on-call burden", False),
        (MigrationPattern.RETIRE, "cut infrastructure cost by 30%", True),
        (MigrationPattern.RETAIN, "ship features faster", False),
    ],
)
def test_delivery_matrix(make_profile, narrator, pattern, driver, delivered):
    finding = _run(make_profile, narrator, [driver], pattern)
    assert finding.assessments[0].delivered is delivered


def test_an_unclassified_driver_is_never_claimed_as_delivered(make_profile, narrator):
    """The agent must not assert that a goal it did not understand will be met."""
    finding = _run(make_profile, narrator, ["make the logo bigger"])
    assert finding.assessments[0].delivered is False
    assert "make the logo bigger" in finding.unmet_drivers


# --- KPIs and phases ------------------------------------------------------


def test_a_delivered_driver_gets_a_measurable_kpi_and_a_phase(make_profile, narrator):
    """A business case without a measure is an aspiration; the point of this
    agent is to make each driver checkable after the fact."""
    finding = _run(make_profile, narrator, ["cut infrastructure cost by 30%"])
    assessment = finding.assessments[0]
    assert assessment.kpi.strip()
    assert assessment.first_observable_phase.strip()


def test_an_undeliverable_driver_gets_no_phase_promise(make_profile, narrator):
    finding = _run(
        make_profile, narrator, ["ship features faster"], MigrationPattern.REHOST
    )
    assert finding.assessments[0].first_observable_phase == "not delivered by this pattern"


def test_the_unmet_driver_count_reaches_the_prose(make_profile, narrator):
    finding = _run(
        make_profile,
        narrator,
        ["ship features faster", "enable real-time analytics"],
        MigrationPattern.REHOST,
    )
    assert len(finding.unmet_drivers) == 2
    assert finding.summary.strip()


def test_classification_is_case_and_punctuation_insensitive(make_profile, narrator):
    for spelling in ["Cut Infrastructure COST by 30%", "cut infrastructure cost!", "COST reduction"]:
        finding = _run(make_profile, narrator, [spelling])
        assert finding.assessments[0].category == "cost", spelling
