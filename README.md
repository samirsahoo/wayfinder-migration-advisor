# Wayfinder

**An agentic AI advisor for cloud migration & digital transformation planning — with a human governance gate that isn't decorative.**

Wayfinder takes a structured description of a legacy system and runs it through eight specialized agents — orchestrated as a [LangGraph](https://github.com/langchain-ai/langgraph) state graph — to produce a migration roadmap: readiness score, target architecture, regulatory risk register, cost/effort sizing, and a phased plan. The graph then **pauses and waits for an explicit human approve/reject decision** before the report is finalized. Nothing ships without a named reviewer.

```
$ wayfinder run examples/legacy_trading_platform.yaml --auto-approve
──────────── Wayfinder — assessing Core Trading Ledger ────────────
  done discovery
  done architecture
  done data_migration
  done business_value
  done operating_model
  done risk
  done cost

# Migration & Transformation Roadmap: Core Trading Ledger

> Core Trading Ledger scores 5/100 on migration readiness. Recommended
> approach: refactor to AWS (primary) with IBM Cloud for the
> data-residency-constrained region(s), sized as a XL-tier programme
> (~14 months), with 4 risk(s) identified (1 critical). Projected
> post-migration efficiency gain: 45%.
```

Runs immediately, offline, with no API key — see [Why it works with zero setup](#why-it-works-with-zero-setup).

---

## Why this exists

Two things are true about enterprise architecture in 2026: agentic AI has become the top investment priority for EA leaders, and almost none of the public demos of "AI agents for X" would survive contact with a real architecture review board — no audit trail, no human sign-off, no way to tell whether a recommendation came from a real analysis or a plausible-sounding hallucination.

Wayfinder is a small, honest attempt at the alternative: an agent system where

- every analytical decision (readiness score, risk severity, cost tier) is produced by a **named, inspectable heuristic function** — you can read exactly why the tool said what it said, in plain Python, not by reverse-engineering a prompt;
- an LLM is used for exactly one thing — turning that structured analysis into readable prose — and is fully swappable, including for **no LLM at all**;
- the workflow has a **real human-in-the-loop gate**, implemented with LangGraph's `interrupt()`/`Command(resume=...)` mechanism, not a `print("please approve")` that nothing downstream actually respects.

It's deliberately scoped as a planning/advisory tool, not an auto-pilot that touches infrastructure. The output is a document a migration governance board could plausibly review, not a set of API calls that changes anything by itself.

## Architecture

```mermaid
flowchart TD
    IN["SystemProfile\n(YAML)"] --> DISC["Discovery Agent\nreadiness score, complexity signals"]
    DISC --> ARCH["Cloud Architecture Agent\ntarget pattern, service split,\nper-component 6 R's, WA notes"]
    ARCH --> DATA["Data Migration Agent\nEOL check, volume class, mechanism"]
    DATA --> BV["Business Value Agent\ndriver-to-pattern check, KPIs"]
    BV --> OM["Operating Model Agent\nsquads, topology, on-call, skills gap"]
    OM --> RISK["Risk & Compliance Agent\nregulatory + operational risks"]
    RISK -->|"critical risk found"| ESC["Escalation"]
    RISK -->|"no critical risk"| COST["Cost & ROI Agent\neffort tier, TCO narrative"]
    ESC --> COST
    COST --> GOV["Governance Agent"]
    GOV -->|"interrupt()"| HUMAN(["Human reviewer\napprove / request changes"])
    HUMAN -->|"Command(resume=decision)"| GOV
    GOV --> REPORT["Advisory Report\n(Markdown)"]

    classDef agent fill:#16222e,stroke:#e0a857,color:#e7ecf1;
    classDef human fill:#0e161f,stroke:#6fc4da,stroke-dasharray: 4 3,color:#e7ecf1;
    class DISC,ARCH,DATA,BV,OM,RISK,ESC,COST,GOV agent;
    class HUMAN human;
```

Every agent is a pure function `(SystemProfile, ...prior findings) -> TypedFinding` — see [`src/wayfinder/agents/`](src/wayfinder/agents/). The graph in [`src/wayfinder/graph.py`](src/wayfinder/graph.py) only wires them together and owns the one piece of real control flow: routing to an escalation step when the risk agent finds a `CRITICAL` finding, and halting for human approval before the report is built.

The ordering is a dependency, not a preference. Discovery needs only the profile. Architecture needs the readiness score to pick a pattern. **Business value** and **operating model** both need the architecture decision — the first checks the stated drivers against what the chosen pattern actually delivers, the second sizes squads against the candidate service split — so neither can run before it. **Data migration** needs only the profile and sits with them for readability. Risk runs last of the analysis agents because escalation routes off its verdict.

## Why it works with zero setup

Most agentic AI demos require an API key before you can see anything happen. Wayfinder's agents separate **analysis** (deterministic, heuristic, always-on) from **narration** (the prose summaries, LLM-generated when you want them to be):

| | Analysis (scores, risks, cost tier) | Narration (prose summaries) |
|---|---|---|
| Default | Rule-based, in `agents/*.py`, fully tested | `MockNarrator` — deterministic templating, no network |
| Optional | *(never LLM-driven — this is the part that must be trustworthy)* | `AnthropicNarrator` — real model, same interface |

Set `WAYFINDER_LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY` (see [`.env.example`](.env.example)) to get LLM-written narrative summaries. Leave it unset and every example below runs exactly as shown, on a clean checkout, in under a second.

## Quickstart

```bash
git clone <this-repo>
cd wayfinder-migration-advisor
python -m venv .venv && .venv/Scripts/activate   # or source .venv/bin/activate on macOS/Linux
pip install -e .

wayfinder run examples/legacy_trading_platform.yaml
```

You'll be dropped into the governance gate interactively. This profile carries a `CRITICAL` PCI DSS risk, so approving it **requires a reviewer note** — the gate refuses a blank one:

```
╭─── Governance gate -- human approval required ───╮
│ Core Trading Ledger                               │
│ Readiness: 5/100  |  Pattern: refactor  |  ...     │
│ Critical risks: [PCI DSS] cardholder data...       │
│                                                     │
│ Approve this migration roadmap for release?        │
│ Respond 'approved' or 'changes_requested'.         │
╰─────────────────────────────────────────────────╯
approve / reject > approve
This roadmap carries a CRITICAL risk. Approving it requires a
reviewer note for the audit trail.
Reviewer note (required) >
```

Non-interactive use (CI, demos, scripting). The three decision flags are mutually exclusive:

```bash
# Approve with an explicit note -- what a scripted reviewer should use.
wayfinder run examples/legacy_trading_platform.yaml \
  --approve-note "QSA engaged; tokenization scoped for phase 2" --out report.md

# Request changes. Also exits 0: a rejection is a completed run, not a failure.
wayfinder run examples/legacy_trading_platform.yaml \
  --reject "Need a DR plan before sign-off" --out report.md

# CI smoke test. Writes an explicit "auto-approved in non-interactive mode"
# note into the report, so nobody mistakes it for a human review.
wayfinder run examples/legacy_trading_platform.yaml --auto-approve --out report.md
```

### Exit codes

| Code | Meaning |
|---:|---|
| 0 | The run completed. **Approved and rejected both exit 0** — read the governance status in the report. |
| 2 | The profile could not be loaded or validated, or `--out` could not be written. The message names the field or path. |
| 3 | The governance gate needed an interactive terminal and did not have one. |
| 4 | The gate refused the decision — usually an approval of a `CRITICAL`-risk roadmap with a blank note. |

### The three examples

They exist to show the tool discriminating, not to show it working:

```bash
wayfinder run examples/legacy_trading_platform.yaml --auto-approve
# 5/100 (raw -14, at the floor), refactor, dual-cloud, XL, CRITICAL -> escalates

wayfinder run examples/retail_order_platform.yaml --auto-approve
# 82/100, replatform, single-cloud, L, CRITICAL -> escalates

wayfinder run examples/internal_reporting_tool.yaml --auto-approve
# 94/100, replatform, single-cloud, S, no CRITICAL -> does NOT escalate
```

The third exists so the escalation branch is proved both ways. Both original examples declare PCI DSS and therefore always escalated, which meant the conditional edge could have been unconditionally true with nothing noticing. It also surfaces an **unmet business driver**: it asks for faster time-to-market, and `replatform` does not deliver that.

### Describing your own system

Copy [`examples/legacy_trading_platform.yaml`](examples/legacy_trading_platform.yaml) and edit `current_stack`, `scale`, `constraints` and `business_drivers`. Only `name` is required; every other field left out is itself a claim, and an empty `constraints.regulatory` produces an explicit risk saying the compliance scope was never established.

**Recognised regulations** ([`agents/risk_compliance.py`](src/wayfinder/agents/risk_compliance.py)). Names are normalised before lookup, so `PCI-DSS`, `PCI DSS` and `pci_dss` all match; common aliases (`Sarbanes-Oxley`, `PCI`, `SOC2`, `Basel 3`, `MiFID2`) are mapped explicitly. Anything unrecognised yields a risk saying it was *not assessed* rather than silence.

| Regulation | Highest severity raised |
|---|---|
| PCI DSS | **critical** |
| RBI data localisation | **critical** |
| GDPR, HIPAA, MiFID II, Basel III, DORA, NIS2, PSD2 | high |
| SOX, SOC 2, EU AI Act | medium |

A `critical` finding routes the graph through the escalation node and makes a reviewer note mandatory.

**Recognised data stores** ([`agents/data_migration.py`](src/wayfinder/agents/data_migration.py)). Give the version — `Oracle Database 11g`, not `Oracle` — or support status is reported as *not assessed*.

| Product | Version | Vendor end of support |
|---|---|---|
| Oracle Database | 11g | 2020-12-31 |
| Oracle Database | 12c | 2022-07-31 |
| SQL Server | 2012 | 2022-07-12 |
| SQL Server | 2014 | 2024-07-09 |
| PostgreSQL | 14 | 2026-11-12 |

**All dates verified against vendor lifecycle pages on 2026-12-03**, which is printed in every report beside the finding. **These dates age** — check that date against today. MySQL and DB2 are deliberately absent: their lifecycle pages did not give an unambiguous per-version date, and a guessed date is worse than an admitted gap.

## Claude Code skills

Four Claude Code Agent Skills in [`.claude/skills/`](.claude/skills/), for working on and with this repo:

| Skill | Use it when |
|---|---|
| `wayfinder-profile-authoring` | Writing or correcting a SystemProfile YAML — every field, what reads it, and the three ways a profile quietly misleads. |
| `wayfinder-run-assessment` | Running an assessment and relaying the result. Its first and longest rule: **the agent never decides the governance gate.** It runs to the pause, stops, and relays the human's note verbatim. A gate an agent can satisfy by itself is decoration. |
| `wayfinder-roadmap-review` | Reviewing a generated roadmap as the human at the gate — what each number actually is, and the six lines worth pushing back on. |
| `wayfinder-extend-regulations` | Adding a regulation or an end-of-support date, including the rule that every dated fact is verified against a primary source or left out. |

`tests/test_skills.py` asserts these do not drift from the code: the exit codes they document, the symbols they send an agent to edit, and the profile fields they use in examples are all checked against the real thing.

## Design choices worth arguing with

- **Typed state, not prompt soup.** Every value that crosses an agent boundary is a Pydantic model (`src/wayfinder/models.py`). Agents cannot silently pass malformed data to each other; the graph's edges are the same TypedDict LangGraph checkpoints, so a `pytest` run catches breakage that a print-and-pray prompt chain wouldn't.
- **The escalation path is a real conditional edge**, not a comment. A `CRITICAL` risk finding changes the graph's execution path (`risk -> escalation -> cost` instead of `risk -> cost`) and that fact is carried into the final report and the governance prompt.
- **The governance gate fails closed.** Approving a roadmap that carries a `CRITICAL` risk requires a non-empty reviewer note; the graph raises `GovernanceError` without one, and `--auto-approve` supplies an explicit `auto-approved in non-interactive mode` note rather than a blank. An unrecognised or `PENDING` decision is refused too. The gate is the only control in the pipeline, so it is the one place that will not accept a default.
- **The checkpointer makes the pause resumable, within one process.** The graph is compiled with an in-memory `MemorySaver`, so the paused run is resumable by thread id while the process lives. Swapping in a persistent backend (Postgres, Redis) is a small change and is what would let a reviewer approve hours later from another machine — but that is not what this repo does today. See [Honest limitations](#honest-limitations).
- **No agent can see raw text from another agent** — only its typed finding. This is a deliberate constraint against prompt-injection-by-chaining: a compromised or hallucinating upstream agent can produce a wrong *structured* finding, but it can't smuggle new instructions into a downstream agent's prompt, because downstream prompts are built from typed fields, not concatenated free text.

## Project structure

```
src/wayfinder/
  models.py              typed domain model (SystemProfile, findings, report)
  llm.py                 pluggable narrator (MockNarrator / AnthropicNarrator)
  errors.py              GovernanceError
  agents/
    discovery.py          readiness scoring
    cloud_architecture.py target platform, migration pattern, per-component 6 R's
    data_migration.py     vendor end-of-support check, volume class, cutover mechanism
    business_value.py     stated drivers vs. what the pattern delivers, KPIs
    operating_model.py    squad sizing, team topology, on-call model, skills gap
    risk_compliance.py    regulatory + operational risk register
    cost_roi.py            effort sizing, TCO narrative
    governance.py          report synthesis + the human approval contract
  graph.py                LangGraph wiring, conditional routing, checkpointing
  report.py               Markdown rendering (9 sections)
  cli.py                  `wayfinder run ...`, exit codes
examples/                 three contrasting SystemProfile YAML files
.claude/skills/           four Claude Code Agent Skills (see below)
.github/workflows/        CI on Python 3.12 and 3.14
tests/                    686 tests across 15 files, fully offline
```

## Testing

```bash
pip install -e ".[dev]"
pytest
```

**686 tests, all offline** (`MockNarrator`, no network, under five seconds).

[`.github/workflows/tests.yml`](.github/workflows/tests.yml) is configured to run them on Python **3.12** — the declared floor — and **3.14**, then all three example profiles end to end, the piped interactive path, a rejection, and an unusable profile. Testing the declared floor is the point: an untested floor is a false claim.

Locally the suite has been verified on **3.14.2 only**, which is the one interpreter on the development machine. The 3.12 leg is configured and has not yet been observed passing — stated here rather than implied, since that is the same claim this page was fixed for making.

| File | Tests | What it holds |
|---|---:|---|
| `test_data_migration.py` | 87 | End-of-support dates, volume classes, cutover mechanisms, reversibility |
| `test_graph.py` | 72 | End-to-end runs, the interrupt, resume, escalation routing, checkpoint serde |
| `test_cloud_architecture.py` | 63 | Pattern thresholds, service decomposition, per-component 6 R's, cloud selection |
| `test_risk_compliance.py` | 63 | All 12 regulations, every alias, dedup, unscoped-compliance warning |
| `test_cli.py` | 58 | Every flag, every exit code, error paths, encoding and markup hazards |
| `test_operating_model.py` | 50 | Squad sizing, topology triggers, on-call derivation |
| `test_governance.py` | 46 | The gate's fail-closed contract: every invalid decision shape |
| `test_report.py` | 46 | All nine sections, enum rendering, conditional lines |
| `test_discovery.py` | 37 | Scoring, every signal, the clamp, duplicate channels, version suffixes |
| `test_skills.py` | 37 | The four skills parse, and contradict neither the code nor each other |
| `test_business_value.py` | 30 | Driver taxonomy, what each pattern does and does not deliver |
| `test_examples.py` | 27 | **Golden tests**: every number quoted in this README, pinned |
| `test_models.py` | 25 | Schema validation, bounds, and the controlled vocabularies |
| `test_llm.py` | 23 | Narrator selection, the Anthropic path, graceful absence |
| `test_cost_roi.py` | 22 | Effort tiers, phase arithmetic, the clamped efficiency figure |

`test_examples.py` is the one to read first. It pins the exact readiness scores, patterns, risk ids, severities, tiers and phase durations for all three example profiles — every figure quoted on this page — so a heuristic change that would silently alter the documented output fails the build instead.

## Honest limitations

This is a portfolio-grade reference implementation, not a production migration-planning product. Stated plainly, because it is the same standard the tool applies to its own output:

- **The regulation knowledge base covers 12 regimes, not a compliance catalogue.** A regulation it does not recognise produces an explicit risk saying its scope was not assessed, rather than silence. None of this is compliance advice.
- **The end-of-support dates age.** They were verified against vendor lifecycle pages on **2026-12-03**, and the report prints that date beside them. Check it against today before relying on the finding.
- **`MemorySaver` is in-process.** A paused approval is resumable by thread id while the process lives, and is lost when it exits. A persistent checkpointer is the change that would fix this.
- **The service-decomposition heuristic is a deliberately naive starting hypothesis**, and the report says so where it appears.
- **The projected efficiency gain is `100 - readiness`, clamped to 15–45%.** It is a placeholder shaped like a finding, and the roadmap-review skill tells a reviewer to challenge it every time. No business case should rest on it.
- **The readiness score is clamped to a floor of 5.** At the floor it has stopped discriminating, so the report now prints the raw computed value alongside it — the trading example computes **-14**.
- **Discovery flags any declared `change_window`**, including a plainly permissive one, while the data-migration agent reads the same field correctly. The two disagree for one field, deliberately recorded rather than papered over.

## License

MIT — see [LICENSE](LICENSE).

---

Built by [Samir Kumar Sahoo](https://www.linkedin.com/in/samirksahoo/), Principal Architect focused on Agentic AI governance, cloud-native architecture, and digital transformation in banking & financial services.
