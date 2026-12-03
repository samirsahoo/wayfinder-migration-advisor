"""Golden tests for the shipped example profiles.

Every number asserted here is quoted in README.md. They are pinned before any
Stage A change so that a heuristic edit which moves a documented number fails
immediately, rather than silently making the README wrong.

Source of truth: the design doc's section 6 baseline table,
docs/superpowers/specs/2026-12-03-wayfinder-skills-and-tests-design.md
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from wayfinder.models import SystemProfile

# Declared here rather than imported from conftest: `parametrize` runs at
# collection time, so this cannot be a fixture, and importing from conftest
# would require making `tests/` a package.
EXAMPLES_DIR = Path(__file__).parent.parent / "examples"

# Both shipped example profiles carry a CRITICAL risk (PCI DSS), and the
# governance gate now refuses to approve one without a documented reviewer
# note. Tests that only need a successful approval supply one here.
APPROVE = {"status": "approved", "note": "test reviewer: CRITICAL risk reviewed and accepted"}


def load_profile(path: Path) -> SystemProfile:
    return SystemProfile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def test_trading_platform_golden(run_graph, trading_profile):
    s = run_graph(trading_profile, APPROVE)

    assert s["discovery"].readiness_score == 5
    assert len(s["discovery"].complexity_signals) == 8
    assert len(s["discovery"].dependency_risks) == 3

    assert s["architecture"].migration_pattern.value == "refactor"
    assert s["architecture"].target_cloud == (
        "AWS (primary) with IBM Cloud for the data-residency-constrained region(s)"
    )
    assert len(s["architecture"].candidate_services) == 7

    assert [(r.id, r.severity.value) for r in s["risk"].risks] == [
        ("REG-01", "high"),
        ("REG-02", "critical"),
        ("REG-03", "high"),
        ("OPS-01", "medium"),
    ]

    assert s["cost"].cost_tier.value == "XL"
    assert s["cost"].estimated_duration_months == 14
    assert s["cost"].projected_efficiency_gain_pct == 45

    assert s["escalated"] is True
    assert [p.duration_weeks for p in s["report"].phases] == [8, 31, 8, 9]


def test_retail_platform_golden(run_graph, retail_profile):
    s = run_graph(retail_profile, APPROVE)

    assert s["discovery"].readiness_score == 82
    assert len(s["discovery"].complexity_signals) == 1
    assert len(s["discovery"].dependency_risks) == 1

    assert s["architecture"].migration_pattern.value == "replatform"
    assert s["architecture"].target_cloud == "AWS"
    assert len(s["architecture"].candidate_services) == 4

    assert [(r.id, r.severity.value) for r in s["risk"].risks] == [("REG-01", "critical")]

    assert s["cost"].cost_tier.value == "L"
    assert s["cost"].estimated_duration_months == 9
    assert s["cost"].projected_efficiency_gain_pct == 18

    assert s["escalated"] is True
    assert [p.duration_weeks for p in s["report"].phases] == [5, 20, 5, 6]


def test_phase_weeks_sum_to_the_estimated_duration(run_graph, trading_profile, retail_profile):
    """The roadmap must account for the whole programme, with nothing lost to
    rounding -- a plan whose phases sum to less than its own estimate is the
    kind of error a reviewer would catch and lose trust over."""
    for profile in (trading_profile, retail_profile):
        s = run_graph(profile, APPROVE)
        weeks = sum(p.duration_weeks for p in s["report"].phases)
        assert weeks == s["cost"].estimated_duration_months * 4


@pytest.mark.parametrize("path", sorted(EXAMPLES_DIR.glob("*.yaml")), ids=lambda p: p.name)
def test_every_example_yaml_is_a_valid_profile(path):
    profile = load_profile(path)
    assert isinstance(profile, SystemProfile)
    assert profile.name.strip(), f"{path.name} declares an empty name"


def test_examples_directory_holds_the_documented_profiles():
    names = {p.name for p in EXAMPLES_DIR.glob("*.yaml")}
    assert {"legacy_trading_platform.yaml", "retail_order_platform.yaml"} <= names


def test_internal_reporting_tool_golden(run_graph):
    """The non-escalating example. Every value below was derived by hand from
    the heuristics before being pinned:

    - 0 complexity signals: Go and Gin are not legacy, the deployment is not
      on-premises, and REST is not a tightly-coupled channel.
    - 1 dependency risk: the declared change window. Note this is the Stage A
      inconsistency recorded in spec 13.2 -- discovery flags ANY declared
      window, including this plainly permissive one, while the data-migration
      agent correctly reads it as permissive. Stage B fixes discovery.
    - 94/100 = 100 - 6, with no unscoped-compliance deduction since SOX is
      declared. Not floored.
    - replatform: 94 >= 75.
    - 3 services: gateway, domain service, one REST adapter; no read replica
      because 40 TPS is below the 500 threshold.
    - 1 MEDIUM risk: SOX. "99.0%" does not contain "99.9", so no error-budget
      risk fires.
    - S / 2 months: 1 complexity point (one dependency risk, no signals, no
      high or critical risks).
    - 15% efficiency: 100 - 94 = 6, clamped up to the floor of 15.
    """
    profile = load_profile(EXAMPLES_DIR / "internal_reporting_tool.yaml")
    s = run_graph(profile, APPROVE)

    assert s["discovery"].readiness_score == 94
    assert s["discovery"].raw_score == 94
    assert s["discovery"].score_floored is False
    assert len(s["discovery"].complexity_signals) == 0
    assert len(s["discovery"].dependency_risks) == 1

    assert s["architecture"].migration_pattern.value == "replatform"
    assert s["architecture"].target_cloud == "AWS"
    assert len(s["architecture"].candidate_services) == 3

    assert [(r.id, r.severity.value) for r in s["risk"].risks] == [("REG-01", "medium")]
    assert s["risk"].has_critical is False
    assert s["escalated"] is False

    assert s["cost"].cost_tier.value == "S"
    assert s["cost"].estimated_duration_months == 2
    assert s["cost"].projected_efficiency_gain_pct == 15
    assert [p.duration_weeks for p in s["report"].phases] == [2, 4, 1, 1]

    assert s["data_migration"].end_of_support is False
    assert s["data_migration"].mechanism.value == "dump_restore"
    assert s["operating_model"].squad_count == 1
    assert s["operating_model"].on_call_model == "business-hours"


def test_the_example_set_demonstrates_escalation_both_ways(run_graph):
    """The README claims the tool discriminates. With only the two original
    profiles it could not be shown: both declare PCI DSS, so both escalate."""
    outcomes = {}
    for name in (
        "legacy_trading_platform.yaml",
        "retail_order_platform.yaml",
        "internal_reporting_tool.yaml",
    ):
        s = run_graph(load_profile(EXAMPLES_DIR / name), APPROVE)
        outcomes[name] = s["escalated"]
    assert outcomes["legacy_trading_platform.yaml"] is True
    assert outcomes["retail_order_platform.yaml"] is True
    assert outcomes["internal_reporting_tool.yaml"] is False


def test_the_examples_span_more_than_one_migration_pattern(run_graph):
    """A set of examples that all get the same recommendation demonstrates
    nothing about the tool's judgement."""
    patterns = set()
    for name in (
        "legacy_trading_platform.yaml",
        "retail_order_platform.yaml",
        "internal_reporting_tool.yaml",
    ):
        s = run_graph(load_profile(EXAMPLES_DIR / name), APPROVE)
        patterns.add(s["architecture"].migration_pattern.value)
    assert len(patterns) >= 2
    assert "refactor" in patterns and "replatform" in patterns


def test_the_non_escalating_example_is_not_named_for_a_commodity_capability(run_graph):
    """Spec 12.4 in practice: if the system were named "Internal Reporting
    Tool", every component would contain "reporting" and the whole system would
    classify as repurchase."""
    profile = load_profile(EXAMPLES_DIR / "internal_reporting_tool.yaml")
    s = run_graph(profile, APPROVE)
    patterns = set(s["architecture"].component_patterns.values())
    assert patterns == {s["architecture"].migration_pattern}
