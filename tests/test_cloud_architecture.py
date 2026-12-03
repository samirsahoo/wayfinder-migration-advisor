"""Cloud architecture agent tests.

The pattern choice is the single most consequential output of the whole tool --
it decides what the programme actually does -- so every threshold is tested from
both sides.
"""

from __future__ import annotations

import pytest

from wayfinder.agents import cloud_architecture
from wayfinder.models import Constraints, CurrentStack, DiscoveryFinding, MigrationPattern, Scale

PILLARS = [
    "Operational Excellence",
    "Security",
    "Reliability",
    "Performance Efficiency",
    "Cost Optimization",
]


def _discovery(score: int, signals=()) -> DiscoveryFinding:
    return DiscoveryFinding(
        readiness_score=score,
        complexity_signals=list(signals),
        dependency_risks=[],
        summary="",
    )


# --- pattern thresholds ---------------------------------------------------


@pytest.mark.parametrize(
    "score,expected",
    [
        (100, MigrationPattern.REPLATFORM),
        (76, MigrationPattern.REPLATFORM),
        (75, MigrationPattern.REPLATFORM),
        (74, MigrationPattern.REFACTOR),
        (46, MigrationPattern.REFACTOR),
        (45, MigrationPattern.REFACTOR),
    ],
)
def test_pattern_thresholds_at_seventy_five_and_forty_five(make_profile, narrator, score, expected):
    rec = cloud_architecture.run(make_profile(), _discovery(score), narrator)
    assert rec.migration_pattern is expected


def test_below_forty_five_a_clean_stack_is_rehosted(make_profile, narrator):
    rec = cloud_architecture.run(make_profile(), _discovery(44), narrator)
    assert rec.migration_pattern is MigrationPattern.REHOST


def test_below_forty_five_an_end_of_life_framework_forces_a_refactor(make_profile, narrator):
    """Rehosting a system onto an end-of-life framework just moves the problem,
    so the end-of-life signal overrides the low-readiness rehost default."""
    rec = cloud_architecture.run(
        make_profile(), _discovery(44, ["end-of-life framework: Struts"]), narrator
    )
    assert rec.migration_pattern is MigrationPattern.REFACTOR


def test_a_legacy_language_signal_alone_does_not_force_a_refactor(make_profile, narrator):
    """Only the end-of-life signal has the override; this pins that the match is
    on that specific signal text and not on "any signal"."""
    rec = cloud_architecture.run(
        make_profile(), _discovery(44, ["legacy language in use: COBOL"]), narrator
    )
    assert rec.migration_pattern is MigrationPattern.REHOST


# --- target cloud ---------------------------------------------------------


@pytest.mark.parametrize("residency", [None, "", "EU", "US", "India"])
def test_single_region_residency_goes_to_one_cloud(make_profile, narrator, residency):
    p = make_profile(constraints=Constraints(regulatory=["SOX"], data_residency=residency))
    rec = cloud_architecture.run(p, _discovery(80), narrator)
    assert rec.target_cloud == "AWS"


@pytest.mark.parametrize("residency", ["EU + India", "EU and India", "eu AND india", "US + EU + APAC"])
def test_multi_region_residency_earns_a_second_provider(make_profile, narrator, residency):
    """A second provider is justified only when more than one jurisdiction is
    named -- not merely because some residency value was declared, which nearly
    every real profile has."""
    p = make_profile(constraints=Constraints(regulatory=["SOX"], data_residency=residency))
    rec = cloud_architecture.run(p, _discovery(80), narrator)
    assert "IBM Cloud" in rec.target_cloud


# --- well-architected notes ----------------------------------------------


def test_all_five_well_architected_pillars_are_covered(make_profile, narrator):
    rec = cloud_architecture.run(make_profile(), _discovery(80), narrator)
    assert list(rec.well_architected_notes) == PILLARS
    assert all(note.strip() for note in rec.well_architected_notes.values())


def test_rehost_adds_a_cost_optimization_caveat(make_profile, narrator):
    """Rehosting captures infrastructure savings only; the note must say so, or
    the report would imply a cost benefit the pattern does not deliver."""
    rec = cloud_architecture.run(make_profile(), _discovery(20), narrator)
    assert rec.migration_pattern is MigrationPattern.REHOST
    assert "follow-on refactor" in rec.well_architected_notes["Cost Optimization"]


def test_non_rehost_patterns_omit_the_caveat(make_profile, narrator):
    rec = cloud_architecture.run(make_profile(), _discovery(80), narrator)
    assert "follow-on refactor" not in rec.well_architected_notes["Cost Optimization"]


def test_an_undeclared_sla_is_flagged_rather_than_assumed(make_profile, narrator):
    p = make_profile(constraints=Constraints(regulatory=["SOX"], uptime_sla=None))
    rec = cloud_architecture.run(p, _discovery(80), narrator)
    assert "undefined -- confirm with the business" in rec.well_architected_notes["Reliability"]


def test_a_declared_sla_is_quoted_in_the_reliability_note(make_profile, narrator):
    p = make_profile(constraints=Constraints(regulatory=["SOX"], uptime_sla="99.95%"))
    rec = cloud_architecture.run(p, _discovery(80), narrator)
    assert "99.95%" in rec.well_architected_notes["Reliability"]


# --- service decomposition ------------------------------------------------


def test_decomposition_always_yields_a_gateway_and_a_domain_service(make_profile, narrator):
    rec = cloud_architecture.run(
        make_profile(current_stack=CurrentStack(integration=[])), _discovery(80), narrator
    )
    assert rec.candidate_services == ["reference-system-api-gateway", "reference-system-domain-service"]


def test_each_integration_channel_gets_an_adapter(make_profile, narrator):
    p = make_profile(current_stack=CurrentStack(integration=["SOAP", "MQ Series"]))
    rec = cloud_architecture.run(p, _discovery(80), narrator)
    assert "reference-system-soap-adapter" in rec.candidate_services
    assert "reference-system-mq-series-adapter" in rec.candidate_services


@pytest.mark.parametrize("tps,expected", [(500, False), (501, True)])
def test_a_read_replica_is_proposed_only_above_five_hundred_tps(
    make_profile, narrator, tps, expected
):
    p = make_profile(scale=Scale(peak_tps=tps))
    rec = cloud_architecture.run(p, _discovery(80), narrator)
    assert ("reference-system-read-replica-service" in rec.candidate_services) is expected


def test_service_names_are_slugified_from_the_system_name(make_profile, narrator):
    p = make_profile(name="Core Trading Ledger", current_stack=CurrentStack(integration=[]))
    rec = cloud_architecture.run(p, _discovery(80), narrator)
    assert rec.candidate_services[0] == "core-trading-ledger-api-gateway"


def test_a_blank_system_name_still_produces_usable_service_names(make_profile, narrator):
    """`_slugify` falls back to "system" rather than emitting a name starting
    with a bare hyphen."""
    p = make_profile(name="   ", current_stack=CurrentStack(integration=[]))
    rec = cloud_architecture.run(p, _discovery(80), narrator)
    assert rec.candidate_services == ["system-api-gateway", "system-domain-service"]
