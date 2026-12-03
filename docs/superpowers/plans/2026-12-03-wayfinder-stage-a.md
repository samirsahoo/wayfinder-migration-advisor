# Wayfinder Stage A Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give Wayfinder the test suite its README already claims, three new analytical agents, an enforced governance gate, and a Claude Code skill set — without moving a single number the README documents.

**Architecture:** Three new agents follow the existing convention exactly: a pure function `run(profile, ...prior findings, narrator) -> TypedFinding`, a Pydantic finding in `models.py`, an entry in the checkpointer allow-list, a `StateGraph` node, and a report section. Governance enforcement lives in `graph.py` as the authoritative check with a convenience pre-check in `cli.py`. The test suite is written **before** any behaviour change, so the golden numbers are pinned first and every later task proves it did not disturb them.

**Tech Stack:** Python ≥3.10 (dev on 3.14.2), langgraph 1.2.25, pydantic 2.14.4, PyYAML, rich, pytest 9.2.0. No network in tests, ever.

**Spec:** `docs/superpowers/specs/2026-12-03-wayfinder-skills-and-tests-design.md`

## Global Constraints

- Python floor is **3.12** (raised from 3.10 by the owner on 2026-12-03, done in commit before Task 1). 3.10 reached end of life on 2026-10-01 and 3.11 is already security-fixes-only until 2027-10; 3.12 is in bugfix status until 2028-10. `enum.StrEnum`, `Self` and `except*` are therefore all available — but see the enum constraint below, which still applies.
- `pyproject.toml` build-system requires **`setuptools>=77`**, which is what the SPDX `license = "MIT"` string needs. Verified: the install is warning-free.
- Every agent keeps the signature convention `run(profile, ...prior findings, narrator) -> Finding`.
- No agent may receive another agent's free text — typed findings only. Narrator briefs are built from typed fields.
- Every new `BaseModel` or `Enum` in `models.py` **must** be added to `_CHECKPOINT_SERDE`'s `allowed_msgpack_modules` in `graph.py`. Task 5 adds the test that enforces this.
- Tests are offline. No network, no `ANTHROPIC_API_KEY`, no real LLM call. `AnthropicNarrator` is tested only with a monkeypatched client.
- `pip install -e .` then `wayfinder run examples/legacy_trading_platform.yaml --auto-approve` must succeed offline in under a second.
- **No number in the spec's section 6 baseline table may change in Stage A.** Task 1 pins them; a later task that moves one is wrong.
- EOL dates are a static table with `_VERIFIED_ON = "2026-12-03"`. Never `date.today()`.
- Auto-approval note, exact string: `auto-approved in non-interactive mode; CRITICAL risk acknowledged`
- Exit codes: `0` completed run (approve **or** request-changes), `2` profile load/validation failure, `3` interactive gate with no TTY, `4` `GovernanceError`.
- **Every enum rendered into the report or a narrator brief must go through `.value`.** Verified on 3.14.2: `f"{S.A}"` for `class S(str, Enum)` prints `S.A`, not `a`. `report.py:39` interpolates `report.governance.status` bare, so retyping it in Task 6 would render `` `GovernanceStatus.APPROVED` `` into the report. Raising the floor to 3.12 removes the *cross-version* divergence but **not** the bug — 3.12 and 3.14 both print `S.A`. The existing code already calls `.value` everywhere else; new enums (`GovernanceStatus`, `VolumeClass`, `MigrationMechanism`) get the same treatment. Keep `(str, Enum)` rather than switching to `enum.StrEnum`: `StrEnum` would format as the value and mask the need for `.value`, leaving the next enum someone adds broken.
- **`console.print()` must not interpret report text as markup.** Verified: rich raises `rich.errors.MarkupError: closing tag '[/]' has nothing to close` on a report containing `[/]`, and silently strips any bracketed token matching a real style name. Risk descriptions already contain `[PCI DSS]`, `[GDPR]` and `[CRITICAL]`. Print the Markdown with `markup=False`.
- Work stays on branch `feat/skills-and-tests`. Never commit to the parent `D:\projects\architect` repository. Never push without the owner asking.
- `llm.py`'s `claude-sonnet-4-5` default is **out of scope**. Do not touch it.

## Review Focus

Input classes the spec implies but whose tests no task would otherwise own. Each line's test is added to the task named.

1. **Empty or non-mapping profile YAML.** An empty file makes `yaml.safe_load` return `None` and `SystemProfile.model_validate(None)` raise; a YAML list does the same. A user expects a readable error and exit 2, not a traceback. → Task 12.
2. **Non-ASCII system name on a Windows console.** `rich` printing a report containing non-cp1252 characters can raise `UnicodeEncodeError` on a default Windows terminal — the spec's own development platform. A user expects the report to render or be written. → Task 12b.
   **Use a character cp1252 genuinely cannot encode.** Verified: `ö` and `—` both encode fine in cp1252, so a name like `"Zahlungs-Kernsystem — Köln"` tests nothing. Use `₹` (`₹`), which raises and also suits the India-residency theme. Drive it by monkeypatching `sys.stdout` with `io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="strict")`, since pytest's capture is not a cp1252 console; rich resolves `sys.stdout` at print time.
3. **Duplicate integration channels.** `integration: ["SOAP", "SOAP"]` yields two identical complexity signals and two identically-named candidate services, inflating complexity points and therefore the cost tier. A user expects duplicates to count once. → Task 9.
4. **Zero or negative scale values.** `peak_tps: -5` or `daily_transactions: 0` pass validation today and flow into threshold comparisons and the data-volume class. A user expects either rejection or sane handling, not a negative-TPS risk line. → Task 2 (validation) and Task 8 (volume class).
5. **`--out` pointing at a directory or unwritable path.** `Path(args.out).write_text` raises `IsADirectoryError`/`PermissionError` after the whole graph has run, losing the work. A user expects exit 2 with a message. → Task 12b.
6. **Report text containing rich markup.** Verified: a report containing `[/]` crashes `console.print` with `MarkupError` after the entire graph has run. A user expects their report. → Task 12b.

---

## File Structure

**Created**
- `src/wayfinder/errors.py` — `GovernanceError` only.
- `src/wayfinder/agents/data_migration.py` — EOL table, volume classes, mechanism choice.
- `src/wayfinder/agents/business_value.py` — driver taxonomy, pattern-delivery map.
- `src/wayfinder/agents/operating_model.py` — squad sizing, topology, skills gap, on-call.
- `examples/internal_reporting_tool.yaml` — third profile, non-escalating.
- `.claude/skills/{wayfinder-profile-authoring,wayfinder-run-assessment,wayfinder-roadmap-review,wayfinder-extend-regulations}/SKILL.md`
- `.github/workflows/tests.yml`
- `tests/` — 16 files, listed per task.

**Modified**
- `models.py` — new findings, `GovernanceStatus`, `component_patterns`, `raw_score`/`score_floored`, `AdvisoryReport.escalated`.
- `graph.py` — three nodes, decision validation, allow-list.
- `report.py` — three sections, escalation line, floored-score line.
- `cli.py` — flags, error handling, exit codes, note plumbing.
- `agents/{discovery,cloud_architecture,risk_compliance,cost_roi}.py`
- `pyproject.toml`, `README.md`

---

### Task 1: Pin the baseline

Pins every number before anything changes. If this task's assertions ever need editing in Stage A, a later task broke the contract.

**Files:**
- Create: `tests/conftest.py`, `tests/test_examples.py`
- Modify: `pyproject.toml`

**Interfaces:**
- Produces: fixtures `trading_profile`, `retail_profile` (both `SystemProfile`, loaded from `examples/`), `narrator` (`MockNarrator`), and `run_graph(profile, decision) -> dict` which invokes to the gate, asserts `__interrupt__` is present, resumes, and returns the final state. Every later test task consumes these.

- [ ] **Step 1: Write `tests/conftest.py`**

`load_profile(path: Path) -> SystemProfile` helper plus the four fixtures above. `run_graph` builds with `build_graph(narrator=MockNarrator())` and a `uuid4()` thread id.

- [ ] **Step 2: Write `tests/test_examples.py` with the spec's section 6 table as assertions**

One test per profile asserting readiness, signal count, dependency-risk count, pattern, target cloud, candidate-service count, the full risk id/severity list, cost tier, duration months, efficiency gain, `escalated`, and the four phase durations. Plus `test_all_examples_validate` globbing `examples/*.yaml`.

```python
def test_trading_golden(run_graph, trading_profile):
    s = run_graph(trading_profile, {"status": "approved", "note": ""})
    assert s["discovery"].readiness_score == 5
    assert len(s["discovery"].complexity_signals) == 8
    assert s["architecture"].migration_pattern.value == "refactor"
    assert [(r.id, r.severity.value) for r in s["risk"].risks] == [
        ("REG-01", "high"), ("REG-02", "critical"),
        ("REG-03", "high"), ("OPS-01", "medium")]
    assert (s["cost"].cost_tier.value, s["cost"].estimated_duration_months) == ("XL", 14)
    assert [p.duration_weeks for p in s["report"].phases] == [8, 31, 8, 9]
```

Retail's values: `82`, 1 signal, 1 dependency risk, `replatform`, `AWS`, 4 services, `[("REG-01","critical")]`, `("L", 9)`, 18%, escalated, `[5, 20, 5, 6]`.

- [ ] **Step 3: Add `[tool.pytest.ini_options]` with `testpaths = ["tests"]` and `addopts = "-q"`; change `license = { text = "MIT" }` to `license = "MIT"`**

- [ ] **Step 4: Run and verify all pass**

Run: `.venv/Scripts/python.exe -m pytest -v`
Expected: PASS. Any failure here means the baseline table is wrong — stop and re-derive it, do not edit the source.

- [ ] **Step 5: Commit**

```bash
git add tests/conftest.py tests/test_examples.py pyproject.toml
git commit -m "test: pin golden baseline for both example profiles"
```

---

### Task 2: Characterization tests for discovery, cost and governance

Tests only. No source changes. Written from each heuristic's **intent**, so a wrong heuristic fails rather than being blessed.

**Files:**
- Create: `tests/test_models.py`, `tests/test_discovery.py`, `tests/test_cost_roi.py`, `tests/test_governance.py`

**Interfaces:**
- Consumes: Task 1 fixtures.
- Produces: `make_profile` — a **pytest fixture returning a factory**, `make_profile(**overrides) -> SystemProfile`, defined in `conftest.py`. A fixture, not a bare module function, so later tasks can take it as a test parameter without needing a `tests/__init__.py` to import it. Tasks 3, 6, 8, 9, 10, 11 consume it.

- [ ] **Step 1: Add the `make_profile` fixture to `conftest.py`**

The fixture yields a closure over these defaults: `languages=["Java"]`, `frameworks=["Spring Boot"]`, `database="PostgreSQL 16"`, `deployment="cloud_kubernetes"`, `integration=["REST"]`, `regulatory=["SOX"]`, no `change_window`, no `uptime_sla`. Scores 100 with zero signals and zero dependency risks.

- [ ] **Step 2: Write the four test files**

`test_models.py`: `readiness_score` rejects `-1` and `101`; `RiskComplianceFinding.has_critical` true/false; every enum round-trips through `model_validate`; **`Scale` accepts `peak_tps=-5` today — assert current behaviour with a comment naming Review Focus item 4 and the task that changes it.**

`test_discovery.py`: each of the four signal families fires, in isolation, exactly once; integration fan-out boundary at 3 (no risk) vs 4 (risk); peak TPS at 500 (no risk) vs 501 (risk); the `-5` unscoped-compliance deduction fires only with empty `regulatory`; `make_profile()` scores exactly 100; a stack with 8 signals clamps to 5.

`test_cost_roi.py`: tier boundaries parametrized at complexity points 2/3, 5/6, 9/10 using synthetic `DiscoveryFinding` and `RiskComplianceFinding`; efficiency gain clamps at 15 (readiness 100) and at 45 (readiness 5).

`test_governance.py`: phase weeks sum to `months * 4` for months 1..24; each `max(...)` floor is reachable at months=1; `top_risks` is critical-first and capped at 5 given 7 risks; executive summary critical count is correct.

- [ ] **Step 3: Run and verify all pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_models.py tests/test_discovery.py tests/test_cost_roi.py tests/test_governance.py -v`
Expected: PASS. A failure is a real pre-existing bug — report it to the owner before changing source, since Stage A promises no number moves.

- [ ] **Step 4: Commit**

```bash
git commit -am "test: characterize discovery, cost and governance heuristics"
```

---

### Task 3: Characterization tests for architecture, risk, narrator and report

**Files:**
- Create: `tests/test_cloud_architecture.py`, `tests/test_risk_compliance.py`, `tests/test_llm.py`, `tests/test_report.py`

- [ ] **Step 1: Write the four test files**

`test_cloud_architecture.py`: pattern boundaries parametrized at readiness 44/45/74/75; below 45 with an `end-of-life` signal gives `REFACTOR`, below 45 without one gives `REHOST`; `_choose_target_cloud` for `"EU"`, `"EU + India"`, `"EU and India"`, `""`, `None`; the `REHOST` cost-optimization sentence is appended only for `REHOST`; `well_architected_notes` has all five pillars and the SLA note falls back to the `undefined -- confirm with the business` text.

`test_risk_compliance.py`: every one of the four knowledge-base keys produces its risk at its documented severity; **`"PCI-DSS"` and `"pci_dss"` produce no risk today** — assert that, with a comment naming it as the bug Task 7 fixes; SLA detection fires for `"99.95%"` and `"99.9"` and not for `"99.5%"`; ids are unique across a profile with all four regulations.

`test_llm.py`: `MockNarrator` for empty brief (`"found nothing notable"`), one line, and three lines (`"; and "` join); `get_narrator()` default is `MockNarrator`; `WAYFINDER_LLM_PROVIDER=MOCK` works (case-insensitive); unknown provider raises `ValueError`; `AnthropicNarrator.narrate` with a monkeypatched client asserts the model id reaching `messages.create`, that `max_tokens == 220`, and that a non-`text` content block is filtered out.

`test_report.py`: all six sections present; empty risk list renders `No material risks identified.`; all four severity markers render; phase exit criteria render as `- [ ]`.

- [ ] **Step 2: Run and verify all pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_cloud_architecture.py tests/test_risk_compliance.py tests/test_llm.py tests/test_report.py -v`
Expected: PASS.

- [ ] **Step 3: Commit**

```bash
git commit -am "test: characterize architecture, risk, narrator and report"
```

---

### Task 4: Restore the six README tests

**Files:**
- Create: `tests/test_graph.py`

**Interfaces:**
- Consumes: Task 1 fixtures, Task 2's `make_profile`.

- [ ] **Step 1: Recover the deleted file for reference**

Run: `git show 396cfa8^:tests/test_graph.py`
It holds the six tests the README names. Reuse their **names and intent**; rebuild their bodies on the Task 1/2 fixtures rather than pasting the old `make_profile`.

- [ ] **Step 2: Write the six tests under their original names**

`test_graph_runs_end_to_end_and_produces_a_report`, `test_pci_dss_profile_surfaces_a_critical_risk_and_escalates`, `test_low_risk_profile_does_not_escalate`, `test_governance_gate_records_a_rejection_with_reviewer_note`, `test_readiness_score_penalizes_legacy_stack_more_than_modern_stack`, `test_cli_yaml_examples_are_valid_profiles`.

Each resumes with `{"status": "approved", "note": ""}` as the originals did. Task 6 changes that, deliberately.

- [ ] **Step 3: Run and verify all six pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_graph.py -v`
Expected: 6 passed. The README's claim is now literally true.

- [ ] **Step 4: Commit**

```bash
git add tests/test_graph.py
git commit -m "test: restore the six graph tests the README documents"
```

---

### Task 5: Serde allow-list completeness test

Makes true the claim already written in `graph.py`'s comment: that a model added to `models.py` and forgotten here "fails loudly in tests".

**Files:**
- Modify: `tests/test_graph.py`

- [ ] **Step 1: Write the failing test**

```python
def test_every_model_is_in_the_checkpoint_allow_list():
    import inspect, enum
    from pydantic import BaseModel
    from wayfinder import models
    from wayfinder.graph import _CHECKPOINT_SERDE
    declared = {
        obj for _, obj in inspect.getmembers(models, inspect.isclass)
        if obj.__module__ == models.__name__
        and issubclass(obj, (BaseModel, enum.Enum))
    }
    allowed = set(_CHECKPOINT_SERDE.allowed_msgpack_modules)
    assert declared - allowed == set()
```

If `allowed_msgpack_modules` is not readable as an attribute on the serializer, read it from a module-level `_ALLOWED_MODELS` list in `graph.py` that is passed into `JsonPlusSerializer`, and refactor `graph.py` to introduce that list. Prefer that refactor — it is the stable interface.

- [ ] **Step 2: Run it**

Run: `.venv/Scripts/python.exe -m pytest tests/test_graph.py::test_every_model_is_in_the_checkpoint_allow_list -v`
Expected: PASS today (`AdvisoryReport` and all current models are listed). If it fails, a model is already missing — fix `graph.py`, which is the bug this test exists to catch.

- [ ] **Step 3: Add a round-trip test per profile that asserts types, not keys**

`test_interrupt_resume_round_trip` parametrized over both example YAMLs. **Assert `isinstance` for each value**, not merely that the key is present: a type missing from the allow-list may come back as a plain `dict` with a warning rather than failing, and a key check passes either way.

```python
assert isinstance(s["discovery"], DiscoveryFinding)
assert isinstance(s["architecture"], ArchitectureRecommendation)
assert isinstance(s["risk"], RiskComplianceFinding)
assert isinstance(s["cost"], CostRoiFinding)
assert isinstance(s["report"], AdvisoryReport)
assert isinstance(s["report"].phases[0], MigrationPhase)
```

Also add `filterwarnings = ["error::UserWarning"]` to `[tool.pytest.ini_options]` so a langgraph serialization warning fails the suite instead of scrolling past. If that proves too broad against the installed dependency set, narrow it to the specific warning message rather than dropping it.

- [ ] **Step 4: Run, then commit**

```bash
git commit -am "test: enforce checkpoint allow-list completeness and resume round-trip"
```

---

### Task 6: Enforced governance gate

**Files:**
- Create: `src/wayfinder/errors.py`
- Modify: `src/wayfinder/models.py`, `src/wayfinder/graph.py:108-136`, `tests/test_graph.py`
- Test: `tests/test_graph.py`

**Interfaces:**
- Produces: `GovernanceError(Exception)` in `wayfinder.errors`; `GovernanceStatus(str, Enum)` with members `APPROVED = "approved"`, `CHANGES_REQUESTED = "changes_requested"`, `PENDING = "pending"`; `GovernanceDecision.status: GovernanceStatus`. Tasks 12 and 13 consume both.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("resume", [
    {"note": "x"},                              # no status key
    {"status": "banana", "note": ""},           # unknown status
    {"status": "pending", "note": ""},          # spec 12.2
    "not-a-dict-and-not-a-status",
])
def test_invalid_decision_raises_rather_than_approving(run_graph, trading_profile, resume):
    with pytest.raises(GovernanceError):
        run_graph(trading_profile, resume)

def test_empty_note_on_critical_risk_raises(run_graph, trading_profile):
    with pytest.raises(GovernanceError, match="CRITICAL"):
        run_graph(trading_profile, {"status": "approved", "note": ""})

def test_note_not_required_without_critical_risk(run_graph, make_profile):
    s = run_graph(make_profile(), {"status": "approved", "note": ""})
    assert s["report"].governance.status is GovernanceStatus.APPROVED
```

- [ ] **Step 2: Run to verify they fail**

Expected: FAIL — `GovernanceError` does not exist; the current code approves all four invalid payloads.

- [ ] **Step 3: Implement**

`errors.py`: `class GovernanceError(Exception)`. Add `GovernanceStatus` to `models.py`, retype `GovernanceDecision.status`, add both to the allow-list. In `graph.py`'s `governance_node`, replace lines 120-127 with a `_validate_decision(decision, risk) -> GovernanceDecision` module function: **no default status**; unknown or missing status raises; `PENDING` raises; `APPROVED` with `risk.has_critical` and a blank-after-`strip()` note raises with `CRITICAL` in the message. A bare string resume is accepted only when it is a valid `GovernanceStatus` value.

- [ ] **Step 4: Update Tasks 1 and 4 call sites**

Every `{"status": "approved", "note": ""}` against a profile with a critical risk now raises. Pass the spec's exact auto-approval note instead. Both example profiles carry a critical risk, so Task 1's goldens and four of Task 4's six tests need the note. **Only the note argument changes — no asserted number may change.**

- [ ] **Step 5: Run the whole suite**

Run: `.venv/Scripts/python.exe -m pytest -v`
Expected: all PASS, with Task 1's golden numbers byte-identical.

- [ ] **Step 6: Commit**

```bash
git commit -am "feat: enforce the governance gate instead of defaulting to approved"
```

---

### Task 7: Regulation lookup normalization and knowledge-base expansion

**Files:**
- Modify: `src/wayfinder/agents/risk_compliance.py`, `tests/test_risk_compliance.py`

**Interfaces:**
- Produces: `_normalise_regulation(name: str) -> str` — casefold, strip, collapse every non-alphanumeric run to one space.

- [ ] **Step 1: Write the failing tests**

Parametrize `["PCI DSS", "PCI-DSS", "pci_dss", "PCI  DSS", "pci dss", "PCIDSS", "pci"]` and assert each yields the one CRITICAL cardholder-data risk. Assert an unrecognised name (`"FooBar Act"`) produces an `OPS-` MEDIUM risk whose description names it and says the exposure is unscoped. Assert each of the eight new regulations produces at least one risk. Assert the four original entries are unchanged in severity.

- [ ] **Step 2: Run to verify they fail**

- [ ] **Step 3: Implement**

Add `_normalise_regulation`, an alias table (`"pci"`, `"pcidss"`, `"mifid2"`, `"mifid 2"`, `"sarbanes oxley"`, `"gdpr eu"`), and entries for DORA, PSD2, NIS2, Basel III, SOC 2, HIPAA, EU AI Act and RBI data localisation. In `_regulatory_risks`, a name that resolves to no entry appends an unscoped-exposure `OPS-` risk at MEDIUM. Keep `REG-`/`OPS-` numbering sequential and unique.

- [ ] **Step 4: Run the whole suite**

Expected: all PASS. Neither example declares a new or misspelled regulation, so Task 1's goldens hold. If retail's risk list changes, the alias table is over-matching — narrow it.

- [ ] **Step 5: Commit**

```bash
git commit -am "fix: normalize regulation lookup and surface unrecognized regimes"
```

---

### Task 8: Data migration agent

**Files:**
- Create: `src/wayfinder/agents/data_migration.py`, `tests/test_data_migration.py`
- Modify: `src/wayfinder/models.py`

**Interfaces:**
- Produces: `DataMigrationFinding(BaseModel)` with `database_product: str`, `database_version: Optional[str]`, `end_of_support: bool`, `end_of_support_date: Optional[str]`, `eol_verified_on: str`, `volume_class: VolumeClass`, `mechanism: MigrationMechanism`, `reversible: bool`, `summary: str`. `VolumeClass(str, Enum)` = `S|M|L|XL`. `MigrationMechanism(str, Enum)` = `dump_restore|cdc_replication|dual_write`. `run(profile, narrator) -> DataMigrationFinding`. Tasks 11 and 13 consume it.

- [ ] **Step 1: Write the failing tests**

EOL detection parametrized over `"Oracle 11g (on-prem)"`, `"Oracle 12c"`, `"SQL Server 2012"`, `"SQL Server 2014"`, `"PostgreSQL 14"` (all `end_of_support is True` with the spec 9.1 date) and `"PostgreSQL 16"`, `"MongoDB"`, `"unknown"`, `""` (all `False`, `database_version is None` where unparseable). Volume class boundaries at 99_999/100_000, 1_999_999/2_000_000, 19_999_999/20_000_000, and `daily_transactions=None`. **Review Focus item 4:** `daily_transactions=0` and `=-5` must not raise and must classify `S`. Mechanism: permissive window + small volume gives `dump_restore`; restrictive window (`"monthly, weekends only"`) gives `cdc_replication`; `"any weekday evening"` is **permissive** (spec 13.2); an SLA of `99.99%` or better gives `dual_write`. `reversible is False` for `dump_restore` at `XL`. `eol_verified_on == "2026-12-03"`.

- [ ] **Step 2: Run to verify they fail**

- [ ] **Step 3: Implement**

Module constants `_VERIFIED_ON = "2026-12-03"` and a `_DATABASE_EOL` table holding only the five spec-9.1-verified entries. **Do not add MySQL or DB2** — their dates are unverified, and spec 9.1 forbids unverified entries. Parse the `database` string by product keyword then version token. `_classify_change_window(window: Optional[str]) -> bool` is private to this module and deliberately disagrees with `discovery`'s judgement; carry a comment citing spec 13.2 and saying Stage B resolves it.

- [ ] **Step 4: Run and verify pass**

- [ ] **Step 5: Commit**

```bash
git commit -am "feat: add data migration agent with verified EOL table"
```

---

### Task 9: Business value agent

**Files:**
- Create: `src/wayfinder/agents/business_value.py`, `tests/test_business_value.py`
- Modify: `src/wayfinder/models.py`

**Interfaces:**
- Produces: `DriverAssessment(BaseModel)` with `driver: str`, `category: str`, `delivered: bool`, `kpi: str`, `first_observable_phase: str`. `BusinessValueFinding(BaseModel)` with `assessments: list[DriverAssessment]`, `unmet_drivers: list[str]`, `unclassified_drivers: list[str]`, `summary: str`. `run(profile, architecture, narrator) -> BusinessValueFinding`.

- [ ] **Step 1: Write the failing tests**

One test per category (time-to-market, cost, scalability, resilience, compliance, analytics, talent) asserting classification. The motivating case: a `REHOST` recommendation against `"reduce time-to-market for new products from 6 months to 6 weeks"` sets `delivered is False` and lists it in `unmet_drivers`; the same driver under `REFACTOR` sets `delivered is True`. An unclassifiable driver (`"make the logo bigger"`) lands in `unclassified_drivers` and is **not** dropped from `assessments`. `business_drivers=[]` yields empty lists and a summary, not a crash. Every `delivered` assessment has a non-empty `kpi` and `first_observable_phase`.

**Review Focus item 3:** duplicate drivers are assessed once.

- [ ] **Step 2: Run to verify they fail**

- [ ] **Step 3: Implement**

A keyword taxonomy mapping phrases to the seven categories, and a `_DELIVERS: dict[str, set[MigrationPattern]]` saying which patterns deliver which category. `REHOST` delivers cost and (partially) scalability, never time-to-market. Consume only `architecture.migration_pattern` — a typed field, honouring the no-free-text constraint.

- [ ] **Step 4: Run and verify pass**

- [ ] **Step 5: Commit**

```bash
git commit -am "feat: add business value agent that flags undeliverable drivers"
```

---

### Task 10: Operating model agent

**Files:**
- Create: `src/wayfinder/agents/operating_model.py`, `tests/test_operating_model.py`
- Modify: `src/wayfinder/models.py`

**Interfaces:**
- Produces: `OperatingModelFinding(BaseModel)` with `squad_count: int`, `topology: list[str]`, `skills_gap: list[str]`, `on_call_model: str`, `summary: str`. `run(profile, discovery, architecture, narrator) -> OperatingModelFinding`.

- [ ] **Step 1: Write the failing tests**

`squad_count` is `max(1, ceil(len(candidate_services) / 3))`, parametrized at 1/3/4/6/7 services giving 1/1/2/2/3. Topology contains `"stream-aligned"` always, `"platform"` only when `squad_count > 2`, and `"enabling"` only when discovery reports a legacy-language signal. `skills_gap` is the legacy languages and frameworks not needed by the target. On-call: no SLA gives business-hours; `"99.5%"` extended; `"99.95%"` or better follow-the-sun.

- [ ] **Step 2: Run to verify they fail**

- [ ] **Step 3: Implement**

Read the legacy-language signal by matching `discovery.complexity_signals` against the `legacy language in use:` prefix that `discovery.py` emits. Note in a comment that this couples to that string, and that Stage B should give `DiscoveryFinding` typed signal kinds instead.

- [ ] **Step 4: Run and verify pass**

- [ ] **Step 5: Commit**

```bash
git commit -am "feat: add operating model agent"
```

---

### Task 11: Per-component migration patterns

Makes `RETIRE` and `REPURCHASE` reachable and `RETAIN` implemented, per spec 8.2, 12.1, 12.4 and 13.3.

**Files:**
- Modify: `src/wayfinder/agents/cloud_architecture.py`, `src/wayfinder/models.py`, `tests/test_cloud_architecture.py`

**Interfaces:**
- Produces: `ArchitectureRecommendation.component_patterns: dict[str, MigrationPattern]`; `_assign_component_pattern(component: str, headline: MigrationPattern, profile: SystemProfile) -> MigrationPattern`.

- [ ] **Step 1: Write the failing tests**

Call `_assign_component_pattern` directly with synthetic component names (spec 13.3 — no real profile need produce `RETAIN` in Stage A):
- `"x-ftp-adapter"` and `"x-corba-adapter"` → `RETIRE`.
- **`"x-mq-series-adapter"` and `"x-soap-adapter"` → the headline pattern, NOT `RETIRE`** (spec 12.1). Assert this explicitly; it is the decision most likely to be silently widened.
- `"x-reporting-service"` → `REPURCHASE`; **`"internal-reporting-tool-api-gateway"` → the headline pattern, not `REPURCHASE`** (spec 12.4 — matching is on role suffix, never the base slug).
- A residency-pinned component name → `RETAIN`.
- Anything else → the headline pattern.

Then: `component_patterns` covers exactly `candidate_services`, and trading's **headline** `migration_pattern` is still `refactor` with **7** candidate services.

- [ ] **Step 2: Run to verify they fail**

- [ ] **Step 3: Implement**

Match on role suffix only. `_decompose_services` is **not** modified (spec 13.3), so no golden moves.

- [ ] **Step 4: Run the whole suite**

Expected: all PASS including Task 1's goldens.

- [ ] **Step 5: Commit**

```bash
git commit -am "feat: assign per-component migration patterns, reaching all six R's"
```

---

### Task 12: Wire the new agents in and extend the report

**Files:**
- Modify: `src/wayfinder/graph.py`, `src/wayfinder/report.py`, `src/wayfinder/models.py`, `src/wayfinder/agents/discovery.py`, `src/wayfinder/agents/cost_roi.py`
- Test: `tests/test_report.py`, `tests/test_graph.py`

**Interfaces:**
- Consumes: Tasks 6, 8, 9, 10, 11.
- Produces: `GraphState` keys `data_migration`, `business_value`, `operating_model`; `AdvisoryReport.escalated: bool`; `DiscoveryFinding.raw_score: int` and `score_floored: bool`; `render_markdown(..., data_migration, business_value, operating_model)`. Task 12b consumes the new `render_markdown` signature.

- [ ] **Step 1: Write the failing tests**

Graph: the three new nodes run between `architecture` and `risk`; `escalation` remains a conditional edge off `risk`; `governance` remains last; the Task 5 allow-list and `isinstance` round-trip tests still pass with the new models.

Report:
- The escalation line appears only when `escalated is True` and names the critical finding; trading has it, the Task 13 profile does not.
- The floored-score line appears only when `score_floored is True` and shows `raw_score`; trading has it (raw `-14`), retail does not.
- The three new sections render.
- **Enum rendering:** assert the literal `` `approved` `` appears in the output and the string `GovernanceStatus` does **not**. Same for `VolumeClass` and `MigrationMechanism` in the data-migration section. This is the Global Constraint that would otherwise differ between 3.10 and 3.14.

- [ ] **Step 2: Run to verify they fail**

- [ ] **Step 3: Implement**

`models.py`: add `AdvisoryReport.escalated` (default `False`), `DiscoveryFinding.raw_score` and `score_floored`; add the three new findings and two new enums to the allow-list. `discovery.run` keeps the clamp and the `ge=0, le=100` bound, recording the pre-clamp value in `raw_score`. `graph.py`: the three nodes in sequence after `architecture`, with `escalated` passed into the report. `report.py`: sections 7-9, the two conditional lines, and `.value` on every enum interpolation including the existing line 39. Delete the placeholder-free `f` prefix on `cost_roi.py`'s `tco_note`.

- [ ] **Step 4: Run the whole suite**

Expected: all PASS, Task 1's goldens unchanged. The new report sections are additive.

- [ ] **Step 5: Commit**

```bash
git commit -am "feat: wire new agents into the graph and extend the report"
```

---

### Task 12b: Harden the CLI and complete the governance gate

Task 6 enforced the gate in the graph. This task is the other half: without it the README's headline interactive quickstart **exits 4**, because both shipped profiles carry a CRITICAL risk and `_prompt_for_decision` asks for a note only on reject.

**Files:**
- Modify: `src/wayfinder/cli.py`
- Test: `tests/test_cli.py` (create)

**Interfaces:**
- Consumes: Task 6's `GovernanceStatus` and `GovernanceError`; Task 12's `render_markdown` signature.

- [ ] **Step 1: Write the failing tests, all through `main([...])`**

Decision paths:
- `--auto-approve` on the trading profile exits 0 and records the spec's exact auto-approval note.
- `--approve-note "mine"` records `mine`.
- `--reject "NOTE"` exits 0 with `changes_requested`.
- `--auto-approve --reject x` exits 2 (argparse mutual exclusion).

**The interactive critical-risk re-prompt** — the gap this task exists to close:

```python
def test_interactive_approve_on_critical_risk_reprompts_for_a_note(monkeypatch, tmp_path):
    answers = iter(["approve", "   ", "QSA engaged 2026-11-30"])
    monkeypatch.setattr(cli.console, "input", lambda *a, **k: next(answers))
    rc = cli.main(["run", "examples/legacy_trading_platform.yaml", "--out", str(tmp_path / "r.md")])
    assert rc == 0
    assert "QSA engaged 2026-11-30" in (tmp_path / "r.md").read_text(encoding="utf-8")
```

A blank note must be re-asked, not accepted, and never reach the graph.

Error paths:
- **Review Focus 1:** an empty YAML file, a YAML list, and a profile missing `name` each exit 2 with a message and no traceback.
- **Review Focus 5:** `--out <a directory>` exits 2 with a message.
- **Review Focus 2:** a profile named with `₹` writes and prints without raising, under a `cp1252`/`errors="strict"` stdout as described in Review Focus.
- **Review Focus 6:** a profile whose `description` contains `[/]` renders without `MarkupError`.
- No-TTY at the gate (`console.input` raising `EOFError`) exits 3.
- A `GovernanceError` escaping the graph exits 4.

- [ ] **Step 2: Run to verify they fail**

Expected: the re-prompt test FAILS with `GovernanceError`, which is precisely the bug.

- [ ] **Step 3: Implement**

In `_prompt_for_decision`, when `payload["critical_risks"]` is non-empty and the reviewer approves, ask for a note and loop until it is non-blank after `strip()`, stating why it is required. Add a mutually-exclusive argparse group and `--approve-note`. Wrap `load_profile` so `FileNotFoundError`, `yaml.YAMLError`, `pydantic.ValidationError` and a non-mapping document all map to exit 2; wrap the `--out` write to exit 2; map `EOFError`/`OSError` at the gate to exit 3 and `GovernanceError` to exit 4. Print the Markdown with `markup=False`, and construct the `Console` so a cp1252 terminal cannot raise `UnicodeEncodeError`. **Confirm the `Console` constructor actually exposes the encoding-error option before relying on it** — if it does not, write through an explicitly reconfigured stream instead.

- [ ] **Step 4: Run the whole suite**

- [ ] **Step 5: Verify all three CLI paths by hand**

```bash
.venv/Scripts/wayfinder.exe run examples/legacy_trading_platform.yaml --auto-approve
printf 'approve\nQSA engaged\n' | .venv/Scripts/wayfinder.exe run examples/legacy_trading_platform.yaml
.venv/Scripts/wayfinder.exe run examples/legacy_trading_platform.yaml --reject "Need a DR plan"
```
Expected: exit 0 each time, readiness `5/100`, and the second records `QSA engaged`.

- [ ] **Step 6: Commit**

```bash
git commit -am "fix: complete the governance gate in the CLI and harden error paths"
```

---

### Task 13: Third example profile

**Files:**
- Create: `examples/internal_reporting_tool.yaml`
- Modify: `tests/test_examples.py`, `tests/test_graph.py`

- [ ] **Step 1: Write the failing test**

`test_low_risk_profile_does_not_escalate` is rewritten to load this file instead of building a profile inline, and asserts `escalated is False` and `not risk.has_critical`. Add a golden test for the new profile covering the same fields as Task 1's two.

- [ ] **Step 2: Run to verify it fails**

Expected: FAIL, file not found.

- [ ] **Step 3: Write the profile**

A modern, low-risk internal reporting system. Constraints: `regulatory: ["SOX"]` only — **no CRITICAL regulation**, which is what makes it non-escalating. Name it so spec 12.4's slug trap is not re-created: do **not** name it "Internal Reporting Tool". Single-region residency, permissive change window, modest scale, a supported database version. Header comment states it is illustrative and names its role as the non-escalating fixture.

- [ ] **Step 4: Derive and pin its goldens**

Run the graph once, read the real values, write them in as assertions. Verify by hand that each follows from the heuristics before pinning — a golden copied from output without being checked is anti-goal #1.

- [ ] **Step 5: Run the whole suite, then commit**

```bash
git add examples/internal_reporting_tool.yaml
git commit -am "test: add a non-escalating third example profile"
```

---

### Task 14: Claude Code skills, CI, and the README truth pass

**Files:**
- Create: four `.claude/skills/*/SKILL.md`, `.github/workflows/tests.yml`, `tests/test_skills.py`
- Modify: `README.md`
- Move: `examples/claude-code-for-engineers-outline.txt` → `docs/`

- [ ] **Step 1: Write the failing test**

`test_skills.py`: every `.claude/skills/*/SKILL.md` parses as YAML frontmatter with a `name` equal to its directory name and a non-empty `description`. Assert exactly four exist.

- [ ] **Step 2: Run to verify it fails**

- [ ] **Step 3: Write the four skills**

`wayfinder-profile-authoring`, `wayfinder-run-assessment`, `wayfinder-roadmap-review`, `wayfinder-extend-regulations`, per spec 8.8.

`wayfinder-run-assessment` carries spec 12.5 as its **primary constraint, stated first**: the skill runs to the gate, presents the interrupt payload, **stops**, and relays the human's decision and note verbatim via `--approve-note` or `--reject`. It is forbidden from inventing or paraphrasing a reviewer note, and from using `--auto-approve` on a profile with a CRITICAL risk. State the reason in the file: a gate an agent can satisfy by itself is decoration.

- [ ] **Step 4: Write the CI workflow**

`.github/workflows/tests.yml`: matrix on Python **3.12 and 3.14** — the declared floor and the dev version — `pip install -e ".[dev]"`, `pytest`, then all three example profiles with `--auto-approve`, plus the interactive path with piped stdin (`printf 'approve\nnote\n' | wayfinder run ...`). Testing the declared floor is the point: an untested floor is a false claim. Spec 12.6 notes this workflow is beyond the original scope.

- [ ] **Step 5: Make every README claim true**

Correct the test count and file list to what `tests/` now holds; add the three new agents to the architecture diagram, the project-structure block and the pipeline description; add the third example; document the enforced reviewer-note rule, `--approve-note` and the exit codes; add the regulation table and the EOL table with its `2026-12-03` verification date and a note that these dates age; **remove the "the governance interrupt survives a process restart" claim**, which the same README's limitations section already contradicts — `MemorySaver` is in-process.

- [ ] **Step 6: Run the whole suite and both examples**

Run: `.venv/Scripts/python.exe -m pytest -v`

- [ ] **Step 7: Verify every README command literally works**

Run each command block in the README verbatim. A README that documents a failing command is the defect this whole stage exists to remove.

- [ ] **Step 8: Commit**

```bash
git add -A
git commit -m "docs: add Claude Code skills, CI, and make every README claim true"
```

---

## Self-Review

**Spec coverage.** Goals 1-6 map to tasks: 1 → Tasks 1-5, 13; 2 → Tasks 8-10; 3 → Task 11; 4 → Tasks 6 **and 12b**; 5 → Task 14; 6 → Task 14. Spec 8.1→8-10, 8.2→11, 8.3→**6 and 12b**, 8.4→12, 8.5→7, 8.6→12, 8.7→13, 8.8→14, 8.9→1-5 and each agent task, 8.10→12, 12b and 14. Spec 12.1→11, 12.2→6, 12.3→8, 12.4→11, 12.5→14, 12.6→14. Spec 13.1 is Stage B. 13.2→8. 13.3→11. Stages B and C are deliberately out of this plan and need their own.

**Gaps found and closed.**

1. Spec 8.10 defers `llm.py`'s model id to its own change. No task touches it, and Global Constraints says so explicitly so no implementer picks a model id from memory.
2. **Spec 8.3 was mapped to Task 6 alone, which covered only the graph side.** Nothing updated `_prompt_for_decision`, which asks for a note only on reject — so after Task 6 the README's headline interactive quickstart would exit 4 on both shipped profiles. Task 12b now owns the CLI half, with the re-prompt loop as its lead test. Task 12 was split so the CLI work can be rejected independently of the graph wiring.
3. **The enum-rendering constraint had no owner.** Verified on 3.14.2 that `f"{S.A}"` gives `S.A` for a `(str, Enum)` while 3.10 gives `a`; `report.py:39` interpolates the status bare. Now a Global Constraint with assertions in Task 12.
4. **Review Focus 2's test string was wrong.** `ö` and `—` both encode in cp1252, so the original string would have passed without exercising anything. Changed to `₹`, verified to raise.
5. **A latent crash had no task.** `console.print` on a report containing `[/]` raises `MarkupError` after the full graph has run. Added as Review Focus 6, owned by Task 12b.
6. **Task 5's round-trip asserted keys, not types**, which a dict fallback would satisfy. Now asserts `isinstance` per value plus a warnings filter.

**Type consistency.** `GovernanceStatus` is introduced in Task 6 and consumed by 12 and 14 under that name. `DataMigrationFinding`, `BusinessValueFinding` and `OperatingModelFinding` are defined in Tasks 8-10 and consumed in 12 under those names. `component_patterns` is Task 11 only. `run_graph` and `make_profile` are defined in Tasks 1 and 2 and used throughout.

**Review Focus coverage.** Items 1, 2 and 5 are in Task 12; item 3 in Tasks 9 and 11 (duplicate drivers and duplicate adapters); item 4 in Tasks 2 and 8.

**Proportion.** The plan is shorter than the spec. Code blocks appear only where the assertion values are the decision — the baseline goldens, the invalid-decision matrix, the allow-list reflection test. Every other step gives a signature and a test name.
