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

from wayfinder.errors import GovernanceError
from wayfinder.models import (
    Constraints,
    CurrentStack,
    RiskComplianceFinding,
    RiskFinding,
    RiskSeverity,
    Scale,
    SystemProfile,
)

# Both shipped example profiles carry a CRITICAL risk (PCI DSS), and the
# governance gate now refuses to approve one without a documented reviewer
# note. Tests that only need a successful approval supply one here.
APPROVE = {"status": "approved", "note": "test reviewer: CRITICAL risk reviewed and accepted"}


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


def test_low_risk_profile_does_not_escalate(run_graph):
    """A profile with no CRITICAL regulation must take the direct
    `risk -> cost` edge, not the escalation detour. Without this the
    conditional edge could be unconditionally true and nothing would notice.

    Loads a real example file rather than building one inline. The deleted
    original built one inline, which is exactly why nobody noticed that every
    SHIPPED example escalates -- both declare PCI DSS.
    """
    path = Path(__file__).parent.parent / "examples" / "internal_reporting_tool.yaml"
    profile = SystemProfile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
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


# --- the enforced governance gate -----------------------------------------
#
# Before this, graph.py did `decision.get("status", "approved")`: a resume
# payload with no status was silently treated as an approval, and a CRITICAL
# risk could be waved through with an empty reviewer note despite
# agents/governance.py's docstring claiming otherwise.


# Payloads langgraph forwards to the node. `{}` and `None` are excluded here
# and covered separately below: langgraph treats a falsy resume as "not a
# resume" and never reaches our validation.
@pytest.mark.parametrize(
    "resume",
    [
        pytest.param({"note": "x"}, id="no-status-key"),
        pytest.param({"status": "banana", "note": ""}, id="unknown-status"),
        pytest.param({"status": "pending", "note": ""}, id="pending-is-not-an-answer"),
        pytest.param({"status": None, "note": ""}, id="null-status"),
        pytest.param("not-a-status", id="bare-nonsense-string"),
        pytest.param(42, id="integer"),
    ],
)
def test_an_invalid_decision_raises_rather_than_approving(run_graph, make_profile, resume):
    """A gate that defaults to "approved" on malformed input is worse than no
    gate, because the report then carries an approval no human gave."""
    from wayfinder.errors import GovernanceError

    with pytest.raises(GovernanceError):
        run_graph(make_profile(), resume)


@pytest.mark.parametrize(
    "decision",
    [
        pytest.param({"note": "x"}, id="no-status-key"),
        pytest.param({}, id="empty-dict"),
        pytest.param({"status": "banana"}, id="unknown-status"),
        pytest.param({"status": "pending"}, id="pending"),
        pytest.param({"status": None}, id="null-status"),
        pytest.param("not-a-status", id="bare-nonsense-string"),
        pytest.param(None, id="none"),
        pytest.param(42, id="integer"),
        pytest.param([], id="list"),
    ],
)
def test_validate_decision_rejects_every_malformed_payload(decision):
    """Unit-level matrix for the validator itself, including the two payloads
    the graph cannot deliver (see the two tests below). The validator is the
    authority, so it must reject all of them regardless of what reaches it."""
    from wayfinder.errors import GovernanceError
    from wayfinder.graph import _validate_decision
    from wayfinder.models import RiskComplianceFinding

    with pytest.raises(GovernanceError):
        _validate_decision(decision, RiskComplianceFinding(risks=[], summary=""))


def test_an_empty_resume_payload_leaves_the_gate_closed(make_profile, narrator):
    """langgraph treats a falsy resume as "no answer given", so the run stays
    paused instead of reaching our validator. That is still fail-safe -- what
    matters is that no report is produced -- so it is pinned as the behaviour
    rather than forced to raise."""
    import uuid

    from wayfinder.graph import Command, build_graph

    app = build_graph(narrator=narrator)
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}
    app.invoke({"profile": make_profile(), "escalated": False}, config=config)
    s = app.invoke(Command(resume={}), config=config)

    assert "report" not in s, "an empty decision must never finalize a report"
    assert "__interrupt__" in s, "the gate should still be waiting for an answer"


def test_a_none_resume_never_produces_an_approved_report(make_profile, narrator):
    """`Command(resume=None)` must not yield a finalized report, whatever
    langgraph does with it.

    On langgraph 1.2.25 this raises `UnboundLocalError` ("resume_is_map"
    referenced before assignment) inside `pregel/_loop.py`, before our node
    runs -- an upstream defect, not ours to fix.

    The assertion deliberately pins the *safety property* rather than that
    exception. `pyproject.toml` allows any `langgraph>=1.0,<2.0`, and CI
    installs unpinned, so a release that fixes the upstream bug would have
    turned a `pytest.raises(UnboundLocalError)` test red for a reason that is
    not a defect in this project. What must never change is that a null
    decision cannot approve anything; that holds on both sides of the upstream
    fix. The branch that is taken is reported, so an upgrade is still visible.
    """
    import uuid

    from wayfinder.graph import Command, build_graph

    app = build_graph(narrator=narrator)
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}
    app.invoke({"profile": make_profile(), "escalated": False}, config=config)

    try:
        state = app.invoke(Command(resume=None), config=config)
    except UnboundLocalError as exc:
        # The langgraph 1.2.25 behaviour. Fails closed: nothing was produced.
        assert "resume_is_map" in str(exc)
        return
    except GovernanceError:
        # If upstream starts passing None through, our own validator rejects
        # it -- also fails closed.
        return

    assert "report" not in state, "a null decision must never finalize a report"


@pytest.mark.parametrize("status", ["approved", "changes_requested"])
def test_a_bare_status_string_is_accepted(run_graph, make_profile, status):
    """The graph's documented resume contract allows a bare status string as
    well as a dict, so a valid one must still work."""
    s = run_graph(make_profile(), status)
    assert s["report"].governance.status.value == status


@pytest.mark.parametrize(
    "resume",
    [
        pytest.param({"status": "approved", "note": ""}, id="empty-note"),
        pytest.param({"status": "approved", "note": "   \t "}, id="whitespace-note"),
        pytest.param({"status": "approved"}, id="missing-note-key"),
        pytest.param("approved", id="bare-approved-string"),
    ],
)
def test_approving_a_critical_risk_without_a_note_raises(run_graph, make_profile, resume):
    """agents/governance.py promises that "a critical risk automatically demands
    a documented reviewer note rather than a rubber stamp". This enforces it."""
    from wayfinder.errors import GovernanceError

    profile = make_profile(constraints=Constraints(regulatory=["PCI DSS"]))
    with pytest.raises(GovernanceError, match="CRITICAL"):
        run_graph(profile, resume)


def test_approving_a_critical_risk_with_a_note_succeeds(run_graph, make_profile):
    from wayfinder.models import GovernanceStatus

    profile = make_profile(constraints=Constraints(regulatory=["PCI DSS"]))
    s = run_graph(profile, {"status": "approved", "note": "QSA engaged 2026-11-30"})
    assert s["report"].governance.status is GovernanceStatus.APPROVED
    assert s["report"].governance.reviewer_note == "QSA engaged 2026-11-30"


def test_a_note_is_not_required_when_there_is_no_critical_risk(run_graph, make_profile):
    """The rule is targeted at CRITICAL findings only. Requiring a note for
    every approval would make it a formality people route around."""
    from wayfinder.models import GovernanceStatus

    s = run_graph(make_profile(), {"status": "approved", "note": ""})
    assert s["report"].governance.status is GovernanceStatus.APPROVED


def test_rejecting_a_critical_risk_does_not_require_a_note(run_graph, make_profile):
    """Requesting changes is already a documented objection; the note rule
    exists to stop silent approvals, not silent rejections."""
    profile = make_profile(constraints=Constraints(regulatory=["PCI DSS"]))
    s = run_graph(profile, {"status": "changes_requested", "note": ""})
    assert s["report"].governance.status.value == "changes_requested"


def test_the_reviewers_note_is_recorded_verbatim(run_graph, make_profile):
    """The note is the audit trail. Any normalization would make the record
    differ from what the reviewer wrote."""
    note = "  Approved on condition X; see ticket ABC-123.  "
    profile = make_profile(constraints=Constraints(regulatory=["PCI DSS"]))
    s = run_graph(profile, {"status": "approved", "note": note})
    assert s["report"].governance.reviewer_note == note


def test_governance_status_is_a_closed_vocabulary():
    from wayfinder.models import GovernanceStatus

    assert {s.value for s in GovernanceStatus} == {"approved", "changes_requested", "pending"}


def test_governance_decision_rejects_a_status_outside_the_vocabulary():
    from pydantic import ValidationError

    from wayfinder.models import GovernanceDecision

    with pytest.raises(ValidationError):
        GovernanceDecision(status="rubber-stamped")


# --- the three new agents in the graph ------------------------------------


def test_the_new_agents_contribute_findings_to_the_final_state(run_graph, make_profile):
    final_state = run_graph(make_profile(), APPROVE)
    for key in ("data_migration", "business_value", "operating_model"):
        assert key in final_state, f"{key} missing from the final state"


def test_the_new_findings_survive_the_governance_interrupt(run_graph, make_profile):
    """They are produced before the gate, so they have to round-trip through
    the checkpointer like every other finding."""
    from wayfinder.models import (
        BusinessValueFinding,
        DataMigrationFinding,
        OperatingModelFinding,
    )

    s = run_graph(make_profile(), APPROVE)
    assert isinstance(s["data_migration"], DataMigrationFinding)
    assert isinstance(s["business_value"], BusinessValueFinding)
    assert isinstance(s["operating_model"], OperatingModelFinding)


def test_business_value_sees_the_architecture_decision(run_graph, make_profile):
    """It must run after architecture: its whole job is checking the drivers
    against the chosen pattern."""
    profile = make_profile(
        business_drivers=["reduce time-to-market for new products"],
        current_stack=CurrentStack(
            languages=["COBOL"], deployment="on_prem", integration=["FTP", "CORBA", "SOAP", "MQ Series"]
        ),
    )
    s = run_graph(profile, APPROVE)
    # This stack scores 22/100 with no end-of-life FRAMEWORK signal, so the
    # headline pattern is rehost -- which is exactly the motivating case: a
    # cadence goal that the recommended pattern cannot deliver.
    assert s["architecture"].migration_pattern.value == "rehost"
    assert s["business_value"].assessments
    assert s["business_value"].unmet_drivers == [
        "reduce time-to-market for new products"
    ], "a rehost against a time-to-market driver must be reported as unmet"


def test_operating_model_sees_both_discovery_and_architecture(run_graph, make_profile):
    profile = make_profile(
        current_stack=CurrentStack(languages=["COBOL"], integration=["REST"])
    )
    s = run_graph(profile, APPROVE)
    assert "enabling" in s["operating_model"].topology
    assert s["operating_model"].squad_count >= 1


def test_escalation_is_still_a_conditional_edge_after_the_new_nodes(run_graph, make_profile):
    """The new nodes must not have displaced the escalation routing."""
    critical = run_graph(make_profile(constraints=Constraints(regulatory=["PCI DSS"])), APPROVE)
    clean = run_graph(make_profile(constraints=Constraints(regulatory=["SOX"])), APPROVE)
    assert critical["escalated"] is True
    assert clean["escalated"] is False


def test_governance_is_still_the_last_node(run_graph, make_profile):
    s = run_graph(make_profile(), APPROVE)
    assert "report" in s
    assert "__interrupt__" not in s


def test_escalation_reaches_the_report(run_graph, make_profile):
    """graph.py's escalation_node says the fact 'shows up in the final report'.
    AdvisoryReport had no field for it and render_markdown ignored it."""
    escalated = run_graph(make_profile(constraints=Constraints(regulatory=["PCI DSS"])), APPROVE)
    clean = run_graph(make_profile(constraints=Constraints(regulatory=["SOX"])), APPROVE)
    assert escalated["report"].escalated is True
    assert clean["report"].escalated is False


def test_the_raw_score_and_floor_flag_are_recorded(run_graph, make_profile, trading_profile):
    """A clamped 5 and a genuine 5 are indistinguishable in the report without
    this, so a reader cannot tell how far below the floor a system really is."""
    clean = run_graph(make_profile(), APPROVE)
    assert clean["discovery"].raw_score == 100
    assert clean["discovery"].score_floored is False

    trading = run_graph(trading_profile, APPROVE)
    assert trading["discovery"].readiness_score == 5
    assert trading["discovery"].raw_score == -14
    assert trading["discovery"].score_floored is True


# --- review minors 4 and 5: what counts as a reviewer note ---------------


def _critical_risk() -> RiskComplianceFinding:
    """A finding carrying one CRITICAL risk, which is what makes the note
    mandatory."""
    return RiskComplianceFinding(
        risks=[
            RiskFinding(
                id="REG-01",
                description="[PCI DSS] cardholder data in scope",
                severity=RiskSeverity.CRITICAL,
                mitigation="tokenize",
            )
        ],
        summary="",
    )


def _validate(decision):
    from wayfinder.graph import _validate_decision

    return _validate_decision(decision, _critical_risk())


@pytest.mark.parametrize(
    "note",
    [
        "\u200b",
        "\u200b\u200c\u200d",
        "\ufeff",
        "\u00a0",
        "\u3000",
        " \u200b \t ",
    ],
    ids=["zwsp", "zwsp-zwnj-zwj", "bom", "nbsp", "ideographic", "mixed"],
)
def test_an_invisible_reviewer_note_is_refused_on_a_critical_risk(note):
    """`note.strip()` does not remove a zero-width space, so a CRITICAL
    roadmap could be approved with an audit record that renders as nothing --
    worse than a blank one, because it looks filled in."""
    with pytest.raises(GovernanceError):
        _validate({"status": "approved", "note": note})


@pytest.mark.parametrize("note", [123, 0, None, [], {}, 1.5])
def test_a_non_string_note_raises_governance_error_not_attribute_error(note):
    """It called `.strip()` on whatever was supplied, so a programmatic caller
    passing an int got an AttributeError straight through the CLI's
    `except GovernanceError`."""
    with pytest.raises(GovernanceError):
        _validate({"status": "approved", "note": note})


@pytest.mark.parametrize("note", [".", "ok", "QSA engaged", "see ticket RISK-41"])
def test_a_short_but_visible_note_is_accepted(note):
    """The rule is "a human wrote something", not "a human wrote enough". A
    length minimum would be a judgement the tool has no basis for."""
    assert _validate({"status": "approved", "note": note}).reviewer_note == note
