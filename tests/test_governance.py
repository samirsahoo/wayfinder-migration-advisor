"""Governance agent tests: roadmap synthesis and the top-risk ordering.

The governance agent is the one that produces what a human reads, so its
arithmetic has to hold -- a roadmap whose phases do not add up to its own
estimate is the kind of error that costs a reviewer's trust in every other
number on the page.
"""

from __future__ import annotations

import pytest

from wayfinder.agents import governance
from wayfinder.models import (
    ArchitectureRecommendation,
    CostRoiFinding,
    CostTier,
    DiscoveryFinding,
    GovernanceDecision,
    MigrationPattern,
    RiskComplianceFinding,
    RiskFinding,
    RiskSeverity,
)

# The only durations _size_effort can produce, from cost_roi._size_effort.
REACHABLE_MONTHS = [2, 4, 9, 14]


def _architecture(pattern=MigrationPattern.REFACTOR, services=("svc-a", "svc-b")):
    return ArchitectureRecommendation(
        target_cloud="AWS",
        migration_pattern=pattern,
        candidate_services=list(services),
        well_architected_notes={"Security": "note"},
        summary="",
    )


def _cost(months: int, tier=CostTier.L):
    return CostRoiFinding(
        cost_tier=tier,
        estimated_duration_months=months,
        three_year_tco_note="note",
        projected_efficiency_gain_pct=30,
        summary="",
    )


def _risk(severity: str, idx: int = 1) -> RiskFinding:
    return RiskFinding(
        id=f"R-{idx:02d}", description=f"{severity} risk", severity=RiskSeverity(severity),
        mitigation="m",
    )


# --- phase arithmetic -----------------------------------------------------


@pytest.mark.parametrize("months", REACHABLE_MONTHS)
def test_phase_weeks_sum_to_the_whole_programme(months):
    """For every duration the cost agent can actually produce, the four phases
    must account for the entire estimate with nothing lost to rounding."""
    phases = governance.build_phases(_architecture(), _cost(months))
    assert sum(p.duration_weeks for p in phases) == months * 4


@pytest.mark.parametrize("months", range(2, 25))
def test_phase_weeks_sum_correctly_for_every_duration_from_two_months(months):
    phases = governance.build_phases(_architecture(), _cost(months))
    assert sum(p.duration_weeks for p in phases) == months * 4


def test_a_one_month_programme_over_allocates_because_of_the_phase_floors():
    """Characterizes a real but UNREACHABLE defect.

    The per-phase minimums are 2 + 2 + 1 + 1 = 6 weeks, which exceeds the 4
    weeks a one-month estimate allows, so the phases sum to 6 rather than 4.
    `cost_roi._size_effort` only ever returns 2, 4, 9 or 14 months, so the graph
    can never reach this -- but `build_phases` is callable directly. Recorded
    rather than fixed because Stage A may not move a documented number and this
    one is unreachable from any profile. If the tiers ever gain a 1-month
    option, this test is the warning.
    """
    phases = governance.build_phases(_architecture(), _cost(1))
    assert [p.duration_weeks for p in phases] == [2, 2, 1, 1]
    assert sum(p.duration_weeks for p in phases) == 6 != 4


@pytest.mark.parametrize("months", REACHABLE_MONTHS)
def test_every_phase_lasts_at_least_one_week(months):
    phases = governance.build_phases(_architecture(), _cost(months))
    assert all(p.duration_weeks >= 1 for p in phases)


@pytest.mark.parametrize("months", REACHABLE_MONTHS)
def test_there_are_always_four_named_phases_with_exit_criteria(months):
    phases = governance.build_phases(_architecture(), _cost(months))
    assert len(phases) == 4
    assert [p.name for p in phases][0] == "Discovery & Landing Zone"
    assert [p.name for p in phases][-1] == "Stabilize & Decommission"
    assert all(p.exit_criteria for p in phases), "a phase with no exit criteria cannot be signed off"
    assert all(p.goal.strip() for p in phases)


def test_the_build_phase_names_the_pattern_and_the_services():
    phases = governance.build_phases(
        _architecture(MigrationPattern.REHOST, ("alpha-svc", "beta-svc")), _cost(9)
    )
    build = phases[1]
    assert "rehost" in build.name
    assert "alpha-svc" in build.goal and "beta-svc" in build.goal


def test_the_build_phase_is_the_longest():
    """Build is weighted at 55% of the programme; if another phase ever
    overtakes it the weighting has been broken."""
    phases = governance.build_phases(_architecture(), _cost(14))
    assert phases[1].duration_weeks == max(p.duration_weeks for p in phases)


# --- top risks ------------------------------------------------------------


def _report(risks):
    return governance.run(
        profile=_profile_stub(),
        discovery=DiscoveryFinding(
            readiness_score=50, complexity_signals=[], dependency_risks=[], summary=""
        ),
        architecture=_architecture(),
        risk=RiskComplianceFinding(risks=risks, summary=""),
        cost=_cost(9),
        human_decision=GovernanceDecision(status="approved"),
    )


def _profile_stub():
    from wayfinder.models import SystemProfile

    return SystemProfile(name="Stub System")


def test_top_risks_are_ordered_most_severe_first():
    risks = [
        _risk("low", 1),
        _risk("critical", 2),
        _risk("medium", 3),
        _risk("high", 4),
    ]
    severities = [r.severity.value for r in _report(risks).top_risks]
    assert severities == ["critical", "high", "medium", "low"]


def test_top_risks_are_capped_at_five():
    risks = [_risk("high", i) for i in range(7)]
    assert len(_report(risks).top_risks) == 5


def test_top_risks_keeps_the_most_severe_when_it_truncates():
    """Truncation must never drop a critical finding in favour of a low one."""
    risks = [_risk("low", i) for i in range(6)] + [_risk("critical", 99)]
    top = _report(risks).top_risks
    assert len(top) == 5
    assert top[0].severity.value == "critical"


def test_an_empty_risk_register_produces_an_empty_top_risks_list():
    assert _report([]).top_risks == []


# --- executive summary ----------------------------------------------------


def test_executive_summary_counts_criticals_correctly():
    risks = [_risk("critical", 1), _risk("critical", 2), _risk("high", 3)]
    summary = _report(risks).executive_summary
    assert "3 risk(s) identified" in summary
    assert "(2 critical)" in summary


def test_executive_summary_reports_zero_criticals_when_there_are_none():
    summary = _report([_risk("medium", 1)]).executive_summary
    assert "(0 critical)" in summary


def test_executive_summary_names_the_system_and_the_pattern():
    summary = _report([]).executive_summary
    assert "Stub System" in summary
    assert "refactor" in summary


def test_the_human_decision_is_carried_through_untouched():
    """The governance agent must not be able to alter the reviewer's verdict."""
    decision = GovernanceDecision(status="changes_requested", reviewer_note="Need a DR plan")
    report = governance.run(
        profile=_profile_stub(),
        discovery=DiscoveryFinding(
            readiness_score=50, complexity_signals=[], dependency_risks=[], summary=""
        ),
        architecture=_architecture(),
        risk=RiskComplianceFinding(risks=[], summary=""),
        cost=_cost(9),
        human_decision=decision,
    )
    assert report.governance.status == "changes_requested"
    assert report.governance.reviewer_note == "Need a DR plan"
