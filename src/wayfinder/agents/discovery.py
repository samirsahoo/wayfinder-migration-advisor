"""Discovery agent: turns a raw SystemProfile into a readiness assessment.

The scoring heuristic is intentionally legible (no black box): every
deduction is a named signal, so a human reviewer can see exactly why a
system scored the way it did. That auditability is the point -- it's the
same property a real migration-governance board would demand before trusting
an automated recommendation.
"""

from __future__ import annotations

import re

from ..llm import Narrator
from ..models import CurrentStack, DiscoveryFinding, SystemProfile

LEGACY_LANGUAGES = {"cobol", "vb", "vb6", "powerbuilder", "pl/sql"}
LEGACY_FRAMEWORKS = {"ejb 2.1", "ejb", "struts", "wicket", "jsf"}
TIGHTLY_COUPLED_INTEGRATIONS = {"mq series", "soap", "corba", "ftp"}


def _names_a_legacy_entry(declared: str, vocabulary: set[str]) -> bool:
    """True when `declared` names a vocabulary entry, version suffix and all.

    Exact set membership meant `frameworks: ["Struts 1.3"]` produced no signal
    while `["Struts"]` produced one -- and the profile-authoring skill's own
    canonical example writes the version. An author following the docs silently
    lost a 12-point readiness deduction, enough to move both the migration
    pattern and the cost tier. `"jsf 1.x"` as an entry could essentially never
    match real input at all.

    Matching is on a leading word (or words) from the vocabulary followed by
    nothing, or by a version-like token -- so "Struts 1.3", "Struts2" and
    "Struts" all match, while "Strutsworks" does not. A plain substring test
    would match the latter.
    """
    text = declared.strip().casefold()
    for entry in vocabulary:
        if text == entry:
            return True
        if not text.startswith(entry):
            continue
        rest = text[len(entry) :].lstrip(" -_/")
        # Anything left must look like a version, not another word.
        if not rest or re.fullmatch(r"v?[0-9][0-9a-z.\-]*", rest):
            return True
    return False


def distinct_integration_channels(stack: CurrentStack) -> list[str]:
    """The declared integration channels, deduplicated, in first-seen order.

    Review Focus item 3. Without this, `integration: ["SOAP", "SOAP"]` scored
    76 where one SOAP scored 88 -- one duplicated YAML line cost 12 readiness
    points, moved the cost tier from S to M, doubled the reported programme
    length from 2 to 4 months, added a squad, and emitted the same candidate
    service name twice. Four copies reached tier L and 9 months.

    Deduplication is keyed on the casefolded, stripped channel name, so "SOAP",
    "soap" and " SOAP " are one channel. `cloud_architecture` imports this
    function rather than repeating the rule: the two agents must agree on what
    "a channel" is, or the service split and the readiness score describe
    different systems.
    """
    seen: set[str] = set()
    channels: list[str] = []
    for raw in stack.integration:
        key = raw.strip().casefold()
        if not key or key in seen:
            continue
        seen.add(key)
        channels.append(raw.strip())
    return channels


def _signals_from_stack(stack: CurrentStack) -> list[str]:
    signals: list[str] = []
    for lang in stack.languages:
        if _names_a_legacy_entry(lang, LEGACY_LANGUAGES):
            signals.append(f"legacy language in use: {lang}")
    for fw in stack.frameworks:
        if _names_a_legacy_entry(fw, LEGACY_FRAMEWORKS):
            signals.append(f"end-of-life framework: {fw}")
    if "on_prem" in stack.deployment.lower() or "on-prem" in stack.deployment.lower():
        signals.append("currently deployed on-premises")
    for integration in distinct_integration_channels(stack):
        if integration.lower() in TIGHTLY_COUPLED_INTEGRATIONS:
            signals.append(f"tightly-coupled integration channel: {integration}")
    return signals


def _dependency_risks(profile: SystemProfile) -> list[str]:
    risks: list[str] = []
    channels = distinct_integration_channels(profile.current_stack)
    if len(channels) >= 4:
        risks.append(
            f"high integration fan-out ({len(channels)} channels) "
            "increases regression risk during cutover"
        )
    if profile.scale.peak_tps and profile.scale.peak_tps > 500:
        risks.append(
            f"peak load of {profile.scale.peak_tps} TPS requires a load-tested target "
            "architecture before cutover, not after"
        )
    if profile.constraints.change_window:
        risks.append(
            f"narrow change window ({profile.constraints.change_window}) constrains "
            "how migration waves can be sequenced"
        )
    return risks


def run(profile: SystemProfile, narrator: Narrator) -> DiscoveryFinding:
    signals = _signals_from_stack(profile.current_stack)
    risks = _dependency_risks(profile)

    score = 100
    score -= 12 * len(signals)
    score -= 6 * len(risks)
    score -= 5 if not profile.constraints.regulatory else 0  # unscoped compliance = unknown risk
    raw_score = score
    score = max(5, min(100, score))
    score_floored = raw_score < score

    brief = "\n".join(
        [f"- readiness score computed at {score}/100"]
        + [f"- signal: {s}" for s in signals]
        + [f"- dependency risk: {r}" for r in risks]
    )
    summary = narrator.narrate(role="discovery & readiness analyst", brief=brief)

    return DiscoveryFinding(
        readiness_score=score,
        raw_score=raw_score,
        score_floored=score_floored,
        complexity_signals=signals,
        dependency_risks=risks,
        summary=summary,
    )
