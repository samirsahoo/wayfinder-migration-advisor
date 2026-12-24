---
name: wayfinder-run-assessment
description: Use when running a cloud migration assessment with the Wayfinder CLI on a SystemProfile YAML file and relaying the result, including taking a human reviewer's decision at the governance gate. Covers the CLI flags, the exit codes, and the one rule that matters -- the agent never decides the gate.
license: MIT
---

# Running a Wayfinder assessment

## The constraint that comes before everything else

**You do not decide the governance gate. You carry it to a human and carry
their answer back.**

Concretely, and without exception:

1. **Run with no decision flag.** With no interactive terminal -- which is your
   situation -- the run prints the governance panel (system name, readiness
   score, pattern, cost tier, any CRITICAL risks) and **exits 3**. That exit is
   not a failure. It is the gate working: the run stopped because no human has
   decided yet.
2. **Stop there.** Show the human the panel exactly as printed.
3. Ask for their decision and, if they approve a roadmap carrying a CRITICAL
   risk, their reviewer note.
4. **Run again carrying their words, verbatim:**
   `--approve-note "<their exact note>"` or `--reject "<their exact note>"`.

**Step 4 is a second run, not a resume.** `MemorySaver` is in-process, so the
first run's paused state is gone once that process exits; `--thread-id` will not
pick it up from a separate invocation. The second run re-does the analysis from
the profile. That is safe because the analysis is deterministic: every score,
risk, tier and phase the human saw in step 1 is identical in step 2. Only
LLM-written prose can differ, and only when a narrator is configured. Do not
tell the human you "resumed" their decision -- say the assessment was re-run
with it.

You are forbidden from:

- **Inventing or paraphrasing a reviewer note.** The note is the audit record of
  a human judgement. A paraphrase is a fabricated record, which is worse than no
  record because it reads as real. Pass their words through unaltered, even if
  they are terse, ungrammatical, or you would have said it better.
- **Using `--auto-approve` to supply the decision yourself.** This is the rule
  exit 3 exists to protect, and the one you will be most tempted to break,
  because that flag makes the error go away. It is a CI smoke-test flag: this
  project's own CI uses it on every example, CRITICAL ones included, and it
  writes an explicit `auto-approved in non-interactive mode; CRITICAL risk
  acknowledged` note into the report for exactly that reason -- so the artifact
  marks itself unreviewed. Used in place of a human's decision it produces a
  report that reads as approved and is not. If you ever relay a report carrying
  that note, say in the same breath that nobody reviewed it.
- **Re-running with a different decision** because the first one blocked
  something. A rejection is an answer, not an obstacle.

**Why this is stated first and at this length:** a governance gate an agent can
satisfy by itself is decoration. The entire value of the pause is that a human
saw the CRITICAL finding before the roadmap was blessed. An agent that approves
on the human's behalf has not sped the process up; it has removed the only
control in it, and left an artifact claiming a review that never happened.

## Install

Needs Python 3.12 or later and the `wayfinder` CLI. If `wayfinder --help` fails,
ask the user before installing it, preferably into a virtual environment:

```bash
pip install "git+https://github.com/samirsahoo/wayfinder-migration-advisor.git"
```

The `examples/` profiles used below ship with the repository, not with the
installed package. Clone it to run them, or pass your own profile's path.

## Commands

```bash
# Step 1: stop at the gate and show the panel. Exits 3 with no TTY, which is
# the expected result, not an error.
wayfinder run examples/legacy_trading_platform.yaml < /dev/null

# Step 4: run again, carrying the human's decision in their words.
wayfinder run examples/legacy_trading_platform.yaml \
  --approve-note "QSA engaged; tokenization scoped for phase 2"
wayfinder run examples/legacy_trading_platform.yaml \
  --reject "No DR rehearsal evidence; resubmit with one"

# Write the report to a file instead of stdout.
wayfinder run examples/retail_order_platform.yaml \
  --approve-note "..." --out report.md

# CI smoke tests only -- never as a stand-in for a human's decision.
wayfinder run examples/internal_reporting_tool.yaml --auto-approve
```

`--auto-approve`, `--approve-note` and `--reject` are mutually exclusive; the
parser refuses two of them.

## Exit codes

| Code | Meaning | What to do |
|---|---|---|
| 0 | The run completed | Read the report. **0 means the run finished, not that the roadmap was approved** -- a rejection is also 0. Check the governance status in the report. |
| 2 | The profile could not be loaded, or `--out` could not be written | The message names the field or path. Fix it; do not retry unchanged. |
| 3 | The gate stopped the run because no human has decided | **Expected, not an error.** The panel printed above it is what you show the human. Then re-run with `--approve-note` or `--reject`. Never `--auto-approve`. |
| 4 | The gate refused the decision | Almost always an approval of a CRITICAL-risk roadmap with a blank note. Ask the human for the note. |

## Reading the result

The report has nine sections. Four are worth checking before you relay anything:

- **Governance status** at the top, with the reviewer note. If it says
  `auto-approved in non-interactive mode`, say so when you relay the result --
  never present it as a reviewed roadmap.
- **Section 1** may say the readiness score is at the reporting floor. If so,
  quote the raw score too: a clamped 5 and a genuine 5 mean different things,
  and at the floor the score has stopped discriminating.
- **Section 7** may say the cutover is not reversible. That decides whether the
  programme needs a forward-fix plan, so it is not a detail.
- **Section 8** may say stated business drivers are not delivered by the
  recommended pattern. Lead with that when you relay; it is the question the
  sponsor will ask first.

## What this tool is not

Every number traces to a named heuristic you can read in
`src/wayfinder/agents/`. None of it is a market estimate, a quote, or
compliance advice. The projected efficiency gain in particular is derived from
the readiness score alone. Relay all of it as a structured first draft for an
architect to argue with, which is what it is.
