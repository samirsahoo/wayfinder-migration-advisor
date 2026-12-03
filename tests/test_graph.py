"""End-to-end tests for the Wayfinder graph, run entirely offline (MockNarrator,
no network, no API key). These are the tests a stranger cloning the repo can
run immediately with no setup beyond `pip install -e .`.

The six tests README.md names are the first six here, under their original
names. They were deleted by accident in commit 396cfa8 ("Delete tests
directory", which also removed a stray .pptx) and are rebuilt here on the
shared fixtures in conftest.py rather than restored verbatim.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from wayfinder.models import Constraints, CurrentStack, Scale, SystemProfile

APPROVE = {"status": "approved", "note": ""}


# --- the six tests README.md documents ------------------------------------


def test_graph_runs_end_to_end_and_produces_a_report(run_graph, make_profile):
    final_state = run_graph(make_profile(), APPROVE)

    assert final_state["report"].system_name == "Reference System"
    assert final_state["report"].governance.status == "approved"
    assert 0 <= final_state["discovery"].readiness_score <= 100
    assert final_state["architecture"].migration_pattern is not None
    assert len(final_state["report"].phases) == 4


def test_pci_dss_profile_surfaces_a_critical_risk_and_escalates(run_graph, make_profile):
    profile = make_profile(constraints=Constraints(regulatory=["PCI DSS"]))
    final_state = run_graph(profile, APPROVE)

    assert final_state["risk"].has_critical
    assert final_state["escalated"] is True
    assert any(r.severity.value == "critical" for r in final_state["report"].top_risks)


def test_low_risk_profile_does_not_escalate(run_graph, make_profile):
    """A profile with no CRITICAL regulation must take the direct
    `risk -> cost` edge, not the escalation detour. Without this the
    conditional edge could be unconditionally true and nothing would notice."""
    profile = make_profile(constraints=Constraints(regulatory=["SOX"]))
    final_state = run_graph(profile, APPROVE)

    assert final_state["escalated"] is False
    assert not final_state["risk"].has_critical


def test_governance_gate_records_a_rejection_with_reviewer_note(run_graph, make_profile):
    final_state = run_graph(
        make_profile(),
        {"status": "changes_requested", "note": "Need a DR plan before sign-off."},
    )

    assert final_state["report"].governance.status == "changes_requested"
    assert "DR plan" in final_state["report"].governance.reviewer_note


def test_readiness_score_penalizes_legacy_stack_more_than_modern_stack(run_graph, make_profile):
    legacy = make_profile(
        current_stack=CurrentStack(
            languages=["Java", "PL/SQL"],
            frameworks=["EJB 2.1", "Struts"],
            database="Oracle 11g",
            deployment="on_prem_datacenter",
            integration=["MQ Series", "SOAP"],
        )
    )
    modern = make_profile()

    legacy_state = run_graph(legacy, APPROVE)
    modern_state = run_graph(modern, APPROVE)

    assert (
        legacy_state["discovery"].readiness_score
        < modern_state["discovery"].readiness_score
    )


def test_cli_yaml_examples_are_valid_profiles():
    examples_dir = Path(__file__).parent.parent / "examples"
    profiles = list(examples_dir.glob("*.yaml"))
    assert len(profiles) >= 2, "expected at least two example profiles in examples/"

    for path in profiles:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        profile = SystemProfile.model_validate(data)
        assert profile.name


# --- graph wiring ---------------------------------------------------------


def test_the_graph_always_pauses_at_the_governance_gate(make_profile, narrator):
    """The gate is the project's premise: the report must not exist before a
    human has answered. `run_graph` asserts the pause, so this states it
    directly as well -- and checks no report is built while paused."""
    import uuid

    from wayfinder.graph import build_graph

    app = build_graph(narrator=narrator)
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}
    paused = app.invoke({"profile": make_profile(), "escalated": False}, config=config)

    assert "__interrupt__" in paused
    assert "report" not in paused


def test_the_interrupt_payload_carries_what_a_reviewer_needs(make_profile, narrator):
    import uuid

    from wayfinder.graph import build_graph

    app = build_graph(narrator=narrator)
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}
    paused = app.invoke(
        {"profile": make_profile(constraints=Constraints(regulatory=["PCI DSS"])), "escalated": False},
        config=config,
    )
    payload = paused["__interrupt__"][0].value

    assert payload["system_name"] == "Reference System"
    assert payload["escalated"] is True
    assert payload["critical_risks"], "a reviewer must see the critical findings before approving"
    assert set(payload) >= {
        "system_name",
        "readiness_score",
        "migration_pattern",
        "critical_risks",
        "escalated",
        "cost_tier",
        "prompt",
    }


def test_every_agent_contributes_a_finding_to_the_final_state(run_graph, make_profile):
    final_state = run_graph(make_profile(), APPROVE)
    for key in ("discovery", "architecture", "risk", "cost", "report"):
        assert key in final_state, f"{key} missing from the final state"


@pytest.mark.parametrize(
    "regulatory,expected_escalation",
    [(["PCI DSS"], True), (["SOX"], False), (["GDPR"], False), ([], False)],
)
def test_escalation_follows_critical_risk_only(
    run_graph, make_profile, regulatory, expected_escalation
):
    """Escalation must track the presence of a CRITICAL finding and nothing
    else -- not merely that some risk exists."""
    profile = make_profile(constraints=Constraints(regulatory=regulatory))
    final_state = run_graph(profile, APPROVE)
    assert final_state["escalated"] is expected_escalation


def test_a_high_risk_profile_does_not_escalate(run_graph, make_profile):
    """GDPR is HIGH, not CRITICAL. A HIGH finding is serious but must not
    trigger the escalation path, or the path loses its meaning."""
    profile = make_profile(
        constraints=Constraints(regulatory=["GDPR"], uptime_sla="99.95%"),
        scale=Scale(peak_tps=900),
    )
    final_state = run_graph(profile, APPROVE)
    assert any(r.severity.value == "high" for r in final_state["risk"].risks)
    assert final_state["escalated"] is False


# --- checkpointer allow-list ----------------------------------------------


def test_every_model_is_in_the_checkpoint_allow_list():
    """graph.py's own comment claims that a model added to models.py and
    forgotten in the allow-list "fails loudly in tests rather than silently
    warning at runtime". This is that test; until now the claim was unbacked.

    A missing type makes the checkpointer hand back a plain dict after the
    governance interrupt instead of the Pydantic model, so the failure shows up
    as an AttributeError in whatever reads the resumed state -- far from its
    cause.
    """
    import enum
    import inspect

    from pydantic import BaseModel

    from wayfinder import models
    from wayfinder.graph import _ALLOWED_MODELS

    declared = {
        obj
        for _, obj in inspect.getmembers(models, inspect.isclass)
        if obj.__module__ == models.__name__ and issubclass(obj, (BaseModel, enum.Enum))
    }
    missing = declared - set(_ALLOWED_MODELS)
    assert not missing, (
        "these models are declared in models.py but missing from "
        f"graph.py's _ALLOWED_MODELS: {sorted(m.__name__ for m in missing)}"
    )


def test_the_allow_list_has_no_entries_that_are_not_models():
    """A stale entry pointing at a deleted model would keep the list looking
    complete while covering nothing."""
    import enum
    import inspect

    from pydantic import BaseModel

    from wayfinder import models
    from wayfinder.graph import _ALLOWED_MODELS

    declared = {
        obj
        for _, obj in inspect.getmembers(models, inspect.isclass)
        if obj.__module__ == models.__name__ and issubclass(obj, (BaseModel, enum.Enum))
    }
    assert not set(_ALLOWED_MODELS) - declared


EXAMPLE_PROFILES = sorted((Path(__file__).parent.parent / "examples").glob("*.yaml"))


@pytest.mark.parametrize("path", EXAMPLE_PROFILES, ids=lambda p: p.name)
def test_interrupt_resume_round_trip_preserves_model_types(path, narrator):
    """The only real exercise of the checkpointer's serialization path.

    Asserts isinstance rather than key presence: a type missing from the
    allow-list can come back as a plain dict with a warning, and a key check
    would pass either way.
    """
    import uuid

    from wayfinder.graph import Command, build_graph
    from wayfinder.models import (
        AdvisoryReport,
        ArchitectureRecommendation,
        CostRoiFinding,
        DiscoveryFinding,
        GovernanceDecision,
        MigrationPhase,
        RiskComplianceFinding,
    )

    profile = SystemProfile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    app = build_graph(narrator=narrator)
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}

    app.invoke({"profile": profile, "escalated": False}, config=config)
    s = app.invoke(Command(resume=APPROVE), config=config)

    assert isinstance(s["profile"], SystemProfile)
    assert isinstance(s["discovery"], DiscoveryFinding)
    assert isinstance(s["architecture"], ArchitectureRecommendation)
    assert isinstance(s["risk"], RiskComplianceFinding)
    assert isinstance(s["cost"], CostRoiFinding)
    assert isinstance(s["report"], AdvisoryReport)
    assert isinstance(s["report"].governance, GovernanceDecision)
    assert isinstance(s["report"].phases[0], MigrationPhase)
    assert s["report"].phases, "a resumed report with no phases means the state was lost"
