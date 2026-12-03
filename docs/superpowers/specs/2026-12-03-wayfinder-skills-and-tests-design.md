# Design: more agent skills, Claude Code skills, and a real test suite for Wayfinder

Date: 2026-12-03
Status: proposed
Branch: `feat/skills-and-tests`

## 1. Intent and why

Wayfinder's pitch is that it is the *honest* agentic-AI demo: every number traces
to a named, inspectable heuristic, and nothing ships without a human gate. Two
things undercut that pitch today.

**The test suite does not exist.** `README.md` describes `tests/test_graph.py`,
lists it in the project structure, and states "Six tests, all offline". There is
no `tests/` directory in the repository. For a project whose selling point is
auditability, the missing artifact is the one that proves the audit. This is the
single most damaging defect in the repo.

**Several documented behaviours are not implemented.** The code's own docstrings
and the README claim behaviour the code does not have (listed in section 5).
Each one is a small lie in a project that markets its own candour.

Separately, the advisor collects six input fields it never reads, and three of
the six migration patterns in its controlled vocabulary are unreachable. There
is real analytical capability to add, and the inputs for it are already parsed
and validated.

The goal is therefore: make the README true, add genuine analytical capability,
and add a Claude Code skill set so the tool is usable as an engineering workflow
and not only as a CLI.

## 2. Goals

1. A test suite that actually exists, runs fully offline with no API key, and
   pins every number the README quotes.
2. New agent capability that reads the inputs currently ignored
   (`business_drivers`, `current_stack.database`, `industry`, `description`,
   `scale.users`, `scale.daily_transactions`).
3. `RETIRE`, `REPURCHASE` and `RETAIN` become reachable, so the "6 R's"
   controlled vocabulary is not two-thirds decorative.
4. The human governance gate becomes enforceable rather than documented: a
   CRITICAL risk requires a non-empty reviewer note, and a malformed decision
   payload fails loudly instead of defaulting to approval.
5. A `.claude/skills/` set that lets Claude Code author a profile, run an
   assessment, review a roadmap, and extend the regulation knowledge base.
6. Every claim in `README.md` is either true or removed.

## 3. Non-goals

- No production migration-planning product. This stays a portfolio-grade
  reference implementation, and the "Honest limitations" section stays.
- No persistent checkpointer (Postgres/Redis). `MemorySaver` stays; the README's
  contradictory claim about surviving a process restart gets corrected instead.
- No real LLM calls in tests, ever. `AnthropicNarrator` is tested with a
  monkeypatched client only.
- No new CLI subcommands beyond `run`. No web UI, no API server.
- No expansion of the regulation knowledge base into a compliance catalogue. It
  grows from 4 to roughly a dozen entries as a demonstration of the mechanism,
  and the README keeps saying so.

## 4. Anti-goals

Things that would make this a failure even if the tests pass:

- **A test suite that only asserts the code does what the code does.** Golden
  snapshot tests on the two examples are necessary but not sufficient; if a
  heuristic is wrong, a snapshot test blesses the wrong answer. Every agent needs
  threshold tests written from the *intent* of the heuristic, not from its
  current output.
- **New agents that are prose generators.** A new agent that only reformats its
  inputs into a sentence adds report length and no analysis. Each new agent must
  make a decision a reader could disagree with.
- **Breaking the zero-setup promise.** `pip install -e .` then
  `wayfinder run examples/...` must still work offline, first try, in under a
  second.
- **Readiness scores that all pin to the floor.** See section 5.5.

## 5. Current state: what is actually wrong

Verified by reading the code and running both examples against the installed
dependency set (Python 3.14.2, langgraph 1.2.25, pydantic 2.14.4).

### 5.1 Missing tests

`README.md` lines 140 and 143-149 promise `tests/test_graph.py` and six named
tests. No `tests/` directory exists.

**They existed and were deleted by accident.** The file is in git history at
`396cfa8^:tests/test_graph.py`, 128 lines, six tests mapping one-to-one onto
README line 149. Commit `396cfa8` "Delete tests directory" removed it together
with a stray `tests/AISDLC-Blueprint.pptx`; the deletion of the tests looks like
collateral damage from cleaning up the binary.

They are **rewritten, not restored.** All six resume the graph with
`{"status": "approved", "note": ""}` against profiles carrying PCI DSS, so every
one of them raises `GovernanceError` under the enforcement in 8.3. The recovered
file is still useful as the specification of what the six must assert, and the
rewritten versions keep their names so the README's claim is literally true. One
of them, `test_low_risk_profile_does_not_escalate`, builds a synthetic
non-escalating profile inline — which is why 5.7's gap was never caught.

### 5.2 Governance gate is advisory, not enforced

- `agents/governance.py` module docstring: "a critical risk automatically
  demands a documented reviewer note rather than a rubber stamp." Nothing in the
  module reads the risk severity when validating the decision. An empty note on a
  CRITICAL finding is accepted.
- `graph.py` line 121: `decision.get("status", "approved")`. A resume payload
  with no `status` key is silently treated as an approval. A governance gate that
  defaults to "approved" on malformed input is worse than no gate, because the
  report then carries a `status: approved` that no human produced.
- `GovernanceDecision.status` is an unvalidated `str`. `status="banana"` is
  accepted by the model and rendered into the report.

### 5.3 Escalation does not reach the report

`graph.py` `escalation_node` comment: "The graph records that escalation happened
so it shows up in the final report". `AdvisoryReport` has no escalation field and
`report.render_markdown` never mentions it. The fact reaches the interrupt
payload only.

### 5.4 Regulation lookup is exact-match and silent

`REGULATION_KNOWLEDGE_BASE.get(reg.lower(), [])` means `"PCI-DSS"`, `"pci_dss"`
and `"PCI  DSS"` all find nothing and produce no warning. A user who writes the
regulation name with a hyphen gets a report with a silently empty risk register,
which is the most dangerous possible failure mode for this tool.

### 5.5 The readiness score saturates

`discovery.run` computes `score = 100 - 12*len(signals) - 6*len(risks) - 5`,
then `max(5, min(100, score))`. The trading example's raw score is **-14**, so
it is clamped to 5. The score is saturated: no additional signal can move it, and
two systems of very different quality both report 5/100. The clamp is invisible
in the output, so a reader cannot tell a genuine 5 from a clamped -40.

### 5.6 Three of the six R's are unreachable

`_choose_pattern` returns only `REPLATFORM`, `REFACTOR` or `REHOST`.
`REPURCHASE`, `RETAIN` and `RETIRE` exist in `MigrationPattern` and can never be
produced.

### 5.7 Both example profiles escalate

Both `legacy_trading_platform.yaml` and `retail_order_platform.yaml` declare
`PCI DSS`, which the knowledge base rates CRITICAL. Both therefore take the
`risk -> escalation -> cost` path. The README's promised test "a PCI-DSS profile
correctly escalates and a low-risk one doesn't" cannot be written against the
shipped examples, because there is no non-escalating example.

### 5.8 Ignored inputs

Parsed, validated, and read by no agent: `business_drivers`, `industry`,
`description`, `current_stack.database`, `scale.users`,
`scale.daily_transactions`. Notably `database: "Oracle 11g (on-prem)"` — an
end-of-support database — produces no signal of any kind.

### 5.9 Smaller defects

- `cli.py`: `--auto-approve` and `--reject` are not mutually exclusive;
  passing both silently approves.
- `cli.py`: no error handling. A missing file, malformed YAML or a profile that
  fails validation produces a raw traceback.
- `cli.py`: at the interactive gate with no TTY, `console.input` raises.
- `cost_roi.run`: `tco_note` is an f-string with no placeholders.
- `pyproject.toml`: `license = { text = "MIT" }` as a TOML table is deprecated by
  setuptools and warns on every install.
- `examples/claude-code-for-engineers-outline.txt` is a presentation outline
  unrelated to the tool, sitting in `examples/` next to the profile YAMLs.
- `llm.py` defaults to model id `claude-sonnet-4-5`, which is stale.

## 6. Baseline: the numbers to protect

Captured from the installed dependency set before any change. These become
golden tests in Stage A and are re-derived in Stages B and C.

| | Core Trading Ledger | Order Management Service |
|---|---|---|
| readiness | 5/100 (raw -14, clamped) | 82/100 |
| complexity signals | 8 | 1 |
| dependency risks | 3 | 1 |
| pattern | `refactor` | `replatform` |
| target cloud | AWS + IBM Cloud (dual) | AWS |
| candidate services | 7 | 4 |
| risks | REG-01 high, REG-02 critical, REG-03 high, OPS-01 medium | REG-01 critical |
| cost tier | XL, 14 months | L, 9 months |
| efficiency gain | 45% | 18% |
| escalated | true | true |
| phases (weeks) | 8 / 31 / 8 / 9 = 56 | 5 / 20 / 5 / 6 = 36 |

## 7. Approaches considered

Three were put to the project owner.

**A — Additive agents; `discovery`'s scoring formula untouched.** New capability
lands in new agent nodes with their own typed findings. Database-EOL, business
driver and operating-model analysis never feed `discovery`'s deduction, so every
number in section 6 holds exactly and becomes a golden test.
*Trades off:* readiness stays a shallow 4-signal count and the trading profile
stays pinned at the clamp floor.

**B — A, plus deeper `discovery` scoring; README numbers updated.** Database EOL,
scale and `industry` also become discovery signals, and data-migration
complexity feeds cost sizing. More honest modelling, but every documented number
moves. Specifically a database-EOL signal costs retail 12 points, taking it
82 → 70, which flips it from `replatform` to `refactor` and destroys the
"watch it discriminate between a high-risk and a low-risk system" example.
*Trades off:* the README demo block and both documented example outputs must be
regenerated.

**C — Rewrite scoring as a weighted, non-saturating model.** Weight signals by
severity rather than counting them flat, cap each category's contribution, so a
very legacy system lands around 15-25 instead of pinning at 5 and further
signals still move the number. Then re-derive the `45`/`75` pattern thresholds
against the new distribution.
*Trades off:* largest blast radius. README, both examples' documented outputs and
the pattern thresholds all need re-derivation. It is a redesign, not an
improvement, and done alone it would land new scoring with no new capability to
score.

**Decision: all three, in the order A, B, then C**, as three separately
reviewable stages, each ending with a green test suite and a commit. The project
owner chose this explicitly after being told the cost: Stage B rewrites the
documented numbers and Stage C rewrites them again. That is accepted, because
each stage is independently reviewable and the golden tests are updated in the
same commit that changes the behaviour they pin — which is exactly the workflow
the test suite is supposed to enable, so the staging doubles as a demonstration
of it.

Also decided by the project owner: the critical-risk reviewer note is
**enforced, with the demo fixed** rather than enforced strictly or left alone.
`--auto-approve` supplies an explicit auto-approval note that is recorded in the
report, so the governance rule is real and the README's zero-setup demo keeps
working with one visible line changed. The stricter option — a CRITICAL risk
makes `--auto-approve` exit non-zero — was rejected because it breaks every CI
usage of the shipped examples, both of which carry a CRITICAL risk.

## 8. Stage A — additive capability, enforcement, and the test suite

Nothing in Stage A changes any number in section 6. That is the stage's
acceptance criterion.

### 8.1 New agents

Each is a pure function `(SystemProfile, ...prior findings, Narrator) -> Finding`,
matching the existing convention, with a new typed finding in `models.py`, a new
graph node, and a new report section.

**`agents/data_migration.py` → `DataMigrationFinding`**
Reads `current_stack.database` and `scale.daily_transactions`.
- Database end-of-support detection against a named table of versions
  (Oracle 11g/12c, SQL Server 2012/2014, MySQL 5.x, PostgreSQL ≤ 11, DB2 9.x).
  Parsed from the free-text `database` string by product + version token.
- Data-volume class from `daily_transactions` (S < 100k, M < 2M, L < 20M, XL
  above), used to choose the migration mechanism.
- Mechanism decision: `dump_restore` when volume is small and the change window
  is permissive; `cdc_replication` when the change window is narrow or volume is
  L+; `dual_write` when the uptime SLA leaves no cutover window. This is a real
  decision a reader can disagree with, driven by `constraints.change_window` and
  `constraints.uptime_sla`.
- A reversibility note: whether the chosen mechanism supports rollback after
  cutover, which `dump_restore` at XL volume does not.

**`agents/business_value.py` → `BusinessValueFinding`**
Reads `business_drivers` and `industry`. This is the agent that makes the tool
answer "will this migration do what we are buying it for?".
- Each driver is classified against a keyword taxonomy (time-to-market, cost,
  scalability, resilience, compliance, analytics, talent).
- Each class is mapped to the migration pattern that delivers it, and a driver
  is flagged **unmet** when the recommended pattern cannot deliver it. The
  motivating case: `"reduce time-to-market from 6 months to 6 weeks"` is a
  time-to-market driver, and `REHOST` does not change deployment cadence, so a
  rehost recommendation against that driver is a flagged contradiction.
- Each met driver gets a measurable KPI and the phase in which it should first
  be observable.
- An unclassifiable driver is reported as such rather than silently dropped.

**`agents/operating_model.py` → `OperatingModelFinding`**
Reads `scale.users` and the architecture's `candidate_services`.
- Squad count from service count, assuming a two-pizza team per 2-3 services,
  floored at one.
- Team topology per Skelton/Pais vocabulary: stream-aligned squads, plus a
  platform team once squad count exceeds two, plus an enabling team when the
  discovery signals show legacy languages the squads are unlikely to know.
- Skills gap: the set difference between the legacy stack's languages and
  frameworks and what the target architecture needs.
- On-call model from the uptime SLA: business-hours, extended, or follow-the-sun.

### 8.2 Per-component migration patterns

`ArchitectureRecommendation` gains
`component_patterns: dict[str, MigrationPattern]`. The headline
`migration_pattern` field is unchanged, so section 6 holds.

Assignment rules, which make the three dead enum values reachable:
- An adapter for a tightly-coupled legacy channel (FTP, CORBA) → `RETIRE`, on
  the basis that the channel itself should not survive the migration.
- A component matching a commodity capability keyword (reporting, notification,
  scheduling, document generation) → `REPURCHASE`.
- A component whose only driver is a declared data-residency constraint →
  `RETAIN`.
- Everything else inherits the headline pattern.

### 8.3 Enforced governance

- New `GovernanceStatus(str, Enum)`: `APPROVED`, `CHANGES_REQUESTED`, `PENDING`.
  `GovernanceDecision.status` is retyped to it.
- New `GovernanceError(Exception)` in a new `errors.py`.
- `graph.py` `governance_node` validation, replacing
  `decision.get("status", "approved")`:
  - resume payload is not a dict and not a recognised status string →
    `GovernanceError`;
  - `status` key missing or not a `GovernanceStatus` value → `GovernanceError`.
    **There is no default.**
  - any CRITICAL risk present, `status == APPROVED`, and `note` empty or
    whitespace → `GovernanceError` naming the rule.
- `cli.py` validates the same rule *before* resuming, so the interactive user is
  re-prompted for a note rather than meeting an exception. The graph check stays
  as the authoritative one; the CLI check is a convenience. Defence in depth, and
  both are tested.
- `--auto-approve` sends the note
  `"auto-approved in non-interactive mode; CRITICAL risk acknowledged"`.
  New `--approve-note NOTE` overrides it. The note is rendered in the report, so
  an auto-approval is visibly an auto-approval.

### 8.4 Escalation reaches the report

`AdvisoryReport` gains `escalated: bool = False`, set from graph state.
`render_markdown` renders an explicit line under the governance status when it is
true, naming the critical finding that caused the escalation.

### 8.5 Regulation knowledge base

- Keys normalised through `_normalise_regulation`: casefold, strip, collapse all
  non-alphanumeric runs to a single space. `"PCI-DSS"`, `"pci_dss"`,
  `"PCI  DSS"` and `"pci dss"` all hit the same entry.
- An alias table for common spellings (`"pci"`, `"pcidss"`, `"gdpr eu"`,
  `"mifid2"`, `"mifid 2"`, `"sarbanes oxley"`).
- Entries added: DORA, PSD2, NIS2, Basel III, SOC 2, HIPAA, EU AI Act, RBI data
  localisation. Existing four unchanged.
- **An unrecognised regulation is no longer silent.** It produces an
  `OPS-nn` MEDIUM risk stating the name was not recognised and the exposure is
  unscoped. This is the fix for 5.4's dangerous failure mode.
- Neither example declares a new or misspelled regulation, so section 6 holds.

### 8.6 Score-floor visibility

`DiscoveryFinding` gains `raw_score: int` and `score_floored: bool`.
`readiness_score` keeps its clamped value and its `ge=0, le=100` bound, so
section 6 holds. The report states when a score is floored and gives the raw
value, so a clamped 5 is distinguishable from a genuine 5. This is the minimum
honest treatment of 5.5 without moving any number, and it sets up Stage C.

### 8.7 Third example profile

`examples/internal_reporting_tool.yaml`: a modern, low-risk, non-escalating
system with no CRITICAL regulation — SOX only, which is MEDIUM. This makes the
README's promised escalation-discrimination test writable, and gives the
`REPURCHASE` component rule a natural subject.

### 8.8 Claude Code skills

In `.claude/skills/<name>/SKILL.md`, each with `name` and `description`
frontmatter.

- **`wayfinder-profile-authoring`** — interview a human about a legacy system and
  emit a valid `SystemProfile` YAML. Carries the field reference, the regulation
  names the knowledge base recognises, and the rule that `data_residency` needs
  `"+"` or `" and "` to trigger a dual-cloud recommendation.
- **`wayfinder-run-assessment`** — run the CLI, read the governance gate, decide
  approve vs request-changes, write the report. Carries the enforced
  reviewer-note rule and the exit codes.
- **`wayfinder-roadmap-review`** — critique a generated roadmap *against the
  heuristic that produced each number*, with a pointer to the function for each
  field. The anti-goal is a review that re-states the report.
- **`wayfinder-extend-regulations`** — the procedure for adding a regulation:
  knowledge-base entry, alias, test, README table row. Encodes the project's own
  rule that a new entry without a test is incomplete.

A test validates that every `SKILL.md` has parseable frontmatter with a `name`
matching its directory and a non-empty `description`.

### 8.9 Test suite

`pytest` only, fully offline, no network, no API key. New `[tool.pytest.ini_options]`
in `pyproject.toml` setting `testpaths = ["tests"]` and `-q`.

| File | Covers |
|---|---|
| `conftest.py` | profile fixtures loaded from `examples/`, a `MockNarrator`, a compiled-graph factory, a recording fake narrator |
| `test_models.py` | validation bounds (`readiness_score` 0-100), enum round-trips, `has_critical` |
| `test_discovery.py` | each signal family fires exactly once; thresholds at integration fan-out 3 vs 4 and peak TPS 500 vs 501; `-5` unscoped-compliance deduction; clamp at 5 with `score_floored` set; a pristine modern stack scores 100 |
| `test_cloud_architecture.py` | pattern boundaries at readiness 44/45/74/75; the `end-of-life` escape to `REFACTOR` below 45; single vs multi-region cloud choice for `"EU"`, `"EU + India"`, `"EU and India"`, `None`; `REHOST` cost-optimization note appended; each `component_patterns` rule including all three previously-dead enum values |
| `test_risk_compliance.py` | every knowledge-base entry reachable; `"PCI-DSS"`/`"pci_dss"`/`"PCI  DSS"` all resolve; unknown regulation produces the unscoped-exposure risk; SLA `99.9` detection incl. the `%`-strip path; risk ids unique and sequential |
| `test_cost_roi.py` | tier boundaries at complexity points 2/3, 5/6, 9/10; efficiency gain clamped at both 15 and 45 |
| `test_governance.py` | phase weeks always sum to `months * 4`; every `max(...)` floor reachable; `top_risks` sorted critical-first and capped at 5; executive summary counts criticals correctly |
| `test_data_migration.py` | EOL detection per database string incl. unparseable input; volume classes at each boundary; each mechanism decision; reversibility note |
| `test_business_value.py` | each driver class; the `REHOST` vs time-to-market contradiction is flagged unmet; unclassifiable driver reported not dropped; empty `business_drivers` |
| `test_operating_model.py` | squad count floors and boundaries; platform team appears above two squads; enabling team on legacy-language signals; on-call model per SLA |
| `test_graph.py` | **the six tests the README promises**, plus: escalation routing both ways using the new third profile; interrupt-then-resume round trip on all three profiles (the only real check of the serde allow-list); malformed resume payload raises instead of approving; empty note on a CRITICAL risk raises; a **serde allow-list completeness test** that walks `models.py` for `BaseModel`/`Enum` subclasses and asserts each is in `_CHECKPOINT_SERDE`'s allow-list — the behaviour `graph.py`'s comment already claims is tested |
| `test_llm.py` | `MockNarrator` single-line, multi-line and empty-brief branches; `get_narrator` returns `MockNarrator` by default, honours the env var case-insensitively, and raises on an unknown provider; `AnthropicNarrator` with a monkeypatched client asserting the model id, that `max_tokens` is passed, and that non-text blocks are filtered |
| `test_report.py` | every section renders; empty risk list renders the no-risks line; escalation line appears only when escalated; the floored-score line; severity markers for all four levels |
| `test_cli.py` | `main([...])` with `--auto-approve`, with `--reject NOTE`, with `--out tmp_path`; `--auto-approve --reject` rejected by argparse; missing file, malformed YAML and an invalid profile each exit non-zero with a message and no traceback; `--approve-note` lands in the report; no-TTY at the gate exits cleanly |
| `test_examples.py` | all three YAMLs validate; **golden assertions on every number in section 6** |
| `test_skills.py` | every `.claude/skills/*/SKILL.md` has valid frontmatter, `name` matching its directory, non-empty `description` |

### 8.10 Stage A housekeeping

- `pyproject.toml`: `license = "MIT"` as an SPDX string; add
  `[tool.pytest.ini_options]`.
- `cli.py`: mutually-exclusive decision flags; `try/except` around profile
  loading mapping `FileNotFoundError`, `yaml.YAMLError` and
  `pydantic.ValidationError` to exit code 2 with a readable message; exit code 3
  for a non-TTY interactive gate; `GovernanceError` to exit 4. A completed run
  exits 0 whether the decision was approve or request-changes; non-zero means an
  error, never a rejection.
- `cost_roi.py`: drop the placeholder-free f-string prefix.
- Move `examples/claude-code-for-engineers-outline.txt` to `docs/`.
- `llm.py` model default: **left alone in this stage.** Picking a model id from
  memory is how stale ids get written. It is corrected only after loading the
  `claude-api` skill, as its own change.
- README: add the `tests/` tree and the new agents; correct the
  process-restart claim to match the limitations section; update the testing
  paragraph to the real count.

## 9. Stage B — deeper discovery scoring

Numbers move here. Every golden assertion from 8.9 is re-derived in the same
commit as the behaviour change.

- Database EOL becomes a `discovery` complexity signal, not only a
  `DataMigrationFinding` field.
- `industry` contributes a regulated-sector signal (banking, insurance,
  healthcare, public sector) reflecting that compliance drag is real readiness
  drag.
- `scale.users` and `scale.daily_transactions` contribute blast-radius
  dependency risks.
- `description` is scanned for named coupling smells (batch windows, shared
  database, stored procedures, nightly jobs).
- `DataMigrationFinding` complexity feeds `cost_roi._size_effort`, so a hard data
  migration raises the tier. Today cost ignores it entirely.

**Known consequence, accepted by the project owner:** retail picks up a
database-EOL signal, costing 12 points, 82 → 70, which crosses the 75 threshold
and flips `replatform` → `refactor`. The README's high-risk-vs-low-risk
discrimination example is rewritten against the new numbers in the same commit.
The trading profile is already clamped, so Stage B does not move its reported 5
at all — only its `raw_score`. That is precisely the saturation defect Stage C
exists to fix, and Stage B makes it visible: a stage that adds four new signal
families and cannot move the headline number is the argument for Stage C.

### 9.1 Verified end-of-support dates

The EOL table is the one place a wrong fact makes the tool wrong in exactly the
way it claims not to be, so no date goes in from memory. Verified on 2026-12-03:

| Product | End of support | Source |
|---|---|---|
| PostgreSQL 14 | **2026-11-12** (community EOL; 3 weeks ago) | postgresql.org support policy, corroborated by endoflife.ai |
| Oracle Database 11g R2 (11.2) | 2015-01-31 Premier, **2020-12-31 Extended** | Oracle Lifetime Support policy |
| Oracle Database 12c R1 (12.1) | 2018-07-31 Premier, **2022-07-31 Extended** | Oracle Lifetime Support policy |
| SQL Server 2012 | **2022-07-12** Extended | Microsoft product lifecycle |
| SQL Server 2014 | **2024-07-09** Extended | Microsoft product lifecycle |

PostgreSQL 14's EOL **is confirmed passed**, so the 82 → 70 → `refactor` flip
described above is a genuine finding about the retail example, not an artifact of
the model. That is the outcome to want: the example profile really does name an
out-of-support database, and until Stage B the tool says nothing about it.

MySQL 5.x and DB2 9.x are named as table candidates but their dates are **not yet
verified**. The builder verifies each against a primary vendor source before
adding it, or omits it. An unverified entry is worse than a missing one.

The table needs a maintenance note in the README: these dates age, and a tool
that hard-codes support dates is wrong by default a year later. Each entry
carries the date it was verified.

## 10. Stage C — weighted, non-saturating scoring

- Each signal carries a weight by kind rather than a flat 12: an end-of-life
  framework is not equivalent to being on-premises.
- Per-category caps, so eight integration signals cannot alone exhaust the
  score.
- A floor that is approached asymptotically rather than clamped, so a very
  legacy system lands around 15-25 and further signals still move it. The clamp,
  `raw_score` and `score_floored` from 8.6 are then removable, and
  `score_floored` should become permanently false — a test asserts that.
- The `45`/`75` pattern thresholds are re-derived against the new distribution
  rather than carried over, since they were calibrated for the flat model.
- A rationale table in `DiscoveryFinding` giving the per-signal weight and
  running total, so the score is inspectable line by line — which is the
  project's whole stated premise, and the strongest argument for the rewrite.
- All goldens and README numbers re-derived once more.

## 11. Constraints

- Python ≥ 3.10 per `pyproject.toml`. Development is on 3.14.2; nothing may use
  3.11+ syntax.
- Offline, zero-config, under a second remains the acceptance bar for
  `wayfinder run examples/...`.
- Existing agent signature convention is kept:
  `run(profile, ...prior findings, narrator) -> Finding`.
- No agent may receive another agent's free text — only typed findings. This is a
  stated anti-prompt-injection constraint in the README and the new agents must
  honour it.
- Any model added to `models.py` must be added to `_CHECKPOINT_SERDE`'s allow
  list; the 8.9 completeness test enforces it.
- Work stays on `feat/skills-and-tests`. Nothing is committed to the parent
  `D:\projects\architect` repository, and nothing is pushed without the owner
  asking.

## 12. Calls settled after the builder check

A reviewer read this document before it was handed over. These are the points it
raised that did not need the project owner, settled here so the builder does not
re-open them. The ones that did need the owner are in section 13.

**12.1 `RETIRE` applies to FTP and CORBA only, not to all of
`TIGHTLY_COUPLED_INTEGRATIONS`.** The wide reading also catches `mq series` and
`soap`, which would make the tool recommend retiring MQ Series on a trading
platform — its messaging backbone, and a recommendation a reviewer would reject
on sight. A tool that produces one obviously wrong line loses the reader's trust
in the other forty. Narrow set, and the exclusion is a documented comment in the
code, not silent.

**12.2 `GovernanceStatus.PENDING` on resume raises `GovernanceError`.** `PENDING`
is the gate's *initial* state and is never a valid human answer. As written, the
8.3 rules let `{"status": "pending", "note": ""}` through: it is a dict, the
status is recognised, and the critical-risk note rule only fires on `APPROVED`.
That yields a finalized report with no approval, no note and exit code 0 — a hole
in the one mechanism the project exists to defend. The CLI can never emit it, so
this costs nothing; it is closed because the gate must be sound against any
caller, and a test targets it.

**12.3 The EOL table is a static version list with a recorded verification date,
not a comparison against `date.today()`.** A date comparison makes
`test_examples.py` goldens change on a calendar boundary with no code change,
which would be a test suite that breaks itself while asleep — unacceptable in the
suite whose absence is defect 5.1. The table carries a
`_VERIFIED_ON = "2026-12-03"` constant that the report cites, so staleness is
visible rather than silent, and refreshing it is a deliberate edit with a test
update. This satisfies 9.1's rule without sacrificing determinism.

**12.4 `REPURCHASE` matches on component *role*, not on the raw slug, and the
third example is named so it cannot self-match.** `_slugify` derives every
component name from the system name, so a system called "Internal Reporting Tool"
would have `internal-reporting-tool-api-gateway` match the commodity keyword
"reporting" and the entire system would be classed `REPURCHASE`. Matching is
therefore against the role suffix (`-api-gateway`, `-domain-service`,
`-<channel>-adapter`) plus a commodity-capability component the decomposer emits
deliberately — never against the base slug. The "system-level buy-not-build
verdict" alternative the reviewer raised is a different feature and is out of
scope.

**12.5 The `wayfinder-run-assessment` skill does not decide at the gate. It
relays.** This is the most important of these calls. Claude Code has no TTY, so a
skill that "decides approve vs request-changes" would drive the CLI with
`--auto-approve` and sign its own reviewer note — making the model the named
reviewer, which is precisely the rubber stamp 8.3 exists to prevent and a direct
contradiction of the README's "nothing ships without a named reviewer". The skill
therefore: runs to the gate, presents the interrupt payload to the human,
**stops**, and on reply passes the human's decision and note through verbatim via
`--approve-note` or `--reject`. It is forbidden from inventing a reviewer note or
paraphrasing one. The skill file states this as its primary constraint, because a
governance gate that an agent can satisfy by itself is decoration — the exact
thing this project was built to argue against.

**12.6 Stage A adds a minimal CI workflow.** Section 7 reasons about "every CI
usage of the shipped examples" and there is no `.github/` in the repository. A
test suite that nobody runs is a variant of the defect being fixed, so Stage A
adds `.github/workflows/tests.yml` running `pytest` on the declared 3.10 floor
and on 3.14, plus both example profiles end-to-end with `--auto-approve`. This is
a small addition beyond the original scope list and is called out here as my
call so the owner can strike it.

## 13. Decisions taken by the project owner after the builder check

**13.1 The example YAML files may be edited to preserve a visible contrast.**
They are illustrative fixtures, not data. Stage B may therefore retune
`retail_order_platform.yaml` — most obviously moving it to a genuinely supported
PostgreSQL version — so that it remains a low-risk `replatform` case after the
database-EOL signal lands, and the README's high-risk-vs-low-risk demo survives.
Target after Stage B and after Stage C: the three examples span three different
patterns, with trading on `refactor`, retail on `replatform`, and the third
profile on `rehost` or `replatform`. Those are now stated outcomes, so Stage C's
re-derivation has a calibration objective and does not merely bless whatever the
new model emits — which was anti-goal #1.

**13.2 `change_window` is classified independently in Stage A; discovery's
over-trigger is fixed in Stage B.** The data-migration agent gets its own
permissiveness classifier, so retail correctly selects `dump_restore` for 80k
transactions a day. Discovery keeps flagging any non-empty window until Stage B,
so Stage A's no-numbers-move criterion holds.
**This leaves a known inconsistency for exactly one stage:** Stage A's retail
report calls the change window narrow in section 1 and permissive in the
data-migration section. It is recorded, not hidden — it goes in the Stage A
commit message, and a test pins both classifications with a comment naming this
decision and the stage that resolves it. Stage B's discovery fix takes retail
+6 points, which is part of that stage's re-derivation.

**13.3 `RETAIN` is proved by unit test in Stage A, not by a real profile.** The
assignment rule is implemented and covered against a synthetic component list, so
goal 3 is met, but `_decompose_services` is not touched in Stage A and trading's
candidate-service count stays at 7. `RETAIN` becomes reachable from real input
only in Stage B, where the service count is free to move.

## 14. Left to the builder

- Internal structure of each new heuristic beyond the decisions named above.
- The exact keyword taxonomies for business-driver classification and commodity
  capability detection, and the exact EOL version table — subject to the
  verification rule in section 9.
- Test parametrisation style, fixture layout, helper functions.
- Report section ordering and wording for the new sections.
- Whether the new graph nodes run between `architecture` and `risk` or after
  `cost`; the constraint is only that `escalation` stays a conditional edge off
  `risk` and `governance` stays last.
- Commit granularity within each stage.
