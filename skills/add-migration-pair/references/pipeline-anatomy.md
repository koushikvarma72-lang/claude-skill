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
