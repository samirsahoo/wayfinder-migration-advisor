"""The Wayfinder agent graph.

Eight agents, wired as a LangGraph ``StateGraph``:

::

    START -> discovery -> architecture -> data_migration -> business_value
          -> operating_model -> risk --+--> cost -> governance -> END
                                       |
                    (critical risk) -> escalation -> cost

``governance`` calls ``interrupt()`` and halts the graph until a human
supplies an approve/request-changes decision -- this is the actual
"agentic AI with a human in the loop" mechanic, not a diagram of one.

The ``MemorySaver`` checkpointer keeps the paused run's state **in this
process**, so the pause is resumable by thread id while the process lives. It
is NOT durable across invocations: a second ``wayfinder run`` builds a fresh
``MemorySaver`` and re-runs the graph rather than resuming the paused one.
Swapping in a persistent checkpointer (Postgres, Redis) is what would make
cross-process resume real. Said explicitly because the docstring previously
claimed the opposite ("potentially in a completely separate process
invocation"), which is the same false claim the README carried.
"""

from __future__ import annotations

from typing import Optional, TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from .errors import GovernanceError
from .agents import (
    business_value,
    cloud_architecture,
    cost_roi,
    data_migration,
    discovery as discovery_agent,
    governance,
    operating_model,
    risk_compliance,
)
from .llm import Narrator, get_narrator
from .models import (
    AdvisoryReport,
    ArchitectureRecommendation,
    BusinessValueFinding,
    Constraints,
    CostRoiFinding,
    CostTier,
    CurrentStack,
    DataMigrationFinding,
    DiscoveryFinding,
    DriverAssessment,
    GovernanceDecision,
    GovernanceStatus,
    MigrationMechanism,
    MigrationPattern,
    MigrationPhase,
    OperatingModelFinding,
    RiskComplianceFinding,
    RiskFinding,
    RiskSeverity,
    Scale,
    SystemProfile,
    VolumeClass,
)

# The checkpointer serializes graph state (including our Pydantic models) to
# resume a run after the governance interrupt. langgraph's default msgpack
# codec refuses to (de)serialize app-defined types unless they're explicitly
# allow-listed -- this is exactly that allow-list, kept next to the models
# it covers so a new model added to models.py and forgotten here fails loudly
# in tests rather than silently warning at runtime.
# Kept as a module-level name rather than inlined into the serializer call so a
# test can read it back: langgraph exposes the list only as a private attribute,
# so this is the stable interface for asserting the list is complete.
_ALLOWED_MODELS = [
    SystemProfile,
    CurrentStack,
    Scale,
    Constraints,
    DiscoveryFinding,
    ArchitectureRecommendation,
    MigrationPattern,
    RiskFinding,
    RiskSeverity,
    RiskComplianceFinding,
    CostRoiFinding,
    CostTier,
    DataMigrationFinding,
    VolumeClass,
    BusinessValueFinding,
    DriverAssessment,
    OperatingModelFinding,
    MigrationMechanism,
    GovernanceDecision,
    GovernanceStatus,
    MigrationPhase,
    AdvisoryReport,
]

_STATUS_VALUES = ", ".join(repr(s.value) for s in GovernanceStatus if s is not GovernanceStatus.PENDING)

_CHECKPOINT_SERDE = JsonPlusSerializer(allowed_msgpack_modules=_ALLOWED_MODELS)


class GraphState(TypedDict, total=False):
    profile: SystemProfile
    discovery: DiscoveryFinding
    architecture: ArchitectureRecommendation
    data_migration: DataMigrationFinding
    business_value: BusinessValueFinding
    operating_model: OperatingModelFinding
    risk: RiskComplianceFinding
    cost: CostRoiFinding
    escalated: bool
    report: AdvisoryReport


def _make_nodes(narrator: Narrator):
    def discovery_node(state: GraphState) -> dict:
        finding = discovery_agent.run(state["profile"], narrator)
        return {"discovery": finding}

    def architecture_node(state: GraphState) -> dict:
        rec = cloud_architecture.run(state["profile"], state["discovery"], narrator)
        return {"architecture": rec}

    def data_migration_node(state: GraphState) -> dict:
        return {"data_migration": data_migration.run(state["profile"], narrator)}

    def business_value_node(state: GraphState) -> dict:
        return {
            "business_value": business_value.run(
                state["profile"], state["architecture"], narrator
            )
        }

    def operating_model_node(state: GraphState) -> dict:
        return {
            "operating_model": operating_model.run(
                state["profile"], state["discovery"], state["architecture"], narrator
            )
        }

    def risk_node(state: GraphState) -> dict:
        finding = risk_compliance.run(state["profile"], narrator)
        return {"risk": finding}

    def escalation_node(state: GraphState) -> dict:
        # A real deployment would page a human reviewer or open a ticket here.
        # The graph records that escalation happened so it shows up in the
        # final report and in the governance interrupt payload.
        return {"escalated": True}

    def cost_node(state: GraphState) -> dict:
        finding = cost_roi.run(state["profile"], state["discovery"], state["risk"], narrator)
        return {"cost": finding}

    def governance_node(state: GraphState) -> dict:
        payload = {
            "system_name": state["profile"].name,
            "readiness_score": state["discovery"].readiness_score,
            "migration_pattern": state["architecture"].migration_pattern.value,
            "critical_risks": [r.description for r in state["risk"].risks if r.severity.value == "critical"],
            "escalated": state.get("escalated", False),
            "cost_tier": state["cost"].cost_tier.value,
            "prompt": "Approve this migration roadmap for release? Respond 'approved' or 'changes_requested'.",
        }
        decision = interrupt(payload)
        human_decision = _validate_decision(decision, state["risk"])
        report = governance.run(
            profile=state["profile"],
            discovery=state["discovery"],
            architecture=state["architecture"],
            risk=state["risk"],
            cost=state["cost"],
            human_decision=human_decision,
            escalated=state.get("escalated", False),
        )
        return {"report": report}

    return {
        "discovery": discovery_node,
        "architecture": architecture_node,
        "data_migration": data_migration_node,
        "business_value": business_value_node,
        "operating_model": operating_model_node,
        "risk": risk_node,
        "escalation": escalation_node,
        "cost": cost_node,
        "governance": governance_node,
    }


#: Characters that occupy no visual space but survive str.strip(). A note made
#: only of these is a blank audit record that looks filled in.
_INVISIBLE = "\u200b\u200c\u200d\u2060\ufeff\u00a0\u3000"


def _is_real_note(note: object) -> bool:
    """True when `note` is a string carrying at least one visible character.

    `note.strip()` alone accepted a zero-width space as a reviewer note, so a
    CRITICAL roadmap could be approved with an audit record that renders as
    nothing. It also raised `AttributeError` on a non-string note -- escaping
    the CLI's `except GovernanceError` as a traceback for a programmatic
    caller -- so the type check lives here rather than at the call site.
    """
    if not isinstance(note, str):
        return False
    return bool(note.strip(_INVISIBLE + " \t\r\n").strip())


def _validate_decision(decision, risk: RiskComplianceFinding) -> GovernanceDecision:
    """Turn a raw ``Command(resume=...)`` payload into a validated decision.

    Fails closed. There is deliberately **no default status**: the previous
    ``decision.get("status", "approved")`` meant a malformed payload produced a
    report stamped ``approved`` that no human had agreed to, which is the exact
    failure the gate exists to prevent.

    Accepts either a mapping with ``status`` and optional ``note``, or a bare
    status string, which is the contract the CLI and the README describe.
    """

    if isinstance(decision, dict):
        if "status" not in decision:
            raise GovernanceError(
                "governance decision has no 'status': refusing to assume an outcome. "
                f"Expected one of {_STATUS_VALUES}."
            )
        raw_status = decision["status"]
        note = decision.get("note", "") or ""
    elif isinstance(decision, str):
        raw_status, note = decision, ""
    else:
        raise GovernanceError(
            f"governance decision must be a mapping or a status string, got "
            f"{type(decision).__name__}."
        )

    try:
        status = GovernanceStatus(raw_status)
    except ValueError:
        raise GovernanceError(
            f"unrecognised governance status {raw_status!r}; expected one of {_STATUS_VALUES}."
        ) from None

    if status is GovernanceStatus.PENDING:
        raise GovernanceError(
            "'pending' is the gate's initial state, not a reviewer's answer: "
            "the roadmap cannot be finalized without an explicit approve or "
            "changes_requested decision."
        )

    if status is GovernanceStatus.APPROVED and risk.has_critical and not _is_real_note(note):
        critical = [r.id for r in risk.risks if r.severity is RiskSeverity.CRITICAL]
        raise GovernanceError(
            "approving a roadmap that carries a CRITICAL risk requires a documented "
            f"reviewer note; none was given. Critical findings: {', '.join(critical)}."
        )

    return GovernanceDecision(status=status, reviewer_note=note)


def _route_after_risk(state: GraphState) -> str:
    return "escalation" if state["risk"].has_critical else "cost"


def build_graph(narrator: Optional[Narrator] = None):
    narrator = narrator or get_narrator()
    nodes = _make_nodes(narrator)

    graph = StateGraph(GraphState)
    for name, fn in nodes.items():
        graph.add_node(name, fn)

    # The three agents added in Stage A slot between `architecture` and `risk`:
    # data_migration needs only the profile, while business_value and
    # operating_model both need the architecture decision. The one piece of real
    # control flow is unchanged: escalation remains a conditional edge off
    # `risk`, and governance remains last.
    graph.add_edge(START, "discovery")
    graph.add_edge("discovery", "architecture")
    graph.add_edge("architecture", "data_migration")
    graph.add_edge("data_migration", "business_value")
    graph.add_edge("business_value", "operating_model")
    graph.add_edge("operating_model", "risk")
    graph.add_conditional_edges("risk", _route_after_risk, {"escalation": "escalation", "cost": "cost"})
    graph.add_edge("escalation", "cost")
    graph.add_edge("cost", "governance")
    graph.add_edge("governance", END)

    return graph.compile(checkpointer=MemorySaver(serde=_CHECKPOINT_SERDE))


__all__ = ["build_graph", "GraphState", "Command"]
