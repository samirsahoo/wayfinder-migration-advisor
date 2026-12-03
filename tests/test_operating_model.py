"""Operating model agent tests.

A migration plan that names services but not the teams who will run them is
half a plan. This agent sizes the delivery organisation from the architecture.
"""

from __future__ import annotations

import math

import pytest

from wayfinder.agents import operating_model
from wayfinder.models import (
    ArchitectureRecommendation,
    Constraints,
    CurrentStack,
    DiscoveryFinding,
    MigrationPattern,
)


def _architecture(service_count: int) -> ArchitectureRecommendation:
    return ArchitectureRecommendation(
        target_cloud="AWS",
        migration_pattern=MigrationPattern.REFACTOR,
        candidate_services=[f"svc-{i}" for i in range(service_count)],
        well_architected_notes={},
        summary="",
    )


def _discovery(signals=()) -> DiscoveryFinding:
    return DiscoveryFinding(
        readiness_score=50, complexity_signals=list(signals), dependency_risks=[], summary=""
    )


def _run(make_profile, narrator, services=3, signals=(), **profile_kwargs):
    return operating_model.run(
        make_profile(**profile_kwargs), _discovery(signals), _architecture(services), narrator
    )


# --- squad sizing ---------------------------------------------------------


@pytest.mark.parametrize(
    "services,squads",
    [(0, 1), (1, 1), (2, 1), (3, 1), (4, 2), (6, 2), (7, 3), (9, 3), (10, 4)],
)
def test_squad_count_is_one_per_three_services_with_a_floor_of_one(
    make_profile, narrator, services, squads
):
    finding = _run(make_profile, narrator, services=services)
    assert finding.squad_count == squads


def test_no_services_still_needs_at_least_one_squad(make_profile, narrator):
    """A programme with nobody assigned to it is not a programme."""
    assert _run(make_profile, narrator, services=0).squad_count >= 1


@pytest.mark.parametrize("services", [1, 5, 11, 40])
def test_squad_count_matches_the_documented_ratio(make_profile, narrator, services):
    finding = _run(make_profile, narrator, services=services)
    assert finding.squad_count == max(1, math.ceil(services / 3))


# --- topology -------------------------------------------------------------


def test_stream_aligned_squads_are_always_present(make_profile, narrator):
    assert "stream-aligned" in _run(make_profile, narrator, services=1).topology


@pytest.mark.parametrize("services,expect_platform", [(3, False), (6, False), (7, True), (12, True)])
def test_a_platform_team_appears_only_above_two_squads(
    make_profile, narrator, services, expect_platform
):
    """Below three squads a platform team is overhead; above it, shared
    concerns stop fitting inside the stream-aligned squads."""
    topology = _run(make_profile, narrator, services=services).topology
    assert ("platform" in topology) is expect_platform


def test_an_enabling_team_appears_when_the_stack_uses_a_legacy_language(make_profile, narrator):
    """Squads are unlikely to already know COBOL or PL/SQL, so the plan has to
    name who will bridge that gap rather than assuming it away."""
    topology = _run(
        make_profile, narrator, signals=["legacy language in use: COBOL"]
    ).topology
    assert "enabling" in topology


def test_no_enabling_team_when_the_stack_is_modern(make_profile, narrator):
    assert "enabling" not in _run(make_profile, narrator, signals=[]).topology


def test_an_end_of_life_framework_alone_does_not_require_an_enabling_team(
    make_profile, narrator
):
    """The gap this covers is unfamiliar languages. A dated framework in a
    language the team knows is ordinary refactoring work."""
    topology = _run(
        make_profile, narrator, signals=["end-of-life framework: Struts"]
    ).topology
    assert "enabling" not in topology


# --- skills gap -----------------------------------------------------------


def test_legacy_languages_and_frameworks_are_named_as_the_skills_gap(make_profile, narrator):
    finding = _run(
        make_profile,
        narrator,
        current_stack=CurrentStack(
            languages=["COBOL", "Java"],
            frameworks=["Struts", "Spring Boot"],
            integration=["REST"],
        ),
    )
    assert "COBOL" in finding.skills_gap
    assert "Struts" in finding.skills_gap


def test_modern_stack_elements_are_not_reported_as_a_gap(make_profile, narrator):
    """Naming Java and Spring Boot as a skills gap would make the whole list
    noise that a reader learns to skip."""
    finding = _run(
        make_profile,
        narrator,
        current_stack=CurrentStack(
            languages=["COBOL", "Java"],
            frameworks=["Struts", "Spring Boot"],
            integration=["REST"],
        ),
    )
    assert "Java" not in finding.skills_gap
    assert "Spring Boot" not in finding.skills_gap


def test_a_fully_modern_stack_reports_no_skills_gap(make_profile, narrator):
    assert _run(make_profile, narrator).skills_gap == []


# --- on-call model --------------------------------------------------------


@pytest.mark.parametrize(
    "sla,expected",
    [
        (None, "business-hours"),
        ("99%", "business-hours"),
        ("99.5%", "extended"),
        ("99.9%", "follow-the-sun"),
        ("99.95%", "follow-the-sun"),
        ("99.99%", "follow-the-sun"),
    ],
)
def test_on_call_model_follows_the_stated_sla(make_profile, narrator, sla, expected):
    """An SLA the staffing model cannot support is a commitment that will be
    missed, so the plan has to state the rota the SLA implies."""
    finding = _run(
        make_profile, narrator, constraints=Constraints(regulatory=["SOX"], uptime_sla=sla)
    )
    assert finding.on_call_model == expected


# --- output shape ---------------------------------------------------------


def test_the_finding_carries_narrated_prose(make_profile, narrator):
    assert _run(make_profile, narrator).summary.strip()


def test_topology_entries_are_unique(make_profile, narrator):
    topology = _run(
        make_profile, narrator, services=12, signals=["legacy language in use: COBOL"]
    ).topology
    assert len(topology) == len(set(topology))


# --- review minor 1: the SLA scale was inverted at the top end ------------


@pytest.mark.parametrize("sla", ["100%", "100", "99.999%", "99.99%", "99.95%", "99.9%"])
def test_a_strict_sla_requires_round_the_clock_cover(sla):
    """Substring matching made "100%" fall through to `business-hours`, so the
    strictest possible SLA received the weakest cover -- weaker than 99.99% --
    in a report whose section 7 simultaneously said that same SLA "leaves no
    usable cutover window"."""
    from wayfinder.agents.operating_model import _on_call_model

    assert _on_call_model(sla) == "follow-the-sun", sla


@pytest.mark.parametrize("sla", ["99.5%", "99.8%", "99.75%"])
def test_a_middling_sla_requires_extended_cover(sla):
    from wayfinder.agents.operating_model import _on_call_model

    assert _on_call_model(sla) == "extended", sla


@pytest.mark.parametrize("sla", ["99.0%", "98%", "95%", "90%", None, "", "best effort"])
def test_a_relaxed_or_absent_sla_gets_business_hours(sla):
    from wayfinder.agents.operating_model import _on_call_model

    assert _on_call_model(sla) == "business-hours", sla


def test_the_on_call_model_is_monotonic_in_the_sla():
    """A stricter SLA must never produce weaker cover. The inverted scale is
    exactly what a monotonicity check catches and a case list does not."""
    from wayfinder.agents.operating_model import _on_call_model

    rank = {"business-hours": 0, "extended": 1, "follow-the-sun": 2}
    ladder = ["90%", "95%", "99.0%", "99.5%", "99.8%", "99.9%", "99.99%", "100%"]
    ranks = [rank[_on_call_model(s)] for s in ladder]
    assert ranks == sorted(ranks), dict(zip(ladder, ranks))
