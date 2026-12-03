"""Operating model agent: sizes the organisation that has to run the result.

A migration plan that names services but not the teams who will own them is
half a plan, and the two things it most often gets wrong are both here: an SLA
nobody is staffed to meet, and a legacy language nobody left knows.

Vocabulary follows Skelton and Pais's team topologies, because it is the
shared language most architecture functions already use.
"""

from __future__ import annotations

import re

import math
from typing import Optional

from ..llm import Narrator
from ..models import (
    ArchitectureRecommendation,
    DiscoveryFinding,
    OperatingModelFinding,
    SystemProfile,
)

#: Services one two-pizza squad can own without the cognitive load tipping over.
SERVICES_PER_SQUAD = 3

#: Above this many squads, shared concerns stop fitting inside the
#: stream-aligned squads and a platform team earns its cost.
PLATFORM_TEAM_SQUAD_THRESHOLD = 2

#: Emitted by discovery.py for an unfamiliar language. Coupling to this string
#: is deliberate but unwelcome: Stage B should give DiscoveryFinding typed
#: signal kinds so this becomes a field lookup instead of a prefix match.
_LEGACY_LANGUAGE_SIGNAL_PREFIX = "legacy language in use:"

# Reusing discovery's vocabularies keeps one definition of "legacy" in the
# codebase rather than two that can drift apart.
from .discovery import LEGACY_FRAMEWORKS, LEGACY_LANGUAGES  # noqa: E402


def _squad_count(service_count: int) -> int:
    return max(1, math.ceil(service_count / SERVICES_PER_SQUAD))


def _topology(squad_count: int, discovery: DiscoveryFinding) -> list[str]:
    topology = ["stream-aligned"]
    if squad_count > PLATFORM_TEAM_SQUAD_THRESHOLD:
        topology.append("platform")
    if any(
        signal.startswith(_LEGACY_LANGUAGE_SIGNAL_PREFIX)
        for signal in discovery.complexity_signals
    ):
        topology.append("enabling")
    return topology


def _skills_gap(profile: SystemProfile) -> list[str]:
    """Only the parts of the stack the target architecture leaves behind.

    Listing the whole stack would make this noise a reader learns to skip, so
    modern elements that carry forward are excluded.
    """
    gap: list[str] = []
    for language in profile.current_stack.languages:
        if language.casefold() in LEGACY_LANGUAGES:
            gap.append(language)
    for framework in profile.current_stack.frameworks:
        if framework.casefold() in LEGACY_FRAMEWORKS:
            gap.append(framework)
    return gap


#: Availability at or above which the rota must be staffed round the clock.
_FOLLOW_THE_SUN_FROM = 99.9
#: Availability at or above which the rota must extend beyond business hours.
_EXTENDED_FROM = 99.5


def _parse_availability(uptime_sla: Optional[str]) -> Optional[float]:
    """The availability percentage named in a free-text SLA, if any."""
    if not uptime_sla:
        return None
    match = re.search(r"(\d{1,3}(?:\.\d+)?)\s*%", uptime_sla)
    if match is None:
        match = re.search(r"(\d{2,3}(?:\.\d+)?)", uptime_sla)
    if match is None:
        return None
    try:
        value = float(match.group(1))
    except ValueError:
        return None
    return value if 0 <= value <= 100 else None


def _on_call_model(uptime_sla: Optional[str]) -> str:
    """An SLA the staffing model cannot support is a commitment that will be
    missed, so the rota it implies is stated rather than left to be discovered
    after go-live.

    Compared numerically. Substring matching inverted the whole scale at the
    top end: "100%" contains none of "99.9" or "99.5"-"99.8", so it fell
    through to `business-hours` -- a *stricter* SLA receiving *weaker* cover
    than 99.99%, in a report whose data-migration section simultaneously said
    that same SLA "leaves no usable cutover window". Three agents disagreed
    about 100% in one artifact.
    """
    availability = _parse_availability(uptime_sla)
    if availability is None:
        return "business-hours"
    if availability >= _FOLLOW_THE_SUN_FROM:
        return "follow-the-sun"
    if availability >= _EXTENDED_FROM:
        return "extended"
    return "business-hours"


def run(
    profile: SystemProfile,
    discovery: DiscoveryFinding,
    architecture: ArchitectureRecommendation,
    narrator: Narrator,
) -> OperatingModelFinding:
    squads = _squad_count(len(architecture.candidate_services))
    topology = _topology(squads, discovery)
    gap = _skills_gap(profile)
    on_call = _on_call_model(profile.constraints.uptime_sla)

    brief_lines = [
        f"- delivery shape: {squads} stream-aligned squad(s) for "
        f"{len(architecture.candidate_services)} candidate service(s)",
        f"- team topology: {', '.join(topology)}",
        f"- on-call model implied by the stated SLA: {on_call}",
    ]
    if gap:
        brief_lines.append(
            f"- skills the target architecture leaves behind and the squads must still "
            f"cover during migration: {', '.join(gap)}"
        )
    if "enabling" in topology:
        brief_lines.append(
            "- an enabling team is needed: the current stack uses a language the "
            "delivery squads are unlikely to know"
        )

    summary = narrator.narrate(role="operating model advisor", brief="\n".join(brief_lines))

    return OperatingModelFinding(
        squad_count=squads,
        topology=topology,
        skills_gap=gap,
        on_call_model=on_call,
        summary=summary,
    )
