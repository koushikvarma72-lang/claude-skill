# Pipeline anatomy — where the seams actually are

Read this after running the Phase 0 greps. It explains what each result means. Line numbers
below are from one snapshot of `qvf_decoder 2` and **will drift**; every section gives you
the command to re-derive the fact. If the repo disagrees with this file, the repo wins and
your report should note the drift.

## Contents

- [1. The canonical request flow](#1-the-canonical-request-flow)
- [2. Stage boundaries and what actually crosses them](#2-stage-boundaries-and-what-actually-crosses-them)
- [3. The source seam — declared, not load-bearing](#3-the-source-seam--declared-not-load-bearing)
- [4. The destination seam — real, but bypassed](#4-the-destination-seam--real-but-bypassed)
- [5. The IR is neither source- nor destination-agnostic](#5-the-ir-is-neither-source--nor-destination-agnostic)
- [6. The validator: three kinds of pass](#6-the-validator-three-kinds-of-pass)
- [7. How severity actually reaches the repair loop](#7-how-severity-actually-reaches-the-repair-loop)
- [8. Things that have no dialect parameter at all](#8-things-that-have-no-dialect-parameter-at-all)
- [9. The five artifact families](#9-the-five-artifact-families)
- [10. The exposure layer — routes, frontend, persistence](#10-the-exposure-layer--routes-frontend-persistence)

---

## 1. The canonical request flow

The Qlik path is **two HTTP requests**, not one, which matters because a new source has to
decide which of them it is replacing.

**Request 1 — `POST /api/upload`:** save file → branch on extension → `extract_qvf` →
persist session/file/extracted rows → derive a model from the script → build the session
bundle (which re-extracts the script from the stored blob, resolves `$(vVar)` variables,
then caches a `plan`).

**Request 2 — `POST /api/regenerate`:** submit an async job → build prompts → one-shot AI
call (or the explicit validation loop) → `finalize_generated_sql` → three parallel audits
→ blocking-issue partition → repair call → re-audit → join-contract coverage → persist →
SSE `done`.

Re-derive:

```bash
rg -n "@app\.route\('/api/(upload|regenerate)" backend/app.py
rg -n "def (upload_file|regenerate|run_regeneration_job|migrate_qvs_to_dbt)\b" backend/app.py
```

Two facts about request 2 that catch people out:

- The finalizer runs **twice** (once inside the migration function, once in the job wrapper),
  and the validator runs at least twice from independent call sites. A transform that is not
  idempotent will be applied twice.
- The loop is gated by policy and is effectively off by default; the one-shot + repair path
  is what production traffic takes. Do not tune the loop expecting it to run.

## 2. Stage boundaries and what actually crosses them

| Boundary | The thing that crosses it | Typed? |
|---|---|---|
| decode → parse | a `str` script | no |
| parse → IR | `plan: list[dict]` | **no — this is the important one** |
| IR → renderer | `MigrationIR` dataclass | yes |
| renderer → validator | generated text + the same `plan` | partially |
| validator → repair | `list[ValidationIssue]`, then re-derived *category strings* | partially |

The untyped `plan` is the real source contract. Every downstream consumer — the IR builder,
the join contract, the finalizer, the integrity checker and roughly forty private helpers —
reads keys out of it by name with no schema anywhere. Reconstruct the key inventory from its
formatter and from the validator's plan-shape passes:

```bash
rg -n "def format_sql_generation_plan" -A 60 backend/migration/sql_generation.py
rg -n "\.get\('(table|source|source_type|source_tables|fields|is_concatenate|is_mapping|is_dropped|filters|grain)'" backend/migration/validator.py
```

Keys observed in that snapshot include: `table`, `source`, `source_type`
(`from` | `resident` | `inline`), `source_tables`, `fields`, `filters`, `is_concatenate`,
`concat_target`, `is_mapping`, `is_dropped`, `is_distinct`, `groupBy`, `orderBy`,
`joinType`, `join keys`, `preceding_stages`, `keep_source_fields`. Confirm against the repo
rather than trusting this list.

## 3. The source seam — declared, not load-bearing

`backend/sources/contract.py` defines a `MigrationSource` dataclass and
`backend/sources/qvf_source.py` implements one producer. In the measured snapshot,
**nothing outside `backend/sources/` imported either of them.** The `qvf_source` docstring
says so itself: *"It changes nothing about /api/upload; it just packages the same inputs the
route already derives."*

There is a second implementer, and it does not change the picture: it is labelled in its own
header as a spike that nothing in the running app imports. So the contract has **zero wired
implementers**, not one. Telling someone to "implement `MigrationSource`" without also naming
the route to rewire adds a third.

The contract is also **narrower than its consumers**. The dashboard and semantic paths need
visualizations, sheets, master measures, master dimensions, associations and variables — the
dashboard generator reads them from the stored extraction blob because the contract has no
fields for them — and the reconciliation oracle payload travels out-of-band the same way. So
"conforms to the contract" and "can feed the engine's consumers" are different claims.

What the request really dispatches on:

```bash
rg -n "endswith\('\.zip'\)|endswith\('\.qvf'\)|ALLOWED_EXTENSIONS" backend/app.py
```

In that snapshot: a `.zip` branch that walks for `.qvf` members, and an `else` that feeds
**any** non-zip upload to the QVF extractor unconditionally. There is no source-type
parameter on the route. `ALLOWED_EXTENSIONS = {'qvf'}` is defined and never referenced —
which is worse than absent, because someone will edit it and observe no effect.

Also note the contract's own constraint: `script` is documented as the Qlik load script and
"always populated", and the documented engine pathway is `contract.script →
extract_sql_generation_plan → build_migration_ir`. So the contract as written accepts one
format. `resolved_model` is the slot intended for a source that can introspect a model
directly; it is empty on the QVF path and nothing consumes it yet.

**Consequence for a new source:** you are choosing between three honest options, and you
should name which one you chose.

| Option | What it means | When it is right |
|---|---|---|
| Transpile to Qlik script | Emit `.qvs`-shaped text from your format | The format is genuinely ETL-script-like and the round trip loses nothing |
| Fill `resolved_model` | Teach the plan builder a second input | The format exposes a model directly (an API, a semantic layer file) |
| New plan producer | Your own parser emitting the `plan` shape | The format is structurally unlike a load script |

The third is usually correct and is the only one that scales. It also forces you to type the
plan, which is Phase A item 3.

## 4. The destination seam — real, but bypassed

`backend/migration/dialect_strategy.py` is a proper strategy pattern: a base class, one
subclass per family, and a name→instance registry with aliases. It is the healthiest
extension point in the codebase. Its operations in the measured snapshot:

`string_type`, `number_type`, `yyyymm_format` (attributes) and `quote_identifier`, `cast`,
`try_cast`, `typed_null`, `yyyymm_to_date`, `add_months`, `date_trunc_month`,
`month_abbrev`, `date_to_yyyymm_string` (methods).

Two problems to know about:

**(a) The resolver never fails.** An unknown name returns the default strategy with a
warning. The docstring records the incident this caused verbatim — a caller asking for
Fabric received Snowflake, correctly labelled, and was told nothing. Your registration step
is therefore not "add an entry", it is "add an entry **and** prove distinctness".

**(b) `app.py` does not use the registry.** It string-compares the dialect it received from
the request. Re-derive the bypass sites:

```bash
rg -n "dialect or ''\)\.lower\(\)|== 'powerbi'|== 'pyspark'|NON_SQL_DIALECTS" backend/app.py
rg -n "data\.get\('dialect'" backend/app.py
```

Expect: a `NON_SQL_DIALECTS` set that gates the whole finalize/audit/repair/size pipeline; a
string-equality chain building the human-readable target label; a hand-written table of
"Snowflake-only" and "Spark-only" constructs used for a mismatch check that has no arm for
several registered dialects; and per-route `dialect` defaults that disagree with each other
and are **not validated against any allowlist** (contrast the sibling params, which are).

So a new destination has three layers to satisfy: the strategy registry (behaviour), the
`app.py` string branches (orchestration), and the validator's per-dialect rule table
(checking). Missing any one of them is silent.

## 5. The IR is neither source- nor destination-agnostic

The IR is the best-typed thing in the pipeline and still leaks both ends.

**Source leakage** — field names that encode Qlik concepts: `source_type: 'resident'`,
`is_concatenate` / `concat_target`, `is_mapping` (backing `ApplyMap`), `is_island_table`
(the associative-model "data island"), `appears_in_addmonths`,
`storage_type: 'integer_yyyymm'`, `intentional_typos`, and a directives structure that is
essentially a list of Qlik statements (`RENAME FIELD`, `QUALIFY`, `NULLASVALUE`, `STORE`,
`TAG FIELD`, `COMMENT FIELD`).

**Destination leakage** — the IR stores *rendered target SQL* (a date conversion expression
produced by the dialect strategy at build time), and the contract-comment renderer emits
dbt-specific prose (`ref()`, `source('raw', …)`, `models/<name>.sql`) from inside the IR
module.

```bash
rg -n "class (TableEntry|MigrationIR|ModelDirectives|DateFieldEntry)" -A 30 backend/migration/ir.py
rg -n "def render_ir_contract_comment" -A 20 backend/migration/ir.py
```

**Guidance.** For a new source, rename toward neutral concepts as you touch things
(`is_concatenate` → an append/union relationship; `'resident'` → "upstream model") but do
not attempt a big-bang rename — the corpus is your only regression net and it must stay at
its baseline. For a new destination, the contract renderer is the thing to extract: it
should be a destination-side renderer selected by target, not prose living in the IR.

## 6. The validator: three kinds of pass

There is no decorator and no registry — the pass order is a hand-written call list in the
dispatcher, and the module docstring's numbered list is stale. **The call list is ground
truth.**

```bash
rg -n "def validate_migration_sql" -A 60 backend/migration/validator.py
rg -n "^def _pass_" backend/migration/validator.py
```

Sort what you find into three buckets, because each behaves differently for a new pair:

- **Source-coupled** — semantics of the source language, residue of untranslated source
  functions, associative-model checks, row-generator translation, mapping-table handling,
  conversion fidelity read out of source expressions. These need a `source` parameter or a
  documented no-op for your format. Several also have "Qlik" in their **message text**,
  which will lie to users of a different source.
- **Source-agnostic** — security patterns, cartesian/`ON TRUE` grain risk, always-null
  columns, ref-column integrity, parens/DDL structure. These work as-is for any pair and
  are the reason reusing the validator beats forking it.
- **Destination-coupled** — the dialect rule table (keyed by dialect name; a missing key
  means **zero** checks, and at least one registered dialect has an empty list today), the
  builtin-function allowlist (gated to one engine family), and the dbt-config gate (keyed by
  an allowlist tuple).

## 7. How severity actually reaches the repair loop

This is the least intuitive part of the engine and trap 4 lives here.

`ValidationIssue` has a `level` string (`error` / `warning` / `info`) and a `code`. Neither
is an enum. But the repair decision does **not** read `level` — it reads a *category*
computed by substring-matching markers against the issue's rendered text, producing one of
`compile_error`, `semantic_error`, `metadata_warning`, `informational`. Only the first two
drive repair and blocking.

```bash
rg -n "def validation_issue_category" -A 80 backend/migration/sql_generation.py
rg -n "_INTENTIONALLY_INFORMATIONAL" -A 12 backend/migration/sql_generation.py
```

`informational` is the fall-through, so **an unclassified code is indistinguishable from a
code someone deliberately decided was a note.** That is why an explicit
"intentionally informational" list exists and why a test sweeps every code for
classification. Register your markers.

Two further rules in this area, both enforced by tests, both easy to break:

- A finding may be **withheld from the repair prompt** only if it is non-blocking. Withholding
  a blocking finding leaves it blocking forever with nothing able to clear it — that deadlock
  actually happened.
- A repair candidate is **rejected if it regresses**, and the loop must never discard a
  better candidate for a worse one. If you add a repair path for a new target, wire the same
  regression detector.

## 8. Things that have no dialect parameter at all

These emit target-specific text with no way to ask for a different target. A new destination
must give each one a dialect parameter (preferably delegating to the strategy) rather than
adding a second hardcoded branch:

```bash
rg -n "def _typed_null|def _sql_column_ref|def enforce_global_yyyymm|def quote_identifier" backend/migration/
rg -n '"`\{|f"`\{|backtick' backend/migration/semantic_layer.py backend/migration/model_contract.py backend/migration/reconciliation.py
```

Expect to find: a typed-NULL helper with hardcoded types and double-quoted identifiers; a
column-reference helper that double-quotes unconditionally (with a narrow sibling that
exists only because the original was wrong on Spark); a global date-coercion pass with no
dialect argument at all; an identifier quoter in the model-contract module that emits
backticks unconditionally; row-count and aggregate query builders in the reconciliation
module using backticked three-part names; and a semantic-layer module that is
Databricks-only from its YAML version and minimum-runtime constants through to its DDL
statement form.

Also watch for **customer-specific repair functions** in the finalize path — functions
matching one estate's literal CTE and column names, invoked unconditionally. Several were
already deleted for this reason and a comment records it; the remainder are a live hazard,
because a new source whose tables happen to share those names will have another customer's
repair logic applied to it. Grep the finalize path for suspiciously specific identifiers
before you trust its output for a new pair.

## 9. The five artifact families

The single most common scoping error is treating "destination" as one thing. It is five, and
only the first is on the main convert request:

| Family | Lives in | On `/api/regenerate`? |
|---|---|---|
| Model bodies (SQL or code) | `backend/migration/sql_generation.py` | **yes** |
| Project scaffolding (project file, connection profile, sources, schema) | `backend/integrations/dbt_*_routes.py` | no — download / local-runner routes |
| Semantic / metric layer | `backend/migration/semantic_layer.py` | no |
| Dashboards | `backend/integrations/aibi_dashboard_generator.py` + `dashboard_routes.py` | no — own route family under one platform's prefix |
| Reconciliation / oracle reports | `reload_reconciliation.py`, `reload_verification.py` | no |

```bash
rg -ln "dbt_project|profiles\.yml|METRICS LANGUAGE|lakeview|WIDGET_SPEC" backend/
rg -n "register_[a-z_]*routes\(" backend/app.py
```

Three things to know before planning a destination:

- **Scaffolding exists** — this surprises people, because it lives in `integrations/` rather
  than `migration/`. It is partly parameterised (there is a quote-character argument) and partly
  not (a literal project name, a one-platform connection profile). There are **three** schema-file
  generators and only one has a production caller; extend that one.
- **The dashboard family is a whole subsystem**, bound to one platform's dashboard API and widget
  schema, with its own translator, chart map, join planner, spec emitter and API client. Its
  quality signal is a counted coverage summary plus a large fidelity test suite — **no score, and
  nothing in `evals/` or the deploy gate.**
- **One expression translator, two consumers.** The semantic layer deliberately reuses the
  dashboard path's translator, and says in its own comments that a second copy would drift. Route
  a new target through it.

## 10. The exposure layer — routes, frontend, persistence

Backend-complete is not shipped, and the repo proves it: several dialects are fully registered,
strategy-backed and covered by the distinctness harness, and **no user can select any of them.**

**Frontend.** One shared component holds a source→allowed-targets map, label maps for both ends,
and a target→dialect map; routing is a hand-written ladder rather than table-driven, and the
client store keeps its own separate allowlist. **And that is not the only list** — audits of this
repo have turned up on the order of twenty independent hardcoded target lists, including a second
target dropdown in a different view that omits targets the first one offers. None of them derive
from the backend registry, so they drift silently and independently.

```bash
rg -n "MIGRATION_PATHS|DEST_LABELS|DEST_DIALECT|SOURCE_LABELS" frontend/src
rg -n "includes\(_storedDialect\)|qvf_dialect" frontend/src
# then sweep wider — there will be more than the shared component
rg -n "databricks.*snowflake|snowflake.*databricks" frontend/src backend/ --type-add 'js:*.js' -tjs -tpy
```

Two conventions worth knowing. A source whose target list is empty renders **disabled with a
"coming soon" suffix** — the honest way to land a partially-finished pair. And the real fix for
the drift is to **derive every list from the registry and add a test that fails when they
diverge**; adding your target to twenty lists by hand guarantees the twenty-first is missed.

**The dialect sweeps iterate literal tuples, not the registry.** Several cross-dialect tests and
harnesses loop over a hardcoded target list, so registering a new dialect does **not** enrol it in
its own coverage. Check before assuming you are tested:

```bash
rg -n "for dialect in \(|TARGETS = \(" tests/ evals/
```

Same class of bug as the frontend lists, same fix: iterate the registry.

**Routes.** The house pattern is `register_<thing>_routes(app, ...)` with keyword-only dependency
injection, called from the app module. All three existing pairs follow it — it is the one
genuinely shared convention across them, and worth following even when the rest of a pair forks.

**Persistence needs no change, and must not be forked.** The extraction tables are JSON-blob
shaped (`tables_json`, `associations_json`, `script_text`, `metadata_json`, `graph_json`,
`regeneration_json`) with a format-tag column already present, and there is a real versioned
migration runner keyed on the database's user-version pragma, plus an additive column helper. So
a new source or target needs no schema work in the normal case. One existing pair nevertheless
ships an entire second database file with re-declared tables and **no** migration runner — that
is part of why it cannot report on itself.

The dialect is **not persisted per session** at all: it arrives in each request body and is
discarded, with the client as the only durable store. Per-route defaults disagree with each other
and are unvalidated, so a destination-adder must audit every route that reads it.
