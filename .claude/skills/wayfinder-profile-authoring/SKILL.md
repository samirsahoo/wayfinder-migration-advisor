---
name: wayfinder-profile-authoring
description: Use when writing or correcting a cloud migration profile, the SystemProfile YAML file that describes a legacy system to the Wayfinder CLI. Covers every accepted field, which values the heuristics actually read, and the declarations whose absence quietly changes the result.
license: MIT
---

# Authoring a Wayfinder SystemProfile

A profile is the only input. Every number in the report is derived from it, so
a field left out does not produce a cautious answer -- it produces a confident
answer to a different question.

## The full shape

```yaml
name: "Core Trading Ledger"
description: >
  One paragraph. Free text, not parsed by any heuristic.
industry: "capital_markets"

current_stack:
  languages: ["COBOL", "Java 8"]
  frameworks: ["Struts 1.3"]
  database: "Oracle Database 11g"
  deployment: "on_prem"
  integration: ["MQ Series", "SOAP", "FTP"]

scale:
  daily_transactions: 2000000
  peak_tps: 1800
  users: 4000

constraints:
  data_residency: "EU, UK"
  regulatory: ["PCI DSS", "MiFID II", "GDPR"]
  uptime_sla: "99.99%"
  change_window: "Sunday 02:00-04:00 UTC only"

business_drivers:
  - "reduce time-to-market for new products"
  - "cut infrastructure cost by 30%"
```

Only `name` is required. Everything else defaults to empty, and empty is a
claim: a profile with no `regulatory` list gets an explicit risk saying its
compliance scope was never established.

## What each field actually drives

| Field | Read by | Effect |
|---|---|---|
| `current_stack.languages` | discovery, operating model | Legacy languages cost readiness points and add an enabling team for the skills gap. |
| `current_stack.frameworks` | discovery | End-of-life frameworks cost points and can force `refactor` over `rehost`. |
| `current_stack.database` | data migration | Matched against a dated vendor end-of-support table. Give the **version**: "Oracle Database 11g", not "Oracle". |
| `current_stack.deployment` | discovery | `on_prem` is a complexity signal. |
| `current_stack.integration` | discovery, architecture | Tightly-coupled channels cost points; FTP and CORBA adapters are recommended for retirement. |
| `scale.daily_transactions` | data migration | Sets the data volume class, which picks the migration mechanism. |
| `scale.peak_tps` | discovery, architecture | Above 500 adds a read-replica service; above 500 is also a dependency risk. |
| `constraints.data_residency` | architecture | Multiple jurisdictions push toward a dual-cloud target. |
| `constraints.regulatory` | risk, discovery | Drives the whole risk register. See below. |
| `constraints.uptime_sla` | risk, operating model | Drives the on-call rota and an error-budget risk. |
| `constraints.change_window` | discovery, data migration | A narrow window constrains migration sequencing and rules out some cutover mechanisms. |
| `business_drivers` | business value | Each is classified and checked against the recommended pattern. |

## The three ways a profile quietly misleads

1. **A vague `database`.** "PostgreSQL" matches the product but no version, so
   support status is reported as *not assessed*. "PostgreSQL 14" gets a dated
   answer. Vague input gets an honest non-answer, which is easy to skim past.

2. **An unrecognised regulation.** The risk agent knows twelve regimes:
   `pci dss`, `gdpr`, `hipaa`, `sox`, `mifid ii`, `basel iii`, `dora`, `nis2`,
   `psd2`, `soc 2`, `rbi`, `eu ai act`, plus common aliases ("Sarbanes-Oxley",
   "PCI", "GDPR (EU)"). Anything else produces a risk saying it was not
   assessed -- read the register for that line rather than assuming silence
   means safety.

3. **Prose in `business_drivers`.** Each driver is matched against a keyword
   taxonomy (`cost`, `time-to-market`, `resilience`, `compliance`,
   `scalability`, `analytics`, `talent`). "Modernize the platform" classifies as nothing and lands in
   `unclassified_drivers`. Write the outcome, not the activity: "cut
   infrastructure cost by 30%", not "move to the cloud".

## Validating before you run

Needs Python 3.12 or later and the `wayfinder` CLI. If `wayfinder --help` fails,
ask the user before installing it, preferably into a virtual environment:

```bash
pip install "git+https://github.com/samirsahoo/wayfinder-migration-advisor.git"
```

```bash
wayfinder run path/to/profile.yaml < /dev/null
```

- **Exit 2** — the profile is unusable, and the message names the field. An
  empty file, a YAML list, or a top-level string all fail here rather than
  halfway through the analysis.
- **Exit 3** — the profile is valid. The run reached the governance gate and
  stopped there for a human, which is the correct place for it to stop.

Validate with no decision flag. **Do not** validate with `--auto-approve`: on a
profile carrying a CRITICAL risk that writes an approval into a report, and
approving on a human's behalf is the one thing the `wayfinder-run-assessment`
skill forbids.
