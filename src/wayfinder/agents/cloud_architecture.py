"""Cloud architecture agent: recommends a target platform, a migration
pattern (one of the "6 R's"), and a first-cut service decomposition, then
self-checks the recommendation against the AWS Well-Architected pillars.
"""

from __future__ import annotations

import re
from typing import Optional

from ..llm import Narrator
from ..models import ArchitectureRecommendation, DiscoveryFinding, MigrationPattern, SystemProfile
from .discovery import distinct_integration_channels

WELL_ARCHITECTED_PILLARS = [
    "Operational Excellence",
    "Security",
    "Reliability",
    "Performance Efficiency",
    "Cost Optimization",
]


def _choose_pattern(profile: SystemProfile, discovery: DiscoveryFinding) -> MigrationPattern:
    if discovery.readiness_score >= 75:
        return MigrationPattern.REPLATFORM
    if discovery.readiness_score >= 45:
        return MigrationPattern.REFACTOR
    if any("end-of-life" in s for s in discovery.complexity_signals):
        return MigrationPattern.REFACTOR
    return MigrationPattern.REHOST


def _slugify(name: str) -> str:
    return "-".join(name.lower().split()) or "system"


def _decompose_services(profile: SystemProfile) -> list[str]:
    """Heuristic bounded-context guesser: turns integration channels and the
    system description into plausible service candidates. This is a
    starting hypothesis for an architect to refine, not a final design --
    the report says so explicitly."""

    base = _slugify(profile.name)
    candidates = [f"{base}-api-gateway", f"{base}-domain-service"]
    for integration in distinct_integration_channels(profile.current_stack):
        candidates.append(f"{base}-{integration.lower().replace(' ', '-')}-adapter")
    if profile.scale.peak_tps and profile.scale.peak_tps > 500:
        candidates.append(f"{base}-read-replica-service")
    return candidates


#: Integration channels whose adapter should not survive the migration at all.
#:
#: Deliberately narrower than discovery's TIGHTLY_COUPLED_INTEGRATIONS, which
#: also holds "mq series" and "soap". Recommending the retirement of MQ Series
#: on a trading platform -- its messaging backbone -- is a recommendation a
#: reviewer rejects on sight, and one obviously wrong line costs the reader's
#: trust in every other line. These two are file-transfer and RPC channels that
#: a cloud-native target replaces outright.
RETIREABLE_CHANNELS = ("ftp", "corba")

#: Capabilities cheaper bought than rewritten. Matched against the component's
#: ROLE suffix only, never the base slug: component names are derived from the
#: system name, so matching the slug would class every component of a system
#: called "Internal Reporting Tool" as REPURCHASE, including its API gateway.
COMMODITY_CAPABILITIES = ("reporting", "notification", "scheduling", "document")

#: Role suffixes `_decompose_services` emits, longest first so that
#: "-read-replica-service" is matched before "-service".
#:
#: Used by `_component_role` as a fallback when the component name does not
#: carry the system's base slug -- which is how `_assign_component_pattern`
#: behaves correctly when called with a component from one profile and the
#: SystemProfile of another. Previously this tuple was defined and never read.
_ROLE_SUFFIXES = (
    "-read-replica-service",
    "-api-gateway",
    "-domain-service",
    "-adapter",
    "-service",
)


def _component_role(component: str, base: str) -> str:
    """The component's role, with the system-derived base slug removed.

    Falls back to the known role suffixes when the base slug does not match, so
    a mismatched (component, profile) pair cannot be mis-classified by having
    the system's own name read as a role. Without the fallback, calling this
    with "notification-hub-api-gateway" and an unrelated profile returned the
    whole string, and "notification" then matched the commodity rule.
    """
    if base and component.startswith(f"{base}-"):
        return component[len(base) + 1 :]
    for suffix in _ROLE_SUFFIXES:
        if component.endswith(suffix):
            return suffix.lstrip("-")
    return component


def _assign_component_pattern(
    component: str,
    headline: MigrationPattern,
    profile: SystemProfile,
) -> MigrationPattern:
    """Pick a migration pattern for one component.

    The headline `_choose_pattern` can only ever return REPLATFORM, REFACTOR or
    REHOST, so without per-component assignment half the "6 R's" vocabulary was
    unreachable and therefore decorative.

    **How far that is fixed, precisely.** RETIRE is reachable from any profile
    declaring an FTP or CORBA channel. REPURCHASE and RETAIN are reachable only
    when a declared integration channel happens to be named for a commodity
    capability or for residency pinning, because `_decompose_services` does not
    yet emit a dedicated commodity-capability or residency-pinned component --
    spec 12.4 calls for one and Stage A does not deliver it (spec 13.3
    explicitly permits proving RETAIN by unit test for now). So all six values
    are reachable, but two of them only by an input a real profile is unlikely
    to contain. Stage B owns the decomposer change; until then, do not read a
    report's silence on REPURCHASE as "nothing worth buying".

    Matching is on the component's role, not on the whole name, so a system
    whose own name contains a commodity word does not classify itself.
    """
    role = _component_role(component, _slugify(profile.name))

    if role.endswith("-adapter"):
        channel = role[: -len("-adapter")]
        if channel in RETIREABLE_CHANNELS:
            return MigrationPattern.RETIRE

    if role.startswith("residency-pinned"):
        # Pinned to a jurisdiction by a declared constraint: moving it is the
        # thing the constraint forbids.
        return MigrationPattern.RETAIN

    for capability in COMMODITY_CAPABILITIES:
        if role.startswith(capability):
            return MigrationPattern.REPURCHASE

    return headline


def _well_architected_notes(profile: SystemProfile, pattern: MigrationPattern) -> dict[str, str]:
    notes = {
        "Operational Excellence": "Introduce IaC (Terraform) and CI/CD from day one of the migration, not after.",
        "Security": "Encrypt at rest and in transit by default; map every regulatory constraint to a control before cutover.",
        "Reliability": f"Design to the stated SLA ({profile.constraints.uptime_sla or 'undefined -- confirm with the business'}) with multi-AZ deployment.",
        "Performance Efficiency": "Load-test the target architecture at 1.5x current peak TPS before go-live.",
        "Cost Optimization": "Right-size compute post-migration using 30 days of real usage data, not pre-migration estimates.",
    }
    if pattern == MigrationPattern.REHOST:
        notes["Cost Optimization"] += " Rehosting captures infra savings only; plan a follow-on refactor wave for real cost efficiency."
    return notes


#: Words that appear in a residency phrase without naming a jurisdiction.
#: Without these, "EU only" counted as two jurisdictions once the phrase was
#: tokenised.
_RESIDENCY_FILLER = frozenset(
    {
        "only", "region", "regions", "data", "must", "stay", "remain", "stays",
        "remains", "be", "is", "kept", "stored", "hosted", "resident",
        "residency", "in", "at", "rest", "within", "the", "all", "any", "and",
        "or", "encrypted", "audited", "annually", "never", "leave", "leaves",
        "no", "not", "other", "outside", "zone", "zones", "jurisdiction",
        "jurisdictions",
    }
)

#: Separators between jurisdictions in a free-text residency field.
_RESIDENCY_SPLIT = re.compile(r"[,+/;&]|(?<![a-z])and(?![a-z])")


def _jurisdictions(declared: Optional[str]) -> list[str]:
    """The distinct jurisdictions named in a free-text residency field.

    Detection was `"+" in residency or " and " in residency`, which missed the
    comma-separated form that the authoring skill's own canonical example uses
    ("EU, UK" stayed single-cloud while the skill said multiple jurisdictions
    push toward dual-cloud), and fired on any sentence containing the word
    "and" -- so "must stay in EU and be encrypted at rest" bought a second
    cloud provider.
    """
    text = (declared or "").casefold()
    tokens = [tok.strip(" .-_") for tok in _RESIDENCY_SPLIT.split(text)]
    named: list[str] = []
    for token in tokens:
        words = [w for w in token.split() if w and w not in _RESIDENCY_FILLER]
        if words:
            candidate = " ".join(words)
            if candidate not in named:
                named.append(candidate)
    return named


def _choose_target_cloud(profile: SystemProfile) -> str:
    """Single-region workloads go to AWS. Multi-region data-residency
    constraints (the profile names more than one jurisdiction) are the one
    case where a second, regionally-strong provider genuinely earns its
    place in the recommendation -- not just because *some* residency value
    was declared, which nearly every real profile will have."""

    if len(_jurisdictions(profile.constraints.data_residency)) > 1:
        return "AWS (primary) with IBM Cloud for the data-residency-constrained region(s)"
    return "AWS"


def run(profile: SystemProfile, discovery: DiscoveryFinding, narrator: Narrator) -> ArchitectureRecommendation:
    pattern = _choose_pattern(profile, discovery)
    services = _decompose_services(profile)
    notes = _well_architected_notes(profile, pattern)

    target_cloud = _choose_target_cloud(profile)

    brief = "\n".join(
        [
            f"- recommended pattern: {pattern.value}",
            f"- target platform: {target_cloud}",
            f"- candidate services: {', '.join(services)}",
        ]
    )
    summary = narrator.narrate(role="cloud architecture advisor", brief=brief)

    return ArchitectureRecommendation(
        target_cloud=target_cloud,
        migration_pattern=pattern,
        candidate_services=services,
        component_patterns={
            service: _assign_component_pattern(service, pattern, profile) for service in services
        },
        well_architected_notes=notes,
        summary=summary,
    )
