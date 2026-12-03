# Wayfinder Stages B and C — carried-over inputs from Stage A

Written 2026-12-03, at the end of Stage A. These are findings Stage A proved
but deliberately did not act on, because acting on them would have moved a
number the README documents, which Stage A's own constraints forbade. They are
recorded here because the Stage A SDD workspace (`.superpowers/sdd/...`) is
deleted once its review closes, and these are the only inputs to the Stage B
and Stage C plans that are not derivable from the code.

Stage A branch: `feat/skills-and-tests`, commits `e8b0a2d..HEAD`.
The binding spec remains
[`2026-12-03-wayfinder-skills-and-tests-design.md`](2026-12-03-wayfinder-skills-and-tests-design.md).

---

## For Stage B (deeper discovery scoring; README numbers may change)

### B1. Discovery over-triggers on `change_window` — spec 13.2

`agents/discovery.py:_dependency_risks` adds a risk for **any** non-empty
`constraints.change_window`, describing it as a "narrow change window". The
`internal_reporting_tool.yaml` example declares
`change_window: "any time, continuous deployment"` and is flagged as narrow.

The data-migration agent reads the same field correctly and classifies that
window as permissive. **The two agents therefore disagree about the same field
in the shipped example set.** Stage A classified `change_window` independently
in the data-migration agent (owner decision 13.2) and left discovery alone.

Fix in Stage B: give discovery the same permissive/narrow classification, and
expect `internal_reporting_tool.yaml`'s readiness to move from **94** to
**100**, its dependency-risk count from 1 to 0, and its cost complexity points
from 1 to 0. All are pinned in `tests/test_examples.py::test_internal_reporting_tool_golden`
and quoted in the README; both must be updated in the same commit, by hand.

### B2. `DiscoveryFinding` needs typed signal kinds

`agents/operating_model.py:_topology` detects the enabling-team trigger by
prefix-matching the string `"legacy language in use:"` in
`DiscoveryFinding.complexity_signals`. The coupling is commented in the source
as deliberate but unwelcome. If discovery reworded that signal, the
enabling-team rule would silently stop firing;
`test_an_end_of_life_framework_alone_does_not_require_an_enabling_team` and its
sibling are what currently catch it.

Fix in Stage B: add a typed signal kind to `DiscoveryFinding` (an enum member
per signal class) so `_topology` does a field lookup, and delete the prefix
match. No reported number changes.

### B3. The example set spans only two migration patterns — spec 13.1

Trading `refactor`, retail `replatform`, insights `replatform`. Spec 13.1
targets three distinct patterns across the examples. A third is not reachable
in Stage A: `rehost` requires a readiness score below 45, which contradicts the
non-escalating example's purpose of being modern and low-risk.

`tests/test_examples.py::test_the_examples_span_more_than_one_migration_pattern`
asserts `>= 2` today and is the exact place to tighten to 3 once Stage B's
retuning makes a third pattern reachable. Spec 13.1 permits retuning the
example YAMLs in Stage B provided the high-risk/low-risk contrast survives.

---

## For Stage C (weighted non-saturating scoring; the clamp goes)

### C1. The trading profile is not a regression sentinel — spec 5.5

Proved by mutation during Stage A Task 1: a deliberate off-by-one in discovery's
scoring broke **only** the retail golden. Trading's readiness is clamped at the
floor of 5 (raw **-14**), so a 12→11 penalty change still clamps to 5 and its
readiness assertion cannot detect any discovery scoring regression at all.

This is the saturation defect of spec 5.5 showing up inside the test suite:
the project's flagship example is blind to the scoring logic it is supposed to
demonstrate. Retail is the only usable sentinel until the clamp is removed.

Stage C removes the clamp in favour of weighted, non-saturating scoring. When it
does:

- Re-run the Task 1 mutation check and confirm the mutation now breaks **both**
  goldens, not just retail. That is the acceptance test for C1.
- `DiscoveryFinding.raw_score` and `score_floored` (added in Stage A Task 12)
  become redundant for the trading example, but keep them: any floor, however
  low, needs the raw value beside it.
- The report's floored-score callout in `report.py` and the limitations bullet
  in the README both reference the `-14`; both change.

### C2. The projected efficiency gain is a placeholder

`agents/cost_roi.py` computes `100 - readiness`, clamped to 15..45. It is
documented as a placeholder in the README's limitations and in the
`wayfinder-roadmap-review` skill, which tells a reviewer to challenge it every
time. It depends on the readiness score, so Stage C's rescoring changes it for
every profile. Decide in Stage C whether to derive it from something real or to
delete it rather than keep shipping a number nobody should use.

---

## Standing constraints that outlive Stage A

- **Goldens are derived by hand, never pasted from output.** Every value in
  `tests/test_examples.py` has its derivation in the test's docstring. A
  heuristic change updates the golden in the same commit, with the new value
  worked out from the heuristic.
- **The README is load-bearing.** `tests/test_examples.py` pins its test counts
  (against the live collected session), its end-of-support table rows, its
  per-example scores and tiers, its exit codes, and that every shipped example
  and skill is documented. A docs change that contradicts the code now fails the
  build. This is intended.
- **Dated facts carry their verification date.** `EOL_VERIFIED_ON` is
  `2026-12-03`; it is printed in every report and asserted against the README.
  A new end-of-support entry is verified against the vendor's page or left out.
- **The 3.12 floor has never been exercised.** `.github/workflows/tests.yml`
  declares 3.12 and 3.14; only 3.14.2 exists on the development machine and
  nothing has been pushed, so CI has not run. The README says so. First push is
  the first real test of the declared floor.
