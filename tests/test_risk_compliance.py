"""Risk & compliance agent tests.

This is the agent whose failure mode is most dangerous: a profile whose
regulation names do not match the knowledge base produces an EMPTY risk register
with no warning, which reads as "this migration carries no compliance risk".
These tests pin both the working path and that silent failure.
"""

from __future__ import annotations

import pytest

from wayfinder.agents import risk_compliance
from wayfinder.agents.risk_compliance import REGULATION_KNOWLEDGE_BASE
from wayfinder.models import Constraints

KNOWN_REGULATIONS = sorted(REGULATION_KNOWLEDGE_BASE)


def _risks(make_profile, narrator, **constraint_kwargs):
    constraints = Constraints(**constraint_kwargs)
    return risk_compliance.run(make_profile(constraints=constraints), narrator).risks


# --- the knowledge base ---------------------------------------------------


@pytest.mark.parametrize("regulation", KNOWN_REGULATIONS)
def test_every_knowledge_base_entry_is_reachable(make_profile, narrator, regulation):
    """A knowledge-base entry no profile can trigger is dead weight."""
    risks = _risks(make_profile, narrator, regulatory=[regulation])
    assert any(r.id.startswith("REG-") for r in risks), regulation


def test_pci_dss_is_critical(make_profile, narrator):
    risks = _risks(make_profile, narrator, regulatory=["PCI DSS"])
    reg = [r for r in risks if r.id.startswith("REG-")]
    assert len(reg) == 1
    assert reg[0].severity.value == "critical"
    assert "cardholder data" in reg[0].description


@pytest.mark.parametrize(
    "regulation,severity",
    [("GDPR", "high"), ("MiFID II", "high"), ("SOX", "medium"), ("PCI DSS", "critical")],
)
def test_documented_severities(make_profile, narrator, regulation, severity):
    risks = _risks(make_profile, narrator, regulatory=[regulation])
    reg = [r for r in risks if r.id.startswith("REG-")]
    assert reg[0].severity.value == severity


def test_regulation_names_are_matched_case_insensitively(make_profile, narrator):
    for spelling in ("GDPR", "gdpr", "Gdpr"):
        risks = _risks(make_profile, narrator, regulatory=[spelling])
        assert any(r.id.startswith("REG-") for r in risks), spelling


def test_every_risk_carries_a_mitigation(make_profile, narrator):
    """Risks are tracked to closure outside the tool, so a risk with no
    mitigation is an item nobody can action."""
    risks = _risks(make_profile, narrator, regulatory=KNOWN_REGULATIONS)
    assert risks
    assert all(r.mitigation.strip() for r in risks)


def test_risk_ids_are_unique_across_a_fully_regulated_profile(make_profile, narrator):
    risks = _risks(
        make_profile, narrator, regulatory=KNOWN_REGULATIONS, uptime_sla="99.95%"
    )
    ids = [r.id for r in risks]
    assert len(ids) == len(set(ids))


def test_the_description_names_the_regulation_it_came_from(make_profile, narrator):
    risks = _risks(make_profile, narrator, regulatory=["GDPR"])
    assert risks[0].description.startswith("[GDPR]")


# --- the silent-miss bug Task 7 fixes -------------------------------------


@pytest.mark.parametrize("spelling", ["PCI-DSS", "pci_dss", "PCI  DSS", "PCIDSS", "pci"])
def test_alternative_pci_spellings_currently_find_nothing(make_profile, narrator, spelling):
    """Characterizes CURRENT behaviour, which is the most dangerous bug in the
    tool: lookup is exact-match on `.lower()`, so a hyphen or underscore makes a
    CRITICAL regulation vanish with no warning and the report says the system
    has no compliance risk.

    Task 7 normalizes the lookup; when it lands, these spellings must all
    resolve and this test is replaced by the positive one.
    """
    risks = _risks(make_profile, narrator, regulatory=[spelling])
    assert [r for r in risks if r.id.startswith("REG-")] == []


def test_an_unrecognized_regulation_is_currently_silent(make_profile, narrator):
    """Also current behaviour: nothing tells the reader their declared regime
    was not understood. Task 7 adds an unscoped-exposure risk."""
    risks = _risks(make_profile, narrator, regulatory=["Totally Made Up Act"])
    assert risks == []


# --- operational risks ----------------------------------------------------


@pytest.mark.parametrize("sla", ["99.95%", "99.9%", "99.99%", "99.9"])
def test_a_tight_sla_produces_an_error_budget_risk(make_profile, narrator, sla):
    risks = _risks(make_profile, narrator, regulatory=["SOX"], uptime_sla=sla)
    ops = [r for r in risks if r.id.startswith("OPS-")]
    assert len(ops) == 1
    assert ops[0].severity.value == "medium"
    assert "blue/green" in ops[0].mitigation


@pytest.mark.parametrize("sla", ["99.5%", "99%", "95%", None])
def test_a_loose_sla_produces_no_error_budget_risk(make_profile, narrator, sla):
    risks = _risks(make_profile, narrator, regulatory=["SOX"], uptime_sla=sla)
    assert [r for r in risks if r.id.startswith("OPS-")] == []


def test_no_declared_regulation_produces_an_unscoped_compliance_risk(make_profile, narrator):
    risks = _risks(make_profile, narrator, regulatory=[])
    ops = [r for r in risks if r.id.startswith("OPS-")]
    assert len(ops) == 1
    assert "unscoped" in ops[0].description
    assert ops[0].severity.value == "medium"


def test_both_operational_risks_can_fire_together_with_distinct_ids(make_profile, narrator):
    risks = _risks(make_profile, narrator, regulatory=[], uptime_sla="99.95%")
    ops = [r for r in risks if r.id.startswith("OPS-")]
    assert [r.id for r in ops] == ["OPS-01", "OPS-02"]


def test_has_critical_reflects_the_register(make_profile, narrator):
    pci = risk_compliance.run(
        make_profile(constraints=Constraints(regulatory=["PCI DSS"])), narrator
    )
    sox = risk_compliance.run(
        make_profile(constraints=Constraints(regulatory=["SOX"])), narrator
    )
    assert pci.has_critical
    assert not sox.has_critical


def test_summary_is_produced_even_with_no_risks(make_profile, narrator):
    finding = risk_compliance.run(
        make_profile(constraints=Constraints(regulatory=["Unknown Act"])), narrator
    )
    assert finding.risks == []
    assert finding.summary.strip()
