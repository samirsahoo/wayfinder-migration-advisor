"""Business value agent: checks the recommendation against what the business
actually asked for.

``business_drivers`` is the only part of a SystemProfile written in the
business's own words, and before this agent nothing read it. That left the tool
able to recommend a migration pattern that cannot deliver the goal the
programme was commissioned for, without anyone noticing.

The motivating case: a profile whose driver is "reduce time-to-market for new
products from 6 months to 6 weeks" paired with a ``REHOST`` recommendation.
Rehosting relocates a system without changing how it is built or released, so
the cadence goal is not delivered. That contradiction is the single most useful
thing this agent can surface, because it is the kind a reader nods past.

Only ``architecture.migration_pattern`` is consumed -- a typed field, never
another agent's prose, per the no-free-text constraint the README states.
"""

from __future__ import annotations

import re

from ..llm import Narrator
from ..models import (
    ArchitectureRecommendation,
    BusinessValueFinding,
    DriverAssessment,
    MigrationPattern,
    SystemProfile,
)

UNCLASSIFIED = "unclassified"

#: Keyword taxonomy, checked in order. The first category whose keywords match
#: wins, so more specific phrases are listed before generic ones.
_TAXONOMY: list[tuple[str, tuple[str, ...]]] = [
    (
        "time-to-market",
        ("time-to-market", "time to market", "faster", "speed to market", "release cadence",
         "ship features", "deliver sooner", "lead time", "quicker"),
    ),
    (
        "analytics",
        ("analytics", "real-time risk", "reporting insight", "data science", "machine learning",
         "insight", "dashboard"),
    ),
    (
        "talent",
        ("on-call", "on call", "dba", "burden", "retain engineers", "losing engineers",
         "hiring", "talent", "toil", "managed service", "managed cloud"),
    ),
    (
        "resilience",
        ("resilience", "resilient", "disaster recovery", "availability", "uptime", "failover",
         "reliability", "outage"),
    ),
    (
        "scalability",
        ("scale", "scalability", "elastic", "peak", "traffic growth", "throughput", "capacity"),
    ),
    (
        "compliance",
        ("regulatory", "compliance", "audit", "regulation", "reporting obligation"),
    ),
    (
        "cost",
        ("cost", "tco", "total cost", "spend", "licensing", "cheaper", "savings", "opex", "capex"),
    ),
]

#: Which patterns actually deliver which category of goal. This is the agent's
#: opinion and the place to argue with it.
#:
#: REHOST is the discriminating case: it captures infrastructure savings and
#: some elasticity, but it changes neither how the system is built (so no
#: cadence gain), nor its data model (no analytics gain), nor who operates it
#: (no toil gain). RETAIN delivers nothing by construction -- the system is not
#: being changed.
_DELIVERS: dict[str, set[MigrationPattern]] = {
    "time-to-market": {MigrationPattern.REFACTOR, MigrationPattern.REPURCHASE},
    "cost": {
        MigrationPattern.REHOST,
        MigrationPattern.REPLATFORM,
        MigrationPattern.REFACTOR,
        MigrationPattern.REPURCHASE,
        MigrationPattern.RETIRE,
    },
    "scalability": {
        MigrationPattern.REHOST,
        MigrationPattern.REPLATFORM,
        MigrationPattern.REFACTOR,
    },
    "resilience": {
        MigrationPattern.REHOST,
        MigrationPattern.REPLATFORM,
        MigrationPattern.REFACTOR,
    },
    "compliance": {
        MigrationPattern.REPLATFORM,
        MigrationPattern.REFACTOR,
        MigrationPattern.REPURCHASE,
        MigrationPattern.RETIRE,
    },
    "analytics": {MigrationPattern.REFACTOR, MigrationPattern.REPURCHASE},
    "talent": {
        MigrationPattern.REPLATFORM,
        MigrationPattern.REFACTOR,
        MigrationPattern.REPURCHASE,
    },
}

#: How each category becomes checkable after the fact, and when it first should
#: be. A driver with no measure is an aspiration, not a goal.
_KPI: dict[str, tuple[str, str]] = {
    "time-to-market": (
        "lead time from merge to production, measured before and after cutover",
        "Stabilize & Decommission",
    ),
    "cost": (
        "monthly run cost against the pre-migration baseline, once dual-running ends",
        "Stabilize & Decommission",
    ),
    "scalability": (
        "peak throughput sustained in load test at 1.5x current peak TPS",
        "Build",
    ),
    "resilience": (
        "measured recovery time in a rehearsed failover, against the stated SLA",
        "Build",
    ),
    "compliance": (
        "every declared regulatory control mapped and evidenced",
        "Discovery & Landing Zone",
    ),
    "analytics": (
        "query latency on the target data store for the named analytical workload",
        "Build",
    ),
    "talent": (
        "out-of-hours operational interventions per month, against the current baseline",
        "Stabilize & Decommission",
    ),
}

_PUNCT = re.compile(r"[^a-z0-9\s-]+")


def _matches(keyword: str, text: str) -> bool:
    """Whole-word keyword match.

    A bare `keyword in text` substring test claimed drivers it had not read:
    "improve business outcomes" matched `tco` inside "out-CO-mes" and was
    reported as a delivered COST goal, and "improve customer feedback loop"
    matched `dba` inside "fee-DBA-ck". Claiming delivery of a goal the tool
    never understood is the error that matters here -- a sponsor reads
    "delivered: yes" against a driver nobody assessed.
    """
    # `text` has already had punctuation collapsed to spaces by _classify,
    # so a hyphenated keyword is normalised the same way before matching.
    needle = _PUNCT.sub(" ", keyword.casefold()).strip()
    return re.search(r"(?<![0-9a-z])" + re.escape(needle) + r"(?![0-9a-z])", text) is not None


def _classify(driver: str) -> str:
    text = _PUNCT.sub(" ", driver.casefold())
    for category, keywords in _TAXONOMY:
        if any(_matches(keyword, text) for keyword in keywords):
            return category
    return UNCLASSIFIED


def _delivers(category: str, pattern: MigrationPattern) -> bool:
    """An unclassified driver is never claimed as delivered: the agent must not
    assert that a goal it did not understand will be met."""
    return pattern in _DELIVERS.get(category, set())


def run(
    profile: SystemProfile,
    architecture: ArchitectureRecommendation,
    narrator: Narrator,
) -> BusinessValueFinding:
    pattern = architecture.migration_pattern
    assessments: list[DriverAssessment] = []
    unmet: list[str] = []
    unclassified: list[str] = []
    seen: set[str] = set()

    for driver in profile.business_drivers:
        key = driver.strip().casefold()
        if not key or key in seen:
            continue
        seen.add(key)

        category = _classify(driver)
        delivered = _delivers(category, pattern)
        kpi, phase = _KPI.get(category, ("no measure defined -- clarify with the business", ""))

        assessments.append(
            DriverAssessment(
                driver=driver,
                category=category,
                delivered=delivered,
                kpi=kpi,
                first_observable_phase=phase if delivered else "not delivered by this pattern",
            )
        )
        if category == UNCLASSIFIED:
            unclassified.append(driver)
        if not delivered:
            unmet.append(driver)

    brief_lines = [f"- recommended pattern: {pattern.value}"]
    if assessments:
        brief_lines.append(
            f"- {len(assessments) - len(unmet)} of {len(assessments)} stated business driver(s) "
            f"are delivered by this pattern"
        )
    else:
        brief_lines.append("- no business drivers were declared for this system")
    for driver in unmet:
        brief_lines.append(
            f"- NOT delivered by {pattern.value}: {driver}"
        )
    for driver in unclassified:
        brief_lines.append(
            f"- driver not understood by the advisor and therefore not assessed: {driver}"
        )

    summary = narrator.narrate(role="business value advisor", brief="\n".join(brief_lines))

    return BusinessValueFinding(
        assessments=assessments,
        unmet_drivers=unmet,
        unclassified_drivers=unclassified,
        summary=summary,
    )
