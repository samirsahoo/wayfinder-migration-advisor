"""Risk & compliance agent: cross-references the profile's stated regulatory
regime against a small knowledge base of concerns, plus scale/SLA-driven
operational risks. This is the agent most directly responsible for keeping
the system credible in a regulated industry -- every risk carries an id so
it can be tracked to closure outside the tool.

Lookup is normalised rather than exact. That matters more than it looks: with
exact matching, a profile written as ``PCI-DSS`` instead of ``PCI DSS`` produced
an empty risk register and no warning, which reads as "this migration carries no
compliance risk" -- the most dangerous thing this tool could say. A regime that
still cannot be resolved is now reported as unscoped exposure instead of being
dropped silently.

The knowledge base is a demonstration of the mechanism, not a compliance
catalogue. Adding a regime is an entry, an alias where the name is commonly
written more than one way, and a test.
"""

from __future__ import annotations

import re

from ..llm import Narrator
from ..models import RiskComplianceFinding, RiskFinding, RiskSeverity, SystemProfile

REGULATION_KNOWLEDGE_BASE: dict[str, list[tuple[str, RiskSeverity, str]]] = {
    "gdpr": [
        (
            "personal data must not leave its declared residency boundary during migration",
            RiskSeverity.HIGH,
            "pin all data-plane resources to in-region cloud accounts; use region-locked replication only",
        )
    ],
    "pci dss": [
        (
            "cardholder data environment scope must be re-certified after any infrastructure change",
            RiskSeverity.CRITICAL,
            "engage the QSA before cutover; segment the CDE in the target architecture from day one",
        )
    ],
    "mifid ii": [
        (
            "trade reporting timeliness (T+1) must be preserved through the migration cutover window",
            RiskSeverity.HIGH,
            "run the legacy and target systems in parallel through at least one full reporting cycle",
        )
    ],
    "sox": [
        (
            "change-management audit trail must remain unbroken across the migration",
            RiskSeverity.MEDIUM,
            "mirror existing approval workflows in the new CI/CD pipeline before decommissioning the old one",
        )
    ],
    "dora": [
        (
            "ICT third-party risk register and exit plan must cover the new cloud provider before go-live",
            RiskSeverity.HIGH,
            "register the provider as a critical ICT supplier and document a tested exit strategy pre-cutover",
        )
    ],
    "psd2": [
        (
            "strong customer authentication flows must be re-tested end to end after the migration",
            RiskSeverity.HIGH,
            "re-run the full SCA conformance suite against the target platform before routing live traffic",
        )
    ],
    "nis2": [
        (
            "incident reporting within 24 hours requires monitoring to be live before cutover, not after",
            RiskSeverity.HIGH,
            "stand up alerting and the incident reporting path in the target platform during the build phase",
        )
    ],
    "basel iii": [
        (
            "risk-data aggregation lineage must remain demonstrable across the migrated data stores",
            RiskSeverity.HIGH,
            "carry data lineage metadata through the migration and reconcile aggregated risk figures in parallel running",
        )
    ],
    "soc 2": [
        (
            "the control evidence trail must stay continuous across the audit period spanning the migration",
            RiskSeverity.MEDIUM,
            "keep legacy and target control evidence collection running concurrently through the full audit window",
        )
    ],
    "hipaa": [
        (
            "protected health information requires a signed BAA with the cloud provider and encryption throughout",
            RiskSeverity.HIGH,
            "execute the BAA before any PHI is staged; enforce encryption at rest and in transit with managed keys",
        )
    ],
    "eu ai act": [
        (
            "any automated decisioning carried into the target platform must retain its risk classification and human-oversight controls",
            RiskSeverity.MEDIUM,
            "inventory automated decisioning in scope, keep its classification, and preserve the human-review step after migration",
        )
    ],
    "rbi": [
        (
            "payment system data must remain stored only in India, which constrains the target region and all backups",
            RiskSeverity.CRITICAL,
            "pin primary, replica and backup storage to in-country regions and evidence it before cutover",
        )
    ],
}

# Alternative spellings that normalise to something other than a knowledge-base
# key. Normalisation already handles case, punctuation and spacing, so this
# table only carries genuinely different names.
REGULATION_ALIASES: dict[str, str] = {
    "pci": "pci dss",
    "pcidss": "pci dss",
    "pcie dss": "pci dss",
    "mifid": "mifid ii",
    "mifid 2": "mifid ii",
    "mifid2": "mifid ii",
    "mifidii": "mifid ii",
    "sarbanes oxley": "sox",
    "sarbanes oxley act": "sox",
    "gdpr eu": "gdpr",
    "eu gdpr": "gdpr",
    "general data protection regulation": "gdpr",
    "basel 3": "basel iii",
    "basel": "basel iii",
    "soc2": "soc 2",
    "soc ii": "soc 2",
    "nis 2": "nis2",
    "psd 2": "psd2",
    "ai act": "eu ai act",
    "euaiact": "eu ai act",
    "rbi data localisation": "rbi",
    "rbi data localization": "rbi",
}

_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def _normalise_regulation(name: str) -> str:
    """Casefold, strip, and collapse every run of non-alphanumeric characters to
    a single space, so ``PCI-DSS``, ``pci_dss`` and ``PCI  DSS`` are one key."""
    return _NON_ALNUM.sub(" ", name.casefold()).strip()


def _resolve_regulation(name: str) -> str | None:
    """Return the knowledge-base key for a declared regime, or None."""
    key = _normalise_regulation(name)
    if not key:
        return None
    if key in REGULATION_KNOWLEDGE_BASE:
        return key
    aliased = REGULATION_ALIASES.get(key)
    if aliased in REGULATION_KNOWLEDGE_BASE:
        return aliased
    squashed = key.replace(" ", "")
    if squashed in REGULATION_ALIASES:
        candidate = REGULATION_ALIASES[squashed]
        if candidate in REGULATION_KNOWLEDGE_BASE:
            return candidate
    return None


def _regulatory_risks(profile: SystemProfile) -> tuple[list[RiskFinding], list[str]]:
    """Return the regulatory risks plus the declared names that did not resolve.

    Unresolved names are returned rather than dropped so the caller can report
    them; an empty risk register and an unrecognised regime must never look the
    same to a reader.
    """
    findings: list[RiskFinding] = []
    unresolved: list[str] = []
    seen: set[str] = set()
    counter = 1

    for declared in profile.constraints.regulatory:
        if not _normalise_regulation(declared):
            # A blank list entry is a YAML typo, not a declared regime.
            continue
        key = _resolve_regulation(declared)
        if key is None:
            if declared not in unresolved:
                unresolved.append(declared)
            continue
        if key in seen:
            # The same regime declared twice, or under two spellings, must not
            # inflate the register -- which would also inflate the cost tier.
            continue
        seen.add(key)
        for description, severity, mitigation in REGULATION_KNOWLEDGE_BASE[key]:
            findings.append(
                RiskFinding(
                    id=f"REG-{counter:02d}",
                    description=f"[{declared}] {description}",
                    severity=severity,
                    mitigation=mitigation,
                )
            )
            counter += 1

    return findings, unresolved


def _operational_risks(profile: SystemProfile, unresolved: list[str]) -> list[RiskFinding]:
    findings: list[RiskFinding] = []
    counter = 1

    def _next_id() -> str:
        nonlocal counter
        risk_id = f"OPS-{counter:02d}"
        counter += 1
        return risk_id

    if profile.constraints.uptime_sla and "99.9" in profile.constraints.uptime_sla.replace("%", ""):
        findings.append(
            RiskFinding(
                id=_next_id(),
                description=f"stated SLA ({profile.constraints.uptime_sla}) leaves very little error budget during cutover",
                severity=RiskSeverity.MEDIUM,
                mitigation="use a blue/green cutover with instant rollback rather than a big-bang switch",
            )
        )
    # Tested on normalised names, not the raw list: a profile declaring only
    # blank entries (`regulatory: ['', '  ']`) has declared nothing, and must
    # not escape the unscoped-exposure warning on a technicality.
    if not any(_normalise_regulation(r) for r in profile.constraints.regulatory):
        findings.append(
            RiskFinding(
                id=_next_id(),
                description="no regulatory regime was declared for this system -- compliance exposure is unscoped",
                severity=RiskSeverity.MEDIUM,
                mitigation="confirm applicable regulation with Legal/Compliance before finalizing the target architecture",
            )
        )
    for name in unresolved:
        findings.append(
            RiskFinding(
                id=_next_id(),
                description=(
                    f"declared regulatory regime '{name}' was not recognised by the advisor's "
                    "knowledge base -- its compliance exposure is unscoped and was not assessed"
                ),
                severity=RiskSeverity.MEDIUM,
                mitigation=(
                    f"confirm the obligations of '{name}' with Legal/Compliance manually, and add it to "
                    "the knowledge base so future assessments cover it"
                ),
            )
        )
    return findings


def run(profile: SystemProfile, narrator: Narrator) -> RiskComplianceFinding:
    regulatory, unresolved = _regulatory_risks(profile)
    risks = regulatory + _operational_risks(profile, unresolved)
    brief = "\n".join(f"- [{r.severity.value.upper()}] {r.description}" for r in risks) or "- no material risks identified"
    summary = narrator.narrate(role="risk & compliance advisor", brief=brief)
    return RiskComplianceFinding(risks=risks, summary=summary)
