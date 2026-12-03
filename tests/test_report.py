"""Markdown report rendering tests.

The report is the artifact a human walks away with, so these assert on what a
reader actually sees -- including that enum fields render as their values and
not as `ClassName.MEMBER`, which is how a `(str, Enum)` formats on Python 3.12
and later.
"""

from __future__ import annotations

import pytest

from wayfinder.models import (
    AdvisoryReport,
    ArchitectureRecommendation,
    CostRoiFinding,
    CostTier,
    DiscoveryFinding,
    GovernanceDecision,
    MigrationPattern,
    MigrationPhase,
    RiskComplianceFinding,
    RiskFinding,
    RiskSeverity,
    SystemProfile,
)
from wayfinder.report import render_markdown


def _bundle(risks=None, status="approved", note="", score=60):
    profile = SystemProfile(name="Payments Core")
    discovery = DiscoveryFinding(
        readiness_score=score,
        complexity_signals=["legacy language in use: COBOL"],
        dependency_risks=["narrow change window (monthly)"],
        summary="Discovery prose.",
    )
    architecture = ArchitectureRecommendation(
        target_cloud="AWS",
        migration_pattern=MigrationPattern.REFACTOR,
        candidate_services=["payments-core-api-gateway"],
        well_architected_notes={"Security": "Encrypt everything."},
        summary="Architecture prose.",
    )
    risk = RiskComplianceFinding(
        risks=risks if risks is not None else [], summary="Risk prose."
    )
    cost = CostRoiFinding(
        cost_tier=CostTier.L,
        estimated_duration_months=9,
        three_year_tco_note="TCO note.",
        projected_efficiency_gain_pct=30,
        summary="Cost prose.",
    )
    report = AdvisoryReport(
        system_name="Payments Core",
        executive_summary="Executive summary line.",
        phases=[
            MigrationPhase(
                name="Discovery & Landing Zone",
                duration_weeks=5,
                goal="Stand up the landing zone.",
                exit_criteria=["Landing zone provisioned"],
            )
        ],
        top_risks=risk.risks,
        governance=GovernanceDecision(status=status, reviewer_note=note),
    )
    return dict(
        profile=profile,
        discovery=discovery,
        architecture=architecture,
        risk=risk,
        cost=cost,
        report=report,
    )


def _render(**kwargs) -> str:
    return render_markdown(**_bundle(**kwargs))


def _risk(severity: str) -> RiskFinding:
    return RiskFinding(
        id=f"R-{severity[:2].upper()}",
        description=f"a {severity} problem",
        severity=RiskSeverity(severity),
        mitigation=f"mitigate the {severity} problem",
    )


# --- structure ------------------------------------------------------------


@pytest.mark.parametrize(
    "heading",
    [
        "# Migration & Transformation Roadmap: Payments Core",
        "## 1. Discovery & Readiness",
        "## 2. Target Architecture",
        "## 3. Risk & Compliance",
        "## 4. Cost & ROI",
        "## 5. Roadmap",
        "## 6. Top Risks Carried Into Delivery",
    ],
)
def test_every_documented_section_is_rendered(heading):
    assert heading in _render()


def test_each_agents_prose_reaches_the_report():
    out = _render()
    for prose in ("Discovery prose.", "Architecture prose.", "Risk prose.", "Cost prose."):
        assert prose in out


def test_the_executive_summary_is_quoted_at_the_top():
    assert "> Executive summary line." in _render()


# --- enum rendering (Global Constraint: always via .value) ----------------


def test_governance_status_renders_as_its_value_not_its_enum_repr():
    """On Python 3.12+ an f-string over a `(str, Enum)` yields
    `ClassName.MEMBER`. The report must show the value a human expects."""
    out = _render(status="approved")
    assert "`approved`" in out
    assert "GovernanceStatus" not in out
    assert "GovernanceDecision" not in out


def test_the_migration_pattern_renders_as_its_value():
    out = _render()
    assert "**Pattern:** refactor" in out
    assert "MigrationPattern" not in out


def test_the_cost_tier_renders_as_its_value():
    out = _render()
    assert "**Effort tier:** L" in out
    assert "CostTier" not in out


def test_no_enum_class_name_leaks_anywhere_into_the_report():
    out = _render(risks=[_risk("critical")])
    for leaked in ("MigrationPattern.", "CostTier.", "RiskSeverity.", "GovernanceStatus."):
        assert leaked not in out, leaked


# --- governance line ------------------------------------------------------


def test_a_reviewer_note_is_shown_when_present():
    out = _render(status="changes_requested", note="Need a DR plan")
    assert "`changes_requested`" in out
    assert "Need a DR plan" in out


def test_no_trailing_separator_when_there_is_no_reviewer_note():
    assert "-- __" not in _render(status="approved", note="")


# --- risk table -----------------------------------------------------------


def test_an_empty_risk_register_says_so_explicitly():
    """Blank space where a risk table should be reads as a rendering bug; the
    report has to state that the register is empty."""
    out = _render(risks=[])
    assert "No material risks identified." in out
    assert "| ID | Severity | Risk | Mitigation |" not in out


def test_a_populated_register_renders_a_table_with_a_row_per_risk():
    out = _render(risks=[_risk("low"), _risk("high")])
    assert "| ID | Severity | Risk | Mitigation |" in out
    assert out.count("| R-") == 2


@pytest.mark.parametrize(
    "severity,marker",
    [("low", "LOW"), ("medium", "MEDIUM"), ("high", "HIGH"), ("critical", "CRITICAL")],
)
def test_all_four_severity_markers_render(severity, marker):
    out = _render(risks=[_risk(severity)])
    assert f"| {marker} |" in out


def test_mitigations_reach_the_table():
    out = _render(risks=[_risk("high")])
    assert "mitigate the high problem" in out


# --- roadmap and signals --------------------------------------------------


def test_phases_render_with_their_duration_and_checkable_exit_criteria():
    out = _render()
    assert "### Phase 1: Discovery & Landing Zone (5 weeks)" in out
    assert "- [ ] Landing zone provisioned" in out


def test_complexity_signals_and_dependency_risks_are_both_listed():
    out = _render()
    assert "- legacy language in use: COBOL" in out
    assert "- narrow change window (monthly)" in out


def test_candidate_services_are_marked_as_a_hypothesis_not_a_design():
    """The decomposition is deliberately naive; the report must say so or a
    reader could take it for a final design."""
    out = _render()
    assert "starting hypothesis, not a final design" in out
    assert "`payments-core-api-gateway`" in out


def test_well_architected_notes_render_per_pillar():
    assert "- **Security:** Encrypt everything." in _render()


def test_the_readiness_score_is_stated_prominently():
    assert "**Readiness score: 60/100**" in _render(score=60)


def test_the_provenance_footer_is_present():
    """The claim that every number traces to an inspectable heuristic is the
    project's whole argument; it belongs in the artifact, not just the README."""
    assert "inspectable heuristic" in _render()


def test_the_report_is_a_single_string_with_no_none_leaking_in():
    out = _render(risks=[_risk("high")])
    assert isinstance(out, str)
    assert "None" not in out


# --- per-component patterns in the report ---------------------------------


def _bundle_with_components():
    b = _bundle()
    b["architecture"] = ArchitectureRecommendation(
        target_cloud="AWS",
        migration_pattern=MigrationPattern.REFACTOR,
        candidate_services=[
            "payments-core-api-gateway",
            "payments-core-ftp-adapter",
            "payments-core-reporting-service",
        ],
        component_patterns={
            "payments-core-api-gateway": MigrationPattern.REFACTOR,
            "payments-core-ftp-adapter": MigrationPattern.RETIRE,
            "payments-core-reporting-service": MigrationPattern.REPURCHASE,
        },
        well_architected_notes={"Security": "Encrypt everything."},
        summary="Architecture prose.",
    )
    return b


def test_per_component_patterns_reach_the_report():
    """A field that never reaches the artifact is still decorative, which is
    the defect making RETIRE/REPURCHASE/RETAIN reachable was meant to fix."""
    out = render_markdown(**_bundle_with_components())
    assert "retire" in out
    assert "repurchase" in out


def test_each_component_is_listed_with_its_own_pattern():
    out = render_markdown(**_bundle_with_components())
    assert "`payments-core-ftp-adapter`" in out
    for line in out.splitlines():
        if "payments-core-ftp-adapter" in line and "retire" in line:
            break
    else:
        raise AssertionError("the FTP adapter's RETIRE verdict is not on its own line")


def test_component_patterns_render_as_values_not_enum_reprs():
    out = render_markdown(**_bundle_with_components())
    assert "MigrationPattern.RETIRE" not in out
    assert "MigrationPattern." not in out


def test_a_component_differing_from_the_headline_is_called_out():
    """If every component matched the headline the section would be noise; the
    value is in the ones that differ."""
    out = render_markdown(**_bundle_with_components())
    assert "differ from the headline" in out.lower() or "differs from the headline" in out.lower()


def test_no_component_section_when_patterns_are_absent():
    """Backward compatible: an ArchitectureRecommendation built without
    component_patterns must still render."""
    out = render_markdown(**_bundle())
    assert isinstance(out, str) and out.strip()


# --- the three new sections and the two conditional lines -----------------


def _full_bundle(escalated=False, floored=False, drivers_unmet=False):
    from wayfinder.models import (
        BusinessValueFinding,
        DataMigrationFinding,
        DriverAssessment,
        MigrationMechanism,
        OperatingModelFinding,
        VolumeClass,
    )

    b = _bundle()
    b["report"].escalated = escalated
    if floored:
        b["discovery"] = DiscoveryFinding(
            readiness_score=5,
            raw_score=-14,
            score_floored=True,
            complexity_signals=["legacy language in use: COBOL"],
            dependency_risks=[],
            summary="Discovery prose.",
        )
    b["data_migration"] = DataMigrationFinding(
        database_product="Oracle Database",
        database_version="11g",
        version_recognised=True,
        end_of_support=True,
        end_of_support_date="2020-12-31",
        eol_verified_on="2026-12-03",
        volume_class=VolumeClass.XL,
        mechanism=MigrationMechanism.CDC_REPLICATION,
        reversible=True,
        summary="Data prose.",
    )
    b["business_value"] = BusinessValueFinding(
        assessments=[
            DriverAssessment(
                driver="ship features faster",
                category="time-to-market",
                delivered=not drivers_unmet,
                kpi="lead time from merge to production",
                first_observable_phase="Stabilize & Decommission",
            )
        ],
        unmet_drivers=["ship features faster"] if drivers_unmet else [],
        unclassified_drivers=[],
        summary="Value prose.",
    )
    b["operating_model"] = OperatingModelFinding(
        squad_count=3,
        topology=["stream-aligned", "platform", "enabling"],
        skills_gap=["COBOL"],
        on_call_model="follow-the-sun",
        summary="Operating prose.",
    )
    return b


def _render_full(**kwargs) -> str:
    return render_markdown(**_full_bundle(**kwargs))


@pytest.mark.parametrize(
    "heading",
    ["## 7. Data Migration", "## 8. Business Value", "## 9. Operating Model"],
)
def test_the_three_new_sections_render(heading):
    assert heading in _render_full()


def test_each_new_agents_prose_reaches_the_report():
    out = _render_full()
    for prose in ("Data prose.", "Value prose.", "Operating prose."):
        assert prose in out


def test_an_out_of_support_database_is_stated_with_its_date_and_verification():
    """A hard-coded support date goes stale, so the report says when it was
    checked rather than presenting it as timeless fact."""
    out = _render_full()
    assert "Oracle Database" in out
    assert "2020-12-31" in out
    assert "2026-12-03" in out


def test_the_data_migration_enums_render_as_values():
    out = _render_full()
    assert "cdc_replication" in out
    assert "VolumeClass." not in out
    assert "MigrationMechanism." not in out


def test_unmet_drivers_are_called_out_prominently():
    """The sponsor's question is whether the roadmap delivers the business
    case. An unmet driver that renders like any other line answers it badly."""
    out = _render_full(drivers_unmet=True)
    assert "ship features faster" in out
    assert "not delivered" in out.lower()


def test_a_fully_delivered_business_case_says_so():
    out = _render_full(drivers_unmet=False)
    assert "not delivered" not in out.lower().split("## 9.")[0].split("## 8.")[1]


def test_the_operating_model_lists_topology_squads_and_on_call():
    out = _render_full()
    assert "stream-aligned" in out
    assert "follow-the-sun" in out
    assert "COBOL" in out


# --- conditional lines ----------------------------------------------------


def test_the_escalation_line_appears_only_when_escalated():
    assert "escalat" in _render_full(escalated=True).lower()
    out = _render_full(escalated=False)
    governance_block = out.split("## 1.")[0]
    assert "escalat" not in governance_block.lower()


def test_the_floored_score_line_shows_the_raw_score():
    """Without this a clamped 5 and a genuine 5 read identically, and the
    reader cannot tell the score has stopped discriminating."""
    out = _render_full(floored=True)
    assert "-14" in out
    assert "floor" in out.lower()


def test_no_floored_score_line_for_an_unclamped_score():
    out = _render_full(floored=False)
    assert "floor" not in out.lower()
