---
name: wayfinder-run-assessment
description: Use when running a Wayfinder migration assessment on a SystemProfile YAML file and relaying the result, including taking a human reviewer's decision at the governance gate. Covers the CLI flags, the exit codes, and the one rule that matters -- the agent never decides the gate.
---

# Running a Wayfinder assessment

## The constraint that comes before everything else

**You do not decide the governance gate. You carry it to a human and carry
their answer back.**

Concretely, and without exception:

1. Run the assessment. It pauses at the gate and prints the interrupt payload:
   the system name, readiness score, pattern, cost tier, and any CRITICAL
   risks.
2. **Stop.** Present that payload to the human. Do not continue the run.
3. Ask for their decision and, if they approve a roadmap carrying a CRITICAL
   risk, their reviewer note.
4. Resume with their words, **verbatim**:
   `--approve-note "<their exact note>"` or `--reject "<their exact note>"`.

You are forbidden from:

- **Inventing or paraphrasing a reviewer note.** The note is the audit record
  of a human judgement. A paraphrase is a fabricated record, which is worse
  than no record because it reads as real. Pass their words through unaltered,
  even if they are terse, ungrammatical, or you would have said it better.
- **Using `--auto-approve` on a profile with a CRITICAL risk.** That flag
  exists for CI smoke tests, and it writes an explicit
  `auto-approved in non-interactive mode` note into the report precisely so
  nobody mistakes it for a review.
- **Re-running with a different decision** because the first one blocked
  something. A rejection is an answer, not an obstacle.

**Why this is stated first and at this length:** a governance gate an agent can
satisfy by itself is decoration. The entire value of the pause is that a human
saw the CRITICAL finding before the roadmap was blessed. An agent that
approves on the human's behalf has not sped the process up; it has removed the
only control in it, and left an artifact claiming a review that never happened.

## Commands

```bash
# Pause at the gate and show the payload. This is the normal first step.
wayfinder run examples/legacy_trading_platform.yaml

# Resume with the human's decision, in their words.
wayfinder run examples/legacy_trading_platform.yaml \
  --approve-note "QSA engaged; tokenization scoped for phase 2"
wayfinder run examples/legacy_trading_platform.yaml \
  --reject "No DR rehearsal evidence; resubmit with one"

# Write the report to a file instead of stdout.
wayfinder run examples/retail_order_platform.yaml \
  --approve-note "..." --out report.md

# CI smoke test only, and only on a profile with no CRITICAL risk.
wayfinder run examples/internal_reporting_tool.yaml --auto-approve
```

`--auto-approve`, `--approve-note` and `--reject` are mutually exclusive; the
parser refuses two of them.

## Exit codes

| Code | Meaning | What to do |
|---|---|---|
| 0 | The run completed | Read the report. **0 means the run finished, not that the roadmap was approved** -- a rejection is also 0. Check the governance status in the report. |
| 2 | The profile could not be loaded, or `--out` could not be written | The message names the field or path. Fix it; do not retry unchanged. |
| 3 | The gate needed an interactive terminal and did not have one | Get the human's decision, then pass `--approve-note` or `--reject`. Do **not** switch to `--auto-approve` to get past this. |
| 4 | The gate refused the decision | Almost always an approval of a CRITICAL-risk roadmap with a blank note. Ask the human for the note. |

## Reading the result

The report has nine sections. Three are worth checking before you relay
anything:

- **Governance status** at the top, with the reviewer note. If it says
  `auto-approved in non-interactive mode`, say so when you relay the result --
  never present it as a reviewed roadmap.
- **Section 1** may say the readiness score is at the reporting floor. If so,
  quote the raw score too: a clamped 5 and a genuine 5 mean different things.
- **Section 8** may say stated business drivers are not delivered by the
  recommended pattern. Lead with that when you relay; it is the question the
  sponsor will ask.

## What this tool is not

Every number traces to a named heuristic you can read in
`src/wayfinder/agents/`. None of it is a market estimate, a quote, or
compliance advice. Relay it as a structured first draft for an architect to
argue with, which is what it is.
