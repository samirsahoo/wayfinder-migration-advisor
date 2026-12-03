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


# --- normalization (was: the silent-miss bug) -----------------------------


@pytest.mark.parametrize(
    "spelling",
    ["PCI DSS", "PCI-DSS", "pci_dss", "PCI  DSS", "pci dss", "PCIDSS", "pci", "  PCI-DSS  "],
)
def test_every_pci_spelling_resolves_to_the_same_critical_risk(make_profile, narrator, spelling):
    """Lookup used to be exact-match on `.lower()`, so a hyphen or underscore
    made a CRITICAL regulation vanish with no warning and the report said the
    system carried no compliance risk. That was the most dangerous failure mode
    in the tool."""
    risks = _risks(make_profile, narrator, regulatory=[spelling])
    reg = [r for r in risks if r.id.startswith("REG-")]
    assert len(reg) == 1, spelling
    assert reg[0].severity.value == "critical"


@pytest.mark.parametrize(
    "spelling,expected_fragment",
    [
        ("mifid2", "trade reporting"),
        ("MiFID 2", "trade reporting"),
        ("mifid-ii", "trade reporting"),
        ("Sarbanes Oxley", "audit trail"),
        ("sarbanes-oxley", "audit trail"),
        ("GDPR (EU)", "residency"),
        ("gdpr_eu", "residency"),
    ],
)
def test_common_alternative_names_resolve(make_profile, narrator, spelling, expected_fragment):
    risks = _risks(make_profile, narrator, regulatory=[spelling])
    reg = [r for r in risks if r.id.startswith("REG-")]
    assert reg, spelling
    assert expected_fragment in reg[0].description


@pytest.mark.parametrize(
    "regulation",
    ["DORA", "PSD2", "NIS2", "Basel III", "SOC 2", "HIPAA", "EU AI Act", "RBI"],
)
def test_the_expanded_knowledge_base_covers_each_new_regime(make_profile, narrator, regulation):
    risks = _risks(make_profile, narrator, regulatory=[regulation])
    reg = [r for r in risks if r.id.startswith("REG-")]
    assert reg, regulation
    assert reg[0].description.startswith(f"[{regulation}]")
    assert reg[0].mitigation.strip()


def test_an_unrecognized_regulation_is_reported_not_ignored(make_profile, narrator):
    """Silence here is the dangerous case: a reader cannot tell "no risk" from
    "your regime was not understood"."""
    risks = _risks(make_profile, narrator, regulatory=["Totally Made Up Act"])
    assert len(risks) == 1
    assert risks[0].id.startswith("OPS-")
    assert "Totally Made Up Act" in risks[0].description
    assert "not recognised" in risks[0].description
    assert risks[0].severity.value == "medium"


def test_a_recognized_regime_alongside_an_unrecognized_one_reports_both(make_profile, narrator):
    risks = _risks(make_profile, narrator, regulatory=["PCI DSS", "Imaginary Act"])
    assert any(r.severity.value == "critical" for r in risks)
    assert any("Imaginary Act" in r.description for r in risks)


def test_the_original_four_regimes_keep_their_severities(make_profile, narrator):
    """The expansion must not perturb what was already documented."""
    expected = {"GDPR": "high", "PCI DSS": "critical", "MiFID II": "high", "SOX": "medium"}
    for regulation, severity in expected.items():
        risks = _risks(make_profile, narrator, regulatory=[regulation])
        reg = [r for r in risks if r.id.startswith("REG-")]
        assert reg[0].severity.value == severity, regulation


def test_duplicate_regulation_names_are_not_double_counted(make_profile, narrator):
    """A profile listing the same regime twice, or under two spellings, must
    not inflate the risk register -- which would also inflate the cost tier."""
    risks = _risks(make_profile, narrator, regulatory=["PCI DSS", "PCI-DSS", "pci_dss"])
    reg = [r for r in risks if r.id.startswith("REG-")]
    assert len(reg) == 1


def test_normalisation_collapses_punctuation_and_case():
    from wayfinder.agents.risk_compliance import _normalise_regulation

    for raw in ["PCI DSS", "pci-dss", "PCI_DSS", "  PCI   DSS  ", "Pci.Dss"]:
        assert _normalise_regulation(raw) == "pci dss", raw


def test_an_empty_or_whitespace_regulation_name_is_ignored_quietly(make_profile, narrator):
    """A trailing blank list entry in YAML is a typo, not a declared regime."""
    risks = _risks(make_profile, narrator, regulatory=["PCI DSS", "", "   "])
    reg = [r for r in risks if r.id.startswith("REG-")]
    assert len(reg) == 1
    assert not any("not recognised" in r.description for r in risks)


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


def test_summary_is_produced_even_with_a_single_risk(make_profile, narrator):
    finding = risk_compliance.run(
        make_profile(constraints=Constraints(regulatory=["Unknown Act"])), narrator
    )
    assert len(finding.risks) == 1
    assert finding.summary.strip()


def test_a_profile_declaring_only_blank_regimes_is_still_flagged_unscoped(
    make_profile, narrator
):
    """`regulatory: ['', '  ']` has declared nothing. Testing the raw list for
    emptiness would let it escape the unscoped-exposure warning on a
    technicality, which is the same silent-miss failure in a new disguise."""
    finding = risk_compliance.run(
        make_profile(constraints=Constraints(regulatory=["", "   "])), narrator
    )
    assert len(finding.risks) == 1
    assert "unscoped" in finding.risks[0].description
