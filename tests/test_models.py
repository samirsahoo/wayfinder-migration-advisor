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


def test_the_negative_scale_bound_is_now_enforced():
    """This test replaces a characterization test that asserted the opposite.

    That test pinned `Scale(daily_transactions=-5, peak_tps=-1, users=-100)` as
    accepted, and deferred the fix on the stated grounds that "tightening
    `Scale` itself would move a documented number". That reason was false -- no
    example profile carries a negative or zero scale value, so the bound moves
    nothing. The review caught the bad reasoning; the bound is now in place and
    `test_every_example_profile_still_validates` proves the goldens are safe.
    """
    with pytest.raises(ValidationError):
        Scale(daily_transactions=-5, peak_tps=-1, users=-100)


# --- Review Focus item 4: zero and negative scale -------------------------
#
# The earlier characterization test deferred this on the grounds that
# "tightening Scale itself would move a documented number". That reason was
# false: no example profile has a negative or zero scale value, so bounding the
# fields moves nothing. Recorded as a ruling and fixed.


@pytest.mark.parametrize("field", ["daily_transactions", "peak_tps", "users"])
def test_a_negative_scale_value_is_refused(field):
    """A sign typo on `peak_tps: 1800` silently produced a DIFFERENT roadmap:
    -1800 fails every `> 500` comparison, so the load-test dependency risk and
    the read-replica service both vanish, readiness goes UP, the service split
    shrinks and the cost tier can fall. Nothing was printed."""
    with pytest.raises(ValidationError):
        Scale(**{field: -1})


def test_a_wildly_negative_transaction_count_is_refused():
    """It classified as data volume class S, the smallest."""
    with pytest.raises(ValidationError):
        Scale(daily_transactions=-999_999_999)


@pytest.mark.parametrize("field", ["daily_transactions", "peak_tps", "users"])
def test_zero_is_accepted_as_a_genuine_value(field):
    """Zero is meaningful -- a system with no recorded traffic yet -- so it is
    bounded at `ge=0`, not `gt=0`."""
    assert getattr(Scale(**{field: 0}), field) == 0


def test_every_example_profile_still_validates():
    """The bound is only safe if no shipped profile relies on a negative."""
    import yaml
    from pathlib import Path

    from wayfinder.models import SystemProfile

    for path in sorted((Path(__file__).parent.parent / "examples").glob("*.yaml")):
        SystemProfile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
