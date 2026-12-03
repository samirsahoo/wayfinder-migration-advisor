---
name: wayfinder-extend-regulations
description: Use when adding a regulation, alias, or database end-of-support date to Wayfinder's knowledge bases, or when a profile reports a regulation as not assessed. Covers the exact files and symbols, the verification rule for dated facts, and the tests that must be written.
---

# Extending Wayfinder's knowledge bases

Two knowledge bases carry claims about the outside world. Both are dated facts,
not heuristics, and both are wrong by default as time passes.

## The regulation knowledge base

**File:** `src/wayfinder/agents/risk_compliance.py`

- `REGULATION_KNOWLEDGE_BASE` -- maps a canonical lowercase regulation name to
  a list of `(risk description, RiskSeverity, mitigation)` tuples.
- `REGULATION_ALIASES` -- maps a normalised spelling to a canonical name.

Names are normalised before lookup: lowercased, with runs of non-alphanumeric
characters collapsed. So "PCI-DSS", "PCI DSS" and "pci_dss" all reach the same
entry without needing an alias; "PCI" does need one, and has one.

To add a regime:

1. Add the canonical entry to `REGULATION_KNOWLEDGE_BASE` with at least one
   risk. Set the severity honestly: `CRITICAL` triggers the escalation path and
   makes a reviewer note mandatory, so an inflated severity makes the gate
   noisy and trains people to type through it.
2. Add the spellings people actually write to `REGULATION_ALIASES`.
3. Write the test. `tests/test_risk_compliance.py` is parametrized over
   regimes; add yours, assert the severity you chose, and assert that each
   alias resolves to the same risk ids as the canonical name.

**Do not** add a regime you cannot cite. An unrecognised regulation already
produces an explicit risk saying its scope was not assessed, which is a correct
and useful answer. A fabricated entry replaces that honest gap with a confident
wrong one.

## The end-of-support knowledge base

**File:** `src/wayfinder/agents/data_migration.py`

- `DATABASE_EOL` -- `{product: {version: "YYYY-MM-DD"}}`.
- `EOL_VERIFIED_ON` -- the single date on which every entry was last checked.
  It is printed in the report beside the dates themselves.

The rule for this table:

**Every date is verified against the vendor's own published lifecycle page
before it is added, and `EOL_VERIFIED_ON` is updated in the same commit.** A
version whose date you could not verify is left out. The agent reports a
recognised product with no entry as *not flagged*, and an unrecognised product
as *not assessed* -- both are honest. A guessed date tells someone their
database is out of support when it is not, or worse, that it is supported when
it is not.

MySQL and DB2 are deliberately absent for exactly this reason: their lifecycle
pages did not give an unambiguous date per version at the time of writing.

When you add an entry:

1. Verify against the vendor page. Note the URL in the commit message.
2. Update `EOL_VERIFIED_ON` to today.
3. Add a test in `tests/test_data_migration.py` asserting the flag and the
   exact date.
4. Check `test_every_eol_date_is_a_valid_past_or_future_iso_date` still passes.

## After either change

```bash
.venv/Scripts/python.exe -m pytest
# No decision flag: exit 3 means the graph ran and stopped at the gate, which
# is all you need to see. Do not reach for --auto-approve here -- see the
# wayfinder-run-assessment skill.
wayfinder run examples/legacy_trading_platform.yaml < /dev/null
```

The example goldens in `tests/test_examples.py` pin exact risk ids, severities
and scores. If one fails, that is the signal: adding a regulation to a regime an
example declares changes that example's documented output. Update the golden
deliberately, in the same commit, with the new value derived by hand -- never by
pasting what the code now prints.
