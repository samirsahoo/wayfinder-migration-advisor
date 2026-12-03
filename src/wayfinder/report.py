"""Renders the full graph state into a Markdown report -- the artifact a
human actually walks away with. Kept separate from the agents themselves so
the output format can change without touching any analysis logic."""

from __future__ import annotations

from typing import Optional

from .models import (
    AdvisoryReport,
    ArchitectureRecommendation,
    BusinessValueFinding,
    CostRoiFinding,
    DataMigrationFinding,
    DiscoveryFinding,
    OperatingModelFinding,
    RiskComplianceFinding,
    SystemProfile,
)

SEVERITY_MARKER = {
    "low": "LOW",
    "medium": "MEDIUM",
    "high": "HIGH",
    "critical": "CRITICAL",
}


def render_markdown(
    profile: SystemProfile,
    discovery: DiscoveryFinding,
    architecture: ArchitectureRecommendation,
    risk: RiskComplianceFinding,
    cost: CostRoiFinding,
    report: AdvisoryReport,
    data_migration: Optional[DataMigrationFinding] = None,
    business_value: Optional[BusinessValueFinding] = None,
    operating_model: Optional[OperatingModelFinding] = None,
) -> str:
    lines: list[str] = []
    w = lines.append

    w(f"# Migration & Transformation Roadmap: {profile.name}")
    w("")
    w(f"> {report.executive_summary}")
    w("")
    # `.value` is not optional: on Python 3.12+ an f-string over a (str, Enum)
    # renders `GovernanceStatus.APPROVED`, not `approved`. Every enum in this
    # file goes through `.value` for that reason.
    w(f"**Governance status:** `{report.governance.status.value}`" + (
        f" -- _{report.governance.reviewer_note}_" if report.governance.reviewer_note else ""
    ))
    if report.escalated:
        w("")
        w(
            "> **Escalated.** This run took the escalation path because the risk "
            "assessment found a CRITICAL finding. The reviewer saw those findings "
            "before deciding."
        )
    w("")

    w("## 1. Discovery & Readiness")
    w("")
    w(f"**Readiness score: {discovery.readiness_score}/100**")
    w("")
    if discovery.score_floored:
        w(
            f"> This score is at the reporting floor. The heuristic computed "
            f"**{discovery.raw_score}** before clamping, so the system is further from "
            f"readiness than `{discovery.readiness_score}/100` suggests, and additional "
            f"complexity signals would not move the reported figure."
        )
        w("")
    w(discovery.summary)
    w("")
    if discovery.complexity_signals:
        w("Complexity signals:")
        for s in discovery.complexity_signals:
            w(f"- {s}")
        w("")
    if discovery.dependency_risks:
        w("Dependency risks:")
        for r in discovery.dependency_risks:
            w(f"- {r}")
        w("")

    w("## 2. Target Architecture")
    w("")
    w(f"**Pattern:** {architecture.migration_pattern.value}  ")
    w(f"**Target platform:** {architecture.target_cloud}")
    w("")
    w(architecture.summary)
    w("")
    w("Candidate service decomposition (starting hypothesis, not a final design):")
    for s in architecture.candidate_services:
        w(f"- `{s}`")
    w("")

    # Only worth a section when some component disagrees with the headline: a
    # table in which every row repeats the headline pattern is noise a reader
    # learns to skip.
    divergent = {
        component: pattern
        for component, pattern in architecture.component_patterns.items()
        if pattern is not architecture.migration_pattern
    }
    if divergent:
        w(
            f"Components whose recommended pattern differs from the headline "
            f"({architecture.migration_pattern.value}):"
        )
        w("")
        for component, pattern in divergent.items():
            w(f"- `{component}` -- **{pattern.value}**")
        w("")
    w("Well-Architected pillar notes:")
    for pillar, note in architecture.well_architected_notes.items():
        w(f"- **{pillar}:** {note}")
    w("")

    w("## 3. Risk & Compliance")
    w("")
    w(risk.summary)
    w("")
    if risk.risks:
        w("| ID | Severity | Risk | Mitigation |")
        w("|---|---|---|---|")
        for r in risk.risks:
            w(f"| {r.id} | {SEVERITY_MARKER[r.severity.value]} | {r.description} | {r.mitigation} |")
    else:
        w("No material risks identified.")
    w("")

    w("## 4. Cost & ROI")
    w("")
    w(f"**Effort tier:** {cost.cost_tier.value} (~{cost.estimated_duration_months} months)  ")
    w(f"**Projected efficiency gain:** {cost.projected_efficiency_gain_pct}%")
    w("")
    w(cost.summary)
    w("")

    w("## 5. Roadmap")
    w("")
    for i, phase in enumerate(report.phases, start=1):
        w(f"### Phase {i}: {phase.name} ({phase.duration_weeks} weeks)")
        w("")
        w(phase.goal)
        w("")
        w("Exit criteria:")
        for c in phase.exit_criteria:
            w(f"- [ ] {c}")
        w("")

    w("## 6. Top Risks Carried Into Delivery")
    w("")
    for r in report.top_risks:
        w(f"- **[{SEVERITY_MARKER[r.severity.value]}] {r.id}:** {r.description}")
    w("")

    if data_migration is not None:
        w("## 7. Data Migration")
        w("")
        if data_migration.end_of_support:
            w(
                f"**{data_migration.database_product} {data_migration.database_version} is past "
                f"vendor end of support** (ended {data_migration.end_of_support_date}; support "
                f"dates verified {data_migration.eol_verified_on}). Moving to a supported version "
                f"is part of this programme, not a follow-on."
            )
            w("")
        elif not data_migration.version_recognised:
            declared = profile.current_stack.database or "(not declared)"
            if data_migration.database_product == "unrecognised":
                w(
                    f"The declared data store (`{declared}`) was not recognised, so its "
                    f"support status was **not assessed** -- confirm it manually."
                )
            else:
                # A recognised product with no version: previously this printed
                # nothing, so silence read as "checked, and fine".
                w(
                    f"`{declared}` identifies **{data_migration.database_product}** but "
                    f"declares no version, so its support status was **not assessed**. "
                    f"State the version (for example `{data_migration.database_product} 19c`) "
                    f"to get a dated answer."
                )
            w("")
        w(f"**Data volume class:** {data_migration.volume_class.value}  ")
        w(f"**Recommended mechanism:** `{data_migration.mechanism.value}`  ")
        w(f"**Reversible within a cutover window:** {'yes' if data_migration.reversible else 'NO'}")
        w("")
        if not data_migration.reversible:
            w(
                "> At this volume the chosen mechanism cannot be undone inside a cutover "
                "window. Plan a forward-fix strategy; do not rely on rollback."
            )
            w("")
        w(data_migration.summary)
        w("")

    if business_value is not None:
        w("## 8. Business Value")
        w("")
        if business_value.unmet_drivers:
            w(
                f"> **{len(business_value.unmet_drivers)} stated business driver(s) are NOT "
                f"delivered by the recommended pattern "
                f"({architecture.migration_pattern.value}).** This is the question a sponsor "
                f"should ask before approving the roadmap."
            )
            w("")
        if business_value.assessments:
            w("| Business driver | Category | Delivered? | How it will be measured | First visible |")
            w("|---|---|---|---|---|")
            for a in business_value.assessments:
                delivered = "yes" if a.delivered else "**not delivered**"
                w(f"| {a.driver} | {a.category} | {delivered} | {a.kpi} | {a.first_observable_phase} |")
            w("")
        else:
            w("No business drivers were declared for this system, so the roadmap cannot be "
              "checked against the business case.")
            w("")
        if business_value.unclassified_drivers:
            w("Drivers the advisor could not interpret, and therefore did not assess:")
            for d in business_value.unclassified_drivers:
                w(f"- {d}")
            w("")
        w(business_value.summary)
        w("")

    if operating_model is not None:
        w("## 9. Operating Model")
        w("")
        w(f"**Squads:** {operating_model.squad_count}  ")
        w(f"**Team topology:** {', '.join(operating_model.topology)}  ")
        w(f"**On-call model implied by the SLA:** {operating_model.on_call_model}")
        w("")
        if operating_model.skills_gap:
            w("Skills the squads must still cover during the migration:")
            for skill in operating_model.skills_gap:
                w(f"- {skill}")
            w("")
        w(operating_model.summary)
        w("")

    w("---")
    w("_Generated by Wayfinder, an agentic AI migration advisor. Every number and "
      "recommendation above traces back to a named, inspectable heuristic in the "
      "agent that produced it; nothing here is a black-box guess._")

    return "\n".join(lines)
