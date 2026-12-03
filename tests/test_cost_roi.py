"""Cost & ROI agent tests.

Effort sizing is driven by a complexity-point total:
    2 * complexity_signals + dependency_risks + 3 * critical + 1 * high
Tests drive that total directly with synthetic findings so each tier boundary
is hit exactly, rather than by reverse-engineering a profile that happens to
land there.
"""

from __future__ import annotations

import pytest

from wayfinder.agents import cost_roi
from wayfinder.models import DiscoveryFinding, RiskComplianceFinding, RiskFinding, RiskSeverity


def _discovery(score: int = 50, dependency_risks: int = 0) -> DiscoveryFinding:
    return DiscoveryFinding(
        readiness_score=score,
        complexity_signals=[],
        dependency_risks=[f"risk {i}" for i in range(dependency_risks)],
        summary="",
    )


def _risks(**counts) -> RiskComplianceFinding:
    risks = []
    for severity, n in counts.items():
        for i in range(n):
            risks.append(
                RiskFinding(
                    id=f"{severity[:3].upper()}-{i:02d}",
                    description="d",
                    severity=RiskSeverity(severity),
                    mitigation="m",
                )
            )
    return RiskComplianceFinding(risks=risks, summary="")


# --- tier boundaries ------------------------------------------------------


@pytest.mark.parametrize(
    "points,tier,months",
    [
        (0, "S", 2),
        (2, "S", 2),
        (3, "M", 4),
        (5, "M", 4),
        (6, "L", 9),
        (9, "L", 9),
        (10, "XL", 14),
        (30, "XL", 14),
    ],
)
def test_effort_tier_boundaries(make_profile, narrator, points, tier, months):
    finding = cost_roi.run(make_profile(), _discovery(dependency_risks=points), _risks(), narrator)
    assert (finding.cost_tier.value, finding.estimated_duration_months) == (tier, months)


def test_a_complexity_signal_counts_double_a_dependency_risk(make_profile, narrator):
    """One signal is 2 points, so a single signal alone cannot leave tier S,
    but two signals (4 points) must reach M."""
    two_signals = DiscoveryFinding(
        readiness_score=50,
        complexity_signals=["a", "b"],
        dependency_risks=[],
        summary="",
    )
    finding = cost_roi.run(make_profile(), two_signals, _risks(), narrator)
    assert finding.cost_tier.value == "M"


def test_a_critical_risk_counts_triple_a_high_risk(make_profile, narrator):
    critical = cost_roi.run(make_profile(), _discovery(), _risks(critical=1), narrator)
    high = cost_roi.run(make_profile(), _discovery(), _risks(high=1), narrator)
    assert critical.cost_tier.value == "M"  # 3 points
    assert high.cost_tier.value == "S"  # 1 point


@pytest.mark.parametrize("severity", ["low", "medium"])
def test_low_and_medium_risks_do_not_affect_sizing(make_profile, narrator, severity):
    """Only high and critical risks carry effort weight. A profile whose risks
    are all advisory must still size as S."""
    finding = cost_roi.run(make_profile(), _discovery(), _risks(**{severity: 5}), narrator)
    assert finding.cost_tier.value == "S"


# --- efficiency gain ------------------------------------------------------


@pytest.mark.parametrize(
    "readiness,expected",
    [(100, 15), (90, 15), (85, 15), (84, 16), (70, 30), (56, 44), (55, 45), (5, 45), (0, 45)],
)
def test_efficiency_gain_is_clamped_between_fifteen_and_forty_five(
    make_profile, narrator, readiness, expected
):
    """Gain tracks the gap to cloud-native (100 - readiness) but is clamped at
    both ends, so neither a pristine system nor a total legacy one produces an
    unbelievable number."""
    finding = cost_roi.run(make_profile(), _discovery(score=readiness), _risks(), narrator)
    assert finding.projected_efficiency_gain_pct == expected


def test_tco_note_is_present_and_mentions_dual_running(make_profile, narrator):
    finding = cost_roi.run(make_profile(), _discovery(), _risks(), narrator)
    assert "dual-running" in finding.three_year_tco_note
    assert finding.summary.strip()
