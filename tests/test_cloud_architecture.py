"""Cloud architecture agent tests.

The pattern choice is the single most consequential output of the whole tool --
it decides what the programme actually does -- so every threshold is tested from
both sides.
"""

from __future__ import annotations

import pytest

from wayfinder.agents import cloud_architecture
from wayfinder.llm import MockNarrator
from wayfinder.models import Constraints, CurrentStack, DiscoveryFinding, MigrationPattern, Scale, SystemProfile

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


# --- per-component patterns -----------------------------------------------
#
# Before this, _choose_pattern could only return REPLATFORM, REFACTOR or
# REHOST: three of the six R's were unreachable, so a third of the controlled
# vocabulary was decorative. These rules make RETIRE, REPURCHASE and RETAIN
# reachable without touching the headline pattern.


def _assign(component: str, headline=MigrationPattern.REFACTOR, profile=None):
    from wayfinder.agents.cloud_architecture import _assign_component_pattern
    from wayfinder.models import SystemProfile

    return _assign_component_pattern(component, headline, profile or SystemProfile(name="X"))


@pytest.mark.parametrize("component", ["x-ftp-adapter", "x-corba-adapter"])
def test_obsolete_channel_adapters_are_retired(component):
    """An FTP or CORBA channel should not survive the migration at all, so the
    adapter is a thing to delete rather than a thing to rebuild."""
    assert _assign(component) is MigrationPattern.RETIRE


@pytest.mark.parametrize("component", ["x-mq-series-adapter", "x-soap-adapter"])
def test_messaging_and_soap_adapters_are_not_retired(component):
    """Deliberately NOT retired, though both are in
    TIGHTLY_COUPLED_INTEGRATIONS. Recommending the retirement of MQ Series on a
    trading platform -- its messaging backbone -- is a recommendation a reviewer
    rejects on sight, and one obviously wrong line costs the reader's trust in
    the other forty. Spec 12.1."""
    assert _assign(component) is MigrationPattern.REFACTOR


@pytest.mark.parametrize(
    "component",
    ["x-reporting-service", "x-notification-service", "x-scheduling-service", "x-document-service"],
)
def test_commodity_capabilities_are_repurchased(component):
    """Build-versus-buy: a commodity capability is cheaper bought than
    rewritten, and saying so is the point of having REPURCHASE in the
    vocabulary."""
    assert _assign(component) is MigrationPattern.REPURCHASE


@pytest.mark.parametrize(
    "system_name,component",
    [
        ("Internal Reporting Tool", "internal-reporting-tool-api-gateway"),
        ("Internal Reporting Tool", "internal-reporting-tool-domain-service"),
        ("Notification Hub", "notification-hub-api-gateway"),
        ("Document Store", "document-store-domain-service"),
        ("Scheduling Engine", "scheduling-engine-api-gateway"),
    ],
)
def test_the_commodity_rule_does_not_match_the_system_slug(system_name, component):
    """Spec 12.4. Component names are derived from the SYSTEM name, so matching
    the raw slug would class every component of a system called "Internal
    Reporting Tool" as REPURCHASE -- including its own API gateway. Matching is
    on the role, with the system slug stripped first."""
    from wayfinder.models import SystemProfile

    assert (
        _assign(component, MigrationPattern.REFACTOR, SystemProfile(name=system_name))
        is MigrationPattern.REFACTOR
    )


def test_a_commodity_component_inside_a_differently_named_system_is_repurchased():
    """The other half of the rule: once the slug is stripped, a genuinely
    commodity role still matches."""
    from wayfinder.models import SystemProfile

    assert (
        _assign(
            "payments-core-reporting-service",
            MigrationPattern.REFACTOR,
            SystemProfile(name="Payments Core"),
        )
        is MigrationPattern.REPURCHASE
    )


def test_a_residency_pinned_component_is_retained():
    """Spec 13.3: proved here against a synthetic component rather than a real
    profile, because emitting one would move trading's candidate-service count,
    a Stage A golden. RETAIN becomes reachable from real input in Stage B."""
    assert _assign("x-residency-pinned-data-service") is MigrationPattern.RETAIN


@pytest.mark.parametrize(
    "component", ["x-api-gateway", "x-domain-service", "x-read-replica-service", "x-rest-adapter"]
)
def test_everything_else_inherits_the_headline_pattern(component):
    assert _assign(component, MigrationPattern.REHOST) is MigrationPattern.REHOST
    assert _assign(component, MigrationPattern.REPLATFORM) is MigrationPattern.REPLATFORM


def test_all_six_patterns_are_now_reachable():
    """The point of the task: the controlled vocabulary is no longer
    two-thirds decorative."""
    reachable = {
        _assign("x-api-gateway", MigrationPattern.REHOST),
        _assign("x-api-gateway", MigrationPattern.REPLATFORM),
        _assign("x-api-gateway", MigrationPattern.REFACTOR),
        _assign("x-ftp-adapter"),
        _assign("x-reporting-service"),
        _assign("x-residency-pinned-data-service"),
    }
    assert reachable == set(MigrationPattern)


def test_component_patterns_covers_exactly_the_candidate_services(make_profile, narrator):
    p = make_profile(current_stack=CurrentStack(integration=["SOAP", "FTP"]))
    rec = cloud_architecture.run(p, _discovery(80), narrator)
    assert set(rec.component_patterns) == set(rec.candidate_services)


def test_the_headline_pattern_is_unchanged_by_component_assignment(make_profile, narrator):
    """Stage A may not move a documented number: the headline pattern and the
    candidate-service count both stay as they were."""
    p = make_profile(current_stack=CurrentStack(integration=["FTP"]))
    rec = cloud_architecture.run(p, _discovery(80), narrator)
    assert rec.migration_pattern is MigrationPattern.REPLATFORM
    assert rec.component_patterns[f"reference-system-ftp-adapter"] is MigrationPattern.RETIRE


# --- review finding 11: the dual-cloud heuristic --------------------------


def _cloud(residency: str, **kw):
    from wayfinder.models import Constraints

    p = SystemProfile(name="Ref System", constraints=Constraints(data_residency=residency), **kw)
    return cloud_architecture.run(p, _discovery(80), MockNarrator()).target_cloud


@pytest.mark.parametrize("residency", ["EU, UK", "EU, US, APAC", "EU + India", "EU/UK", "EU; UK"])
def test_multiple_jurisdictions_select_a_dual_cloud_target(residency):
    """Detection was `"+" in residency or " and " in residency`, so the
    comma-separated form -- which is what both the skill's canonical example
    and two shipped profiles use -- stayed single-cloud. The skill states
    "multiple jurisdictions push toward a dual-cloud target" and then gives
    `"EU, UK"` as its example, contradicting itself."""
    assert "IBM Cloud" in _cloud(residency), f"{residency!r} should be dual-cloud"


@pytest.mark.parametrize(
    "residency",
    [
        "must stay in EU and be encrypted at rest",
        "EU only, and audited annually",
        "data must remain in India and never leave",
    ],
)
def test_ordinary_prose_containing_and_does_not_buy_a_second_cloud(residency):
    """One sentence of plain English used to select a second cloud provider."""
    assert _cloud(residency) == "AWS", f"{residency!r} names one jurisdiction"


@pytest.mark.parametrize("residency", ["EU", "India", "", "EU only"])
def test_a_single_jurisdiction_stays_single_cloud(residency):
    assert _cloud(residency) == "AWS"
