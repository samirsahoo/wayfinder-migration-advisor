"""Discovery agent tests, written from the heuristic's intent.

Each test changes exactly one field of the clean `make_profile` baseline, so a
score change is attributable to that field alone. Written from what the
heuristic is *meant* to detect rather than from its current output, so a wrong
rule fails here instead of being blessed.
"""

from __future__ import annotations

import pytest

from wayfinder.agents import discovery
from wayfinder.llm import MockNarrator
from wayfinder.models import Constraints, CurrentStack, Scale, SystemProfile


def _run(profile, narrator):
    return discovery.run(profile, narrator)


def test_clean_modern_profile_scores_one_hundred(make_profile, narrator):
    finding = _run(make_profile(), narrator)
    assert finding.readiness_score == 100
    assert finding.complexity_signals == []
    assert finding.dependency_risks == []


# --- the four signal families, each in isolation -------------------------


def test_legacy_language_produces_exactly_one_signal(make_profile, narrator):
    p = make_profile(current_stack=CurrentStack(languages=["COBOL"], integration=["REST"]))
    signals = _run(p, narrator).complexity_signals
    assert signals == ["legacy language in use: COBOL"]


def test_end_of_life_framework_produces_exactly_one_signal(make_profile, narrator):
    p = make_profile(current_stack=CurrentStack(frameworks=["Struts"], integration=["REST"]))
    signals = _run(p, narrator).complexity_signals
    assert signals == ["end-of-life framework: Struts"]


@pytest.mark.parametrize("deployment", ["on_prem_datacenter", "on-prem", "ON_PREM_X"])
def test_on_premises_deployment_produces_exactly_one_signal(make_profile, narrator, deployment):
    p = make_profile(current_stack=CurrentStack(deployment=deployment, integration=["REST"]))
    assert _run(p, narrator).complexity_signals == ["currently deployed on-premises"]


def test_tightly_coupled_integration_produces_exactly_one_signal(make_profile, narrator):
    p = make_profile(current_stack=CurrentStack(integration=["CORBA"]))
    assert _run(p, narrator).complexity_signals == [
        "tightly-coupled integration channel: CORBA"
    ]


def test_signal_matching_is_case_insensitive(make_profile, narrator):
    """A profile author writing "cobol" or "Cobol" must get the same assessment
    as one writing "COBOL" -- otherwise the score depends on typing style."""
    for spelling in ("cobol", "Cobol", "COBOL"):
        p = make_profile(current_stack=CurrentStack(languages=[spelling], integration=["REST"]))
        assert len(_run(p, narrator).complexity_signals) == 1, spelling


def test_each_signal_costs_twelve_points(make_profile, narrator):
    one = make_profile(current_stack=CurrentStack(languages=["COBOL"], integration=["REST"]))
    assert _run(one, narrator).readiness_score == 88


# --- dependency risks ----------------------------------------------------


@pytest.mark.parametrize(
    "channels,expected_risks",
    [(["REST", "A", "B"], 0), (["REST", "A", "B", "C"], 1)],
)
def test_integration_fan_out_risk_triggers_at_four_channels(
    make_profile, narrator, channels, expected_risks
):
    p = make_profile(current_stack=CurrentStack(integration=channels))
    assert len(_run(p, narrator).dependency_risks) == expected_risks


@pytest.mark.parametrize("tps,expected_risks", [(500, 0), (501, 1)])
def test_peak_load_risk_triggers_above_five_hundred_tps(
    make_profile, narrator, tps, expected_risks
):
    p = make_profile(scale=Scale(peak_tps=tps))
    assert len(_run(p, narrator).dependency_risks) == expected_risks


def test_change_window_produces_a_dependency_risk(make_profile, narrator):
    """Characterizes CURRENT behaviour: ANY non-empty change window counts as
    narrow, even a permissive one. This over-triggers -- it is why retail's
    "any weekday evening" is scored as a constraint. Spec 13.2 resolves it in
    Stage B; the data-migration agent classifies the same field independently
    in Stage A."""
    p = make_profile(constraints=Constraints(regulatory=["SOX"], change_window="any time, daily"))
    risks = _run(p, narrator).dependency_risks
    assert len(risks) == 1
    assert "narrow change window" in risks[0]


def test_each_dependency_risk_costs_six_points(make_profile, narrator):
    p = make_profile(scale=Scale(peak_tps=501))
    assert _run(p, narrator).readiness_score == 94


# --- unscoped compliance deduction ---------------------------------------


def test_undeclared_regulation_costs_five_points(make_profile, narrator):
    p = make_profile(constraints=Constraints(regulatory=[]))
    assert _run(p, narrator).readiness_score == 95


def test_declared_regulation_avoids_the_deduction(make_profile, narrator):
    p = make_profile(constraints=Constraints(regulatory=["GDPR"]))
    assert _run(p, narrator).readiness_score == 100


# --- the clamp -----------------------------------------------------------


def test_a_very_legacy_stack_clamps_to_five(make_profile, narrator):
    """Eight signals and three risks give a raw score of -14; the heuristic
    floors it at 5. Characterizes the saturation defect: the reported score
    stops discriminating once the raw score goes below 5."""
    p = make_profile(
        current_stack=CurrentStack(
            languages=["COBOL", "PL/SQL"],
            frameworks=["EJB 2.1", "Struts"],
            deployment="on_prem_datacenter",
            integration=["MQ Series", "SOAP", "FTP", "CORBA"],
        ),
        scale=Scale(peak_tps=1200),
        constraints=Constraints(regulatory=["GDPR"], change_window="monthly, weekends only"),
    )
    finding = _run(p, narrator)
    assert finding.readiness_score == 5
    assert len(finding.complexity_signals) == 9
    assert len(finding.dependency_risks) == 3


def test_the_score_never_leaves_the_documented_range(make_profile, narrator):
    """Whatever the heuristic computes, the reported score must stay inside
    0-100 or the Pydantic bound on DiscoveryFinding would reject it."""
    worst = make_profile(
        current_stack=CurrentStack(
            languages=["COBOL", "VB6", "PL/SQL"],
            frameworks=["EJB", "Struts", "JSF 1.x"],
            deployment="on_prem",
            integration=["MQ Series", "SOAP", "FTP", "CORBA"],
        ),
        scale=Scale(peak_tps=99_999),
        constraints=Constraints(regulatory=[], change_window="never"),
    )
    assert 0 <= _run(worst, narrator).readiness_score <= 100


def test_summary_is_narrated_prose_not_an_empty_string(make_profile, narrator):
    assert _run(make_profile(), narrator).summary.strip()


# --- Review Focus item 3: duplicate integration channels ------------------
#
# The plan assigned this to Task 9, which deduplicated `business_drivers` -- a
# different field. The defect lives here and in cloud_architecture, and shipped.


def _signals(integration):
    return discovery.run(
        SystemProfile(name="Ref System", current_stack=CurrentStack(integration=integration)),
        MockNarrator(),
    )


def test_a_duplicated_integration_channel_counts_once():
    """`integration: ["SOAP", "SOAP"]` scored 76 against 88 for one SOAP: one
    duplicated YAML line cost 12 readiness points and moved the cost tier from
    S to M, doubling the reported programme length from 2 months to 4."""
    once = _signals(["SOAP"])
    twice = _signals(["SOAP", "SOAP"])
    assert twice.readiness_score == once.readiness_score
    assert len(twice.complexity_signals) == len(once.complexity_signals)


@pytest.mark.parametrize(
    "integration",
    [
        ["SOAP", "SOAP", "SOAP", "SOAP"],
        ["SOAP", "soap"],
        ["SOAP", " SOAP "],
        ["SOAP", "Soap"],
    ],
)
def test_duplicates_differing_only_in_case_or_padding_count_once(integration):
    assert _signals(integration).readiness_score == _signals(["SOAP"]).readiness_score


def test_duplicates_do_not_inflate_the_integration_fan_out_risk():
    """The fan-out dependency risk triggers at >= 4 channels. Four copies of
    one channel is not four channels."""
    assert _signals(["SOAP"] * 4).dependency_risks == _signals(["SOAP"]).dependency_risks


def test_genuinely_distinct_channels_still_each_count():
    """The fix must not collapse real fan-out, which is the signal that matters."""
    distinct = _signals(["SOAP", "FTP", "CORBA", "MQ Series"])
    assert len(distinct.complexity_signals) == 4
    assert any("fan-out" in r for r in distinct.dependency_risks)


# --- framework version strings (review finding 8) -------------------------


def _fw(frameworks):
    return discovery.run(
        SystemProfile(name="Ref System", current_stack=CurrentStack(frameworks=frameworks)),
        MockNarrator(),
    )


@pytest.mark.parametrize(
    "framework",
    # Every entry here names a framework that IS in LEGACY_FRAMEWORKS
    # ('ejb', 'jsf', 'struts', 'wicket'). WebLogic is deliberately absent from
    # that vocabulary -- it is an application server, and adding it is a
    # scoping decision, not a matching bug.
    ["Struts 1.3", "Struts 1.x", "Struts", "JSF 1.2", "EJB 2.1", "Wicket 7", "Struts2"],
)
def test_a_framework_with_a_version_suffix_still_signals(framework):
    """Exact set membership meant `frameworks: ["Struts 1.3"]` produced NO
    signal, while `["Struts"]` produced one. `wayfinder-profile-authoring`
    teaches `["Struts 1.3"]` in its canonical example, so an author following
    the skill silently lost a 12-point readiness deduction -- enough to move
    the migration pattern and the cost tier."""
    assert _fw([framework]).complexity_signals, f"{framework} produced no signal"


def test_a_modern_framework_with_a_version_is_not_flagged():
    """The prefix match must not become a substring free-for-all."""
    assert _fw(["Spring Boot 3.2", "Gin 1.9", "FastAPI 0.115"]).complexity_signals == []


def test_a_framework_whose_name_merely_contains_a_legacy_name_is_not_flagged():
    """"Strutsy" is not Struts; matching is on a word, then an optional
    version, not on any substring."""
    assert _fw(["Strutsworks"]).complexity_signals == []


def test_the_signal_names_the_framework_as_the_author_wrote_it():
    """A report that renames the author's stack is one they distrust."""
    signals = _fw(["Struts 1.3"]).complexity_signals
    assert any("Struts 1.3" in s for s in signals)
