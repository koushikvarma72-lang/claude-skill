---
name: add-migration-pair
description: End-to-end playbook for extending the qvf_decoder migration engine with a NEW SOURCE format (a BI file, ETL scripts, a metadata API) or a NEW DESTINATION platform (a warehouse dialect, dbt, a semantic model, a BI tool), reconstructing the whole flow the way the canonical Qlik→Databricks path does it — decode, route payloads, parse to plan, build IR, render for target, validate, repair, score, gate. Use this skill whenever the user asks to support another BI tool, add a warehouse or dialect target, onboard a new file format, "add a source", "add a destination", "make it work for Tableau/Cognos/Power BI/Looker/SSIS/Snowflake/BigQuery/Fabric", generalize the engine beyond Qlik, wire up MigrationSource, add a SqlDialect, extend the validator or eval corpus for a new pair, or asks why a new target emits the wrong SQL or scores suspiciously well. Also use it when reviewing or de-forking an existing pair (backend/cognos/, tableau_powerbi_*), since the same seam map decides extension vs fork.
---

# Adding a migration pair (new source, new destination, or both)

## What this skill is for

The engine has exactly one pair that is finished: **Qlik QVF → Databricks/dbt**. It reached
that state through ~60 rounds of measured defect-fixing, and the artifacts of that work —
a 19-pass validator, a typed dialect strategy, a golden corpus with a committed baseline, a
Spark compile gate, a construct-coverage harness — are what make it trustworthy.

Two other pairs exist and are **forks, not extensions**: `backend/cognos/` (Cognos → Power
BI) and `backend/integrations/tableau_powerbi_*` (Tableau → Power BI). Read
`references/counter-examples.md` before you write any code. The single most useful thing
this skill can do is stop a third fork from being created.

Your job is not "add a file parser". It is **reconstruct the whole flow for the new pair,
through the same seams, and re-earn the same gates**. A pair that produces output but has
no corpus case, no coverage harness and no baseline entry is not a pair — it is a demo.

## The five stages

Every pair, whatever its endpoints, passes through the same five stages. Name them
explicitly when you plan work, because each stage has a different owner:

| Stage | Owned by | Changes when SOURCE changes | Changes when DESTINATION changes |
|---|---|---|---|
| 1. Acquire & decode | `backend/extraction/`, `backend/sources/` | yes | no |
| 2. Parse → `plan` | the source parser (`extract_sql_generation_plan` today) | yes | no |
| 3. Plan → IR | `backend/migration/ir.py` | partly (field naming) | partly (rendered SQL is stored in the IR) |
| 4. IR → artifact | `sql_generation.py`, `dialect_strategy.py`, contract renderers | no | yes |
| 5. Validate → repair → score → gate | `validator.py`, `evaluation.py`, `evals/` | yes (source-coupled passes) | yes (dialect rules, compile gate) |

A source touches 1, 2, and the source-coupled half of 5. A destination touches 4 and the
dialect half of 5. **Both touch stage 3**, which is why the IR is where most arguments happen.

## Phase 0 — discover before you believe anything

Line numbers, function names and registry contents drift. This skill deliberately does not
hardcode them into instructions you would follow blindly. Re-derive the seam map first and
write it to a scratch file, then work from your map:

```bash
# The source seam — is it load-bearing yet, or still declared-only?
rg -n "MigrationSource|QvfSource|backend\.sources" --type py | grep -v "^backend/sources/"

# The destination registry and who actually consults it
rg -n "_DIALECTS|def get_dialect" backend/migration/dialect_strategy.py
rg -n "get_dialect\(" --type py

# The real plan producer (the true source contract) and its consumers
rg -n "def extract_sql_generation_plan|extract_sql_generation_plan\(" --type py

# Where the request dispatches on source and on target
rg -n "endswith\('\.|ALLOWED_EXTENSIONS|NON_SQL_DIALECTS|data\.get\('dialect'" backend/app.py

# The validator pass list (ground truth is the call list, not the docstring)
rg -n "all_issues\.extend\(_pass" backend/migration/validator.py

# The gates
ls evals/ evals/corpus/ && cat evals/baseline.json
```

Then read `references/pipeline-anatomy.md`, which explains what each of those results
*means* and which of them are traps. If any result contradicts that document, **trust the
repo and say so in your report** — the document is a snapshot, the repo is the fact.

## The four silent-green traps

This project's stated worst failure mode is *a partial answer that cannot be told from a
complete one*. Extending the engine has four specific ways to produce exactly that. Check
all four before you claim a pair works, and mention each explicitly in your final report
even when it passes:

**1. An unregistered target silently emits the wrong dialect.** `get_dialect()` never
raises — an unknown name falls back to Snowflake with only a `logger.warning`. That already
shipped: for as long as Fabric was unimplemented, `get_dialect('fabric')` returned the
Snowflake strategy, so callers got Snowflake SQL correctly labelled as Fabric. Your check
is not "did it generate SQL", it is "does this target resolve to its own strategy object,
and does every operation differ from Snowflake's where it must".

**2. A corpus case in the wrong shape is skipped, not failed.** The corpus runner requires
a literal `source.qvs` in each case directory; a case dir without one is silently skipped
and the gate reports green over zero cases. A new source format therefore needs a **code
change to the runner**, not just new fixture files. Verify by deliberately breaking one
case and confirming the gate goes red.

The same shape appears one layer down and is worth checking for your source: **several
validator passes early-return on an empty plan.** So a format the parser cannot read
produces an empty plan, which produces output that validates *clean* and scores *high*.
Measured on this engine: a Tableau file posted today falls through the upload route's `else`
into the QVF extractor, yields nothing, and reports success. An empty plan must be a
first-class error before anything else you measure means anything.

**3. A new baseline entry cannot fail the gate.** The regression gate reports cases absent
from `baseline.json` as `new_cases` and never fails on them. Until you write your cases in,
they are decoration. And the baseline is a flat `{case: score}` map with **no dialect
dimension** — running the corpus at a new target compares its scores against the incumbent's
numbers, and `--update` **overwrites that single file regardless of the `--dialect` you
passed**, so recording a new target's baseline silently destroys the incumbent's. Measured:
`run_evals.py --dialect bigquery` reports every case passed, mean 1.0, exit 0, for a target
that has no strategy object at all.

**4. An unclassified finding drives no repair.** The repair loop keys on *category* derived
from substring markers in the issue text, not on the issue's `level`. A code with no marker
entry falls through to `informational`, so a real error can sit in the output with
`blocking=0` and no repair attempted. This has recurred often enough that a test sweeps for
it. Every new code you introduce needs its marker registered.

The shape shared by all four: **the system reports success over work that did not happen.**
When you are unsure whether a check ran, make it report UNKNOWN rather than pass. The
existing gates already do this on purpose — the compile gate exits non-zero for "could not
run" and never zero, and the coverage harness has an explicit UNKNOWN status — and a new
pair that reports optimistically breaks that invariant for everyone.

## Phase A — make the seam load-bearing (do this first, or you will fork)

Both extension points exist on paper and neither is the seam the request actually flows
through. If you skip straight to adding your format, the only place to put the code is
beside the Qlik code, and you have written `backend/cognos/` again.

Check each of these and fix what is not true **before** Phase B:

1. **Is `MigrationSource` wired?** If the Phase 0 grep found no callers outside
   `backend/sources/`, wire the existing `QvfSource` into the upload route and the
   session-context builder first, with the Qlik path's output byte-identical. That refactor
   has a free correctness oracle: the golden corpus must not move.
2. **Does the contract still claim to be a Qlik script?** `MigrationSource.script` is
   documented as "the Qlik load script (.qvs text). Always populated." A contract that
   hardcodes one source's format is not source-agnostic. Either the new source fills
   `resolved_model` and the plan builder learns to read it, or you are transpiling your
   format into Qlik script — which is a real option for a narrow case, but say so out loud
   rather than letting the docstring imply otherwise.
3. **Is the `plan` typed?** The real contract between stages 2 and 3 is an untyped
   `list[dict]` with ~40 consumers and no schema. Before a second producer exists, write
   the dataclass (or at minimum a documented key inventory derived from
   `format_sql_generation_plan` and the validator's plan-shape passes). Two producers
   guessing at an undocumented dict is how the Cognos fork started.
4. **Are the source-coupled validator passes parameterised?** Several passes are Qlik-
   specific by name and by message text. Add a `source` parameter to the dispatcher
   mirroring the existing `dialect` parameter, with a rule table keyed by source, so a new
   source can opt out of checks that cannot apply to it instead of silently failing them.
5. **Can the corpus runner see your format?** Generalise the fixture-file lookup, or add a
   parallel corpus directory with its own runner. Trap 2 is not optional to fix.

If the user explicitly wants a spike or a demo and accepts the fork, that is their call —
but state the cost in one sentence (no gates, no corpus, diverging copies) so the decision
is informed rather than accidental.

## Phase B — build the pair

Pick the route that matches the work. Read the reference file fully before editing; each
one is a checklist of the extension points plus the specific hazard at each.

| Work | Read |
|---|---|
| New source format `<FMT>` | `references/add-source.md` |
| New destination `<TARGET>` | `references/add-destination.md` |
| Both at once | both, source first — a destination cannot be measured until something can be parsed |
| Auditing or de-forking existing pairs | `references/counter-examples.md` |

Throughout, use the user's real format and target names, not the `<FMT>` / `<TARGET>`
placeholders in the templates.

Two principles carried from the existing code, both worth honouring because they were
learned expensively:

- **Derive, don't assert.** Where the source does not state a fact (a grain, a cardinality,
  a column type, a join key), report it unresolved rather than defaulting. A silent default
  becomes a confident wrong answer downstream — an existing pair defaults unresolved
  cardinality to `many:one` in an `else` branch, and nothing tells the user.
- **Reuse by parameterising, never by copying.** If a canonical module almost fits, add the
  parameter. A copied module drifts within weeks: the forked copy of the generator in this
  repo has already lost its `dialect` argument entirely, so that pair cannot target anything.

## Phase C — re-earn the gates

A pair is done when the ladder in `references/gate-ladder.md` passes, and the report says
which rungs were *measured* versus *shape-checked only*. That distinction is a house rule
here: the compile gate runs real Spark, so Databricks output is executed; Fabric output is
checked for shape and explicitly never claimed to run. Copy that honesty. Claiming a target
passes on the strength of a string comparison is the failure this codebase keeps deleting.

Minimum bar for a new pair, all of which the ladder document spells out with commands:

- ≥5 corpus cases, at least one of which freezes **real generated output** verbatim and
  pins it at zero errors and zero warnings — otherwise the corpus only ever sees the shapes
  the deterministic renderer already produces
- new case names written into the appropriate baseline
- a construct-coverage harness for a new source (`CAPTURED` / `LOST` / `UNKNOWN` / `CRASH`
  per construct), imported by a unit test so the spec and the implementation cannot drift
- distinctness proof for a new destination (it resolves to its own strategy, and no
  operation silently inherits the base class)
- every new issue code classified, and the anti-vacuity guards still satisfied

## Templates

`templates/` holds skeletons matched to the real contracts. They are starting points, not
authorities — reconcile against what Phase 0 found:

- `source_adapter.py` — a `<FMT>Source` producing the engine's source contract
- `dialect_subclass.py` — a `<TARGET>Dialect` overriding every operation, with the
  registration and alias step spelled out
- `expected.json` — a corpus case's expectation file, with each budget key explained
- `coverage_harness.py` — the construct-coverage harness pattern, including the
  multi-surface Evidence idea and the UNKNOWN status
- `checklist.md` — the whole ladder as tickable items; copy it into the PR description

## Reporting

Close with a report that a reviewer can falsify:

1. **Seam map** — what Phase 0 actually found, and where it differed from this skill's notes
2. **What was wired vs. forked** — and if anything was forked, why, and what it costs
3. **Gate results** — each rung, its command, and its outcome; measured vs. shape-checked
4. **The four traps** — each one addressed, with the evidence, not just asserted
5. **Known gaps** — constructs recorded `LOST` or `UNKNOWN`, operations not executed
   anywhere, passes made no-ops for this source. A named gap is worth more than a clean
   summary that hides it, because the next person can act on it.
