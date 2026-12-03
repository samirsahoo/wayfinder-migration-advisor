"""Typed data model for Wayfinder.

Everything that flows through the agent graph is a plain, validated Pydantic
model. Agents read a `SystemProfile` plus the findings produced by earlier
agents, and append their own typed finding to `AdvisoryState.findings` -- the
graph never passes free-text blobs between nodes.
"""

from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class MigrationPattern(str, Enum):
    """The classic "6 R's" of cloud migration, used as a controlled vocabulary
    so agent output is comparable across runs instead of free-text guesses."""

    REHOST = "rehost"
    REPLATFORM = "replatform"
    REFACTOR = "refactor"
    REPURCHASE = "repurchase"
    RETAIN = "retain"
    RETIRE = "retire"


class RiskSeverity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class CostTier(str, Enum):
    S = "S"  # weeks, single team
    M = "M"  # one quarter, single team
    L = "L"  # two-three quarters, multiple teams
    XL = "XL"  # 12+ months, programme-level


class VolumeClass(str, Enum):
    """How much data has to move, which drives the migration mechanism."""

    S = "S"  # under 100k transactions a day
    M = "M"  # under 2M
    L = "L"  # under 20M
    XL = "XL"  # 20M and above


class MigrationMechanism(str, Enum):
    """How the data gets from the legacy store to the target."""

    DUMP_RESTORE = "dump_restore"
    CDC_REPLICATION = "cdc_replication"
    DUAL_WRITE = "dual_write"


class CurrentStack(BaseModel):
    languages: list[str] = Field(default_factory=list)
    frameworks: list[str] = Field(default_factory=list)
    database: str = "unknown"
    deployment: str = "unknown"
    integration: list[str] = Field(default_factory=list)


class Scale(BaseModel):
    """Declared volumes. All non-negative.

    `ge=0` is not cosmetic. A sign typo on `peak_tps: 1800` used to validate
    and then fail every `> 500` comparison in discovery and
    cloud_architecture, so the load-test dependency risk and the read-replica
    service both disappeared, readiness went *up*, the service split shrank,
    and the cost tier could fall -- a materially different roadmap, with
    nothing printed to say so. `daily_transactions: -999999999` classified as
    data volume class S, the smallest.

    Zero is allowed: a system with no recorded traffic yet is a real case, and
    the agents treat a missing value and zero alike.
    """

    daily_transactions: Optional[int] = Field(default=None, ge=0)
    peak_tps: Optional[int] = Field(default=None, ge=0)
    users: Optional[int] = Field(default=None, ge=0)


class Constraints(BaseModel):
    data_residency: Optional[str] = None
    regulatory: list[str] = Field(default_factory=list)
    uptime_sla: Optional[str] = None
    change_window: Optional[str] = None


class SystemProfile(BaseModel):
    """The input to a Wayfinder run: a description of one legacy system,
    written by a human (an architect, typically) as YAML."""

    name: str
    description: str = ""
    industry: str = "general"
    current_stack: CurrentStack = Field(default_factory=CurrentStack)
    scale: Scale = Field(default_factory=Scale)
    constraints: Constraints = Field(default_factory=Constraints)
    business_drivers: list[str] = Field(default_factory=list)


class DiscoveryFinding(BaseModel):
    readiness_score: int = Field(ge=0, le=100)
    #: The score before clamping. A system can compute far below the floor, and
    #: without this a clamped 5 and a genuine 5 are indistinguishable -- so a
    #: reader cannot tell how far below the floor the system really is, and the
    #: score silently stops discriminating.
    raw_score: int = 0
    score_floored: bool = False
    complexity_signals: list[str]
    dependency_risks: list[str]
    summary: str


class ArchitectureRecommendation(BaseModel):
    target_cloud: str
    migration_pattern: MigrationPattern
    candidate_services: list[str]
    #: Per-component pattern. `migration_pattern` above is the headline verdict
    #: for the system; this is where RETIRE, REPURCHASE and RETAIN become
    #: reachable, since the headline heuristic can only produce the other three.
    component_patterns: dict[str, MigrationPattern] = Field(default_factory=dict)
    well_architected_notes: dict[str, str]
    summary: str


class RiskFinding(BaseModel):
    id: str
    description: str
    severity: RiskSeverity
    mitigation: str


class RiskComplianceFinding(BaseModel):
    risks: list[RiskFinding]
    summary: str

    @property
    def has_critical(self) -> bool:
        return any(r.severity == RiskSeverity.CRITICAL for r in self.risks)


class CostRoiFinding(BaseModel):
    cost_tier: CostTier
    estimated_duration_months: int
    three_year_tco_note: str
    projected_efficiency_gain_pct: int
    summary: str


class DataMigrationFinding(BaseModel):
    """The data tier's own assessment: what is being migrated, from what, and
    whether the move can be undone."""

    database_product: str
    database_version: Optional[str] = None
    version_recognised: bool = False
    end_of_support: bool = False
    end_of_support_date: Optional[str] = None
    eol_verified_on: str
    volume_class: VolumeClass
    mechanism: MigrationMechanism
    reversible: bool
    summary: str


class DriverAssessment(BaseModel):
    """One stated business driver, and whether the recommendation delivers it."""

    driver: str
    category: str
    delivered: bool
    kpi: str
    first_observable_phase: str


class BusinessValueFinding(BaseModel):
    """Whether the recommended pattern delivers the business case.

    `unmet_drivers` is the field that earns this agent its place: it names the
    goals the roadmap will not achieve, which is what a sponsor needs to see
    before approving it.
    """

    assessments: list[DriverAssessment]
    unmet_drivers: list[str]
    unclassified_drivers: list[str]
    summary: str


class OperatingModelFinding(BaseModel):
    """Who runs the result: squad count, topology, skills gap, on-call rota."""

    squad_count: int
    topology: list[str]
    skills_gap: list[str]
    on_call_model: str
    summary: str


class GovernanceStatus(str, Enum):
    """The closed vocabulary of governance outcomes.

    ``PENDING`` is the gate's initial state only -- it is never a valid answer
    from a reviewer, and the graph rejects it on resume. Keeping it in the enum
    rather than dropping it means a stored pre-decision state still validates.
    """

    APPROVED = "approved"
    CHANGES_REQUESTED = "changes_requested"
    PENDING = "pending"


class GovernanceDecision(BaseModel):
    status: GovernanceStatus
    reviewer_note: str = ""


class MigrationPhase(BaseModel):
    name: str
    duration_weeks: int
    goal: str
    exit_criteria: list[str]


class AdvisoryReport(BaseModel):
    """The final synthesized artifact -- what a human actually reads."""

    system_name: str
    executive_summary: str
    phases: list[MigrationPhase]
    top_risks: list[RiskFinding]
    governance: GovernanceDecision
    #: Whether the run took the escalation path. graph.py's escalation_node
    #: claimed this "shows up in the final report"; there was no field for it.
    escalated: bool = False
