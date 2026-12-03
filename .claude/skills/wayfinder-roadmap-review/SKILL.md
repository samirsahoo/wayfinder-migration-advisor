---
name: wayfinder-roadmap-review
description: Use when reviewing a Wayfinder advisory report as the human reviewer at the governance gate, or when reading a generated roadmap critically. Lists what the report hides, which numbers are heuristics rather than estimates, and the specific lines worth disagreeing with.
---

# Reviewing a Wayfinder roadmap

The report is a structured first draft. Reviewing it means finding where the
heuristics were confidently wrong, which is a different job from checking
whether it reads well.

## Read these first

**Governance status, at the top.** If the note says
`auto-approved in non-interactive mode`, no human reviewed this. Treat the
whole artifact as unreviewed regardless of how finished it looks.

**Section 8, Business Value.** If any stated driver is marked *not delivered*,
that is the roadmap's central problem and it is three-quarters of the way down
the page. A `rehost` that does not deliver the sponsor's time-to-market goal is
a plan that will be judged a failure even if every phase lands on time.

**Section 1, the readiness score.** If it says the score is at the reporting
floor, the real computed figure is quoted beside it. At the floor the score has
stopped discriminating: two systems both reported as 5/100 can be far apart,
and further complexity would not move the number.

## What each number actually is

| Reported as | Actually |
|---|---|
| Readiness score /100 | 100 minus fixed penalties per complexity signal and dependency risk, clamped to 5..100. Not a benchmark against anything. |
| Migration pattern | Three score thresholds plus one override for end-of-life frameworks. |
| Effort tier S/M/L/XL and months | A point count over signals and risk severities. **Not a cost estimate and not a quote.** |
| Projected efficiency gain % | `100 - readiness`, clamped to 15..45. A placeholder shaped like a finding. Challenge this line every time. |
| Phase durations | The month estimate split by fixed ratios, with floors. The floors mean the phases do not always sum to the headline duration at very short durations. |
| End-of-support dates | Real vendor dates, verified on the date printed beside them. **They age.** Check the verification date against today. |

## Where to push back

1. **The efficiency gain.** It is derived from the readiness score and nothing
   else. It knows nothing about your team, your current run cost, or what you
   would automate. If a business case leans on this number, the business case
   has no support.

2. **The component patterns in section 2.** `retire` on an FTP or CORBA
   adapter is a keyword match, not an analysis of who still sends you files.
   Confirm there is no upstream party you have no leverage over.

3. **`repurchase` recommendations.** Matched on a role keyword (reporting,
   notification, scheduling, document). Whether a product exists that fits your
   constraints is exactly what the heuristic cannot know.

4. **Section 7, Data Migration -- the migration mechanism.** Derived from volume class, change
   window, and SLA. If it says the cutover is not reversible, that is the line
   that decides whether this programme needs a forward-fix plan, and it is the
   one most worth checking against reality.

5. **Silence in the risk register.** A regulation the knowledge base does not
   recognise produces a risk saying so, but a regulation you forgot to declare
   produces nothing at all. Check section 3 against your own compliance list,
   not against the profile.

6. **Section 9, Operating Model.** The on-call model is derived from the
   stated SLA alone, and the squad count from one squad per three candidate
   services. Both are the most checkable claims in the report and the most
   likely to be wrong: ask whether the organisation actually has that many
   people, and whether anyone has agreed to that rota. A 99.99% SLA implies
   follow-the-sun cover; if you are not staffing that, the SLA in the profile
   is a commitment nobody has funded, and the migration will not be what
   breaks it -- it will just be when it becomes visible.

   The skills gap lists what the *target* architecture leaves behind. It does
   not know who on the team is about to retire or leave.

## Approving or rejecting

If the roadmap carries a CRITICAL risk, approving requires a note, and the note
is the audit record. Write what you actually relied on -- who you consulted,
what evidence you saw, what you are deferring -- not "looks fine". The note
outlives the conversation; it is what someone reads in a year when asking why
this was signed off.

Rejecting is a normal outcome, and the run still exits 0. Say what evidence
would change the answer.
