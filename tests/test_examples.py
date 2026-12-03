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
