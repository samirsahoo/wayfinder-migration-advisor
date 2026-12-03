"""Discovery agent tests, written from the heuristic's intent.

Each test changes exactly one field of the clean `make_profile` baseline, so a
score change is attributable to that field alone. Written from what the
heuristic is *meant* to detect rather than from its current output, so a wrong
rule fails here instead of being blessed.
"""

from __future__ import annotations

import pytest

from wayfinder.agents import discovery
from wayfinder.models import Constraints, CurrentStack, Scale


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
