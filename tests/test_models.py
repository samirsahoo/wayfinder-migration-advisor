"""Validation and invariant tests for the typed domain model.

The README's claim is that agents "cannot silently pass malformed data to each
other". These tests are what makes that claim checkable.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from wayfinder.models import (
    CostTier,
    DiscoveryFinding,
    MigrationPattern,
    RiskComplianceFinding,
    RiskFinding,
    RiskSeverity,
    Scale,
    SystemProfile,
)


def _finding(score: int) -> DiscoveryFinding:
    return DiscoveryFinding(
        readiness_score=score, complexity_signals=[], dependency_risks=[], summary=""
    )


@pytest.mark.parametrize("score", [0, 1, 50, 99, 100])
def test_readiness_score_accepts_the_whole_documented_range(score):
    assert _finding(score).readiness_score == score


@pytest.mark.parametrize("score", [-1, 101, -100, 1000])
def test_readiness_score_rejects_values_outside_zero_to_one_hundred(score):
    with pytest.raises(ValidationError):
        _finding(score)


def _risk(severity: RiskSeverity) -> RiskFinding:
    return RiskFinding(id="X-01", description="d", severity=severity, mitigation="m")


def test_has_critical_is_true_only_when_a_critical_risk_is_present():
    assert RiskComplianceFinding(risks=[_risk(RiskSeverity.CRITICAL)], summary="").has_critical
    lesser = [_risk(RiskSeverity.LOW), _risk(RiskSeverity.MEDIUM), _risk(RiskSeverity.HIGH)]
    assert not RiskComplianceFinding(risks=lesser, summary="").has_critical


def test_has_critical_is_false_for_an_empty_risk_register():
    assert not RiskComplianceFinding(risks=[], summary="").has_critical


@pytest.mark.parametrize("enum_cls", [MigrationPattern, RiskSeverity, CostTier])
def test_every_enum_member_round_trips_through_validation(enum_cls):
    """Each member must survive serialization, because the checkpointer
    round-trips these through the governance interrupt."""
    for member in enum_cls:
        assert enum_cls(member.value) is member


def test_all_six_migration_patterns_exist():
    """The controlled vocabulary is the "6 R's"; a missing member would make
    the report's pattern field incomparable across runs."""
    assert {p.value for p in MigrationPattern} == {
        "rehost",
        "replatform",
        "refactor",
        "repurchase",
        "retain",
        "retire",
    }


def test_profile_requires_a_name():
    with pytest.raises(ValidationError):
        SystemProfile()


def test_scale_currently_accepts_negative_values():
    """Characterizes CURRENT behaviour, which is wrong.

    `Scale` has no lower bound, so a negative peak TPS validates and flows into
    the discovery threshold comparison and the data-volume class. This is
    Review Focus item 4; Task 8 makes the data-migration agent handle it without
    raising. Tightening `Scale` itself would move a documented number, so it is
    deliberately out of Stage A. If this test ever fails, the bound was added --
    update it rather than reverting the bound.
    """
    s = Scale(daily_transactions=-5, peak_tps=-1, users=-100)
    assert (s.daily_transactions, s.peak_tps, s.users) == (-5, -1, -100)
