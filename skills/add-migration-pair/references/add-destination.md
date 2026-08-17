# Adding a new destination `<TARGET>`

## First: which axis, and which artifact families

Two independent questions, and answering only the first is how a destination ends up
half-built. Write both answers down before Step 1.

**Question 1 — dialect, or platform?**

- **A dialect** — the engine emits SQL in the target's grammar and nothing else. The incumbent
  default warehouse is exactly this: registered as a dialect, covered by the distinctness
  harness, and with **no deploy route, no execution path and no dashboard emitter anywhere in
  the repo**. Work is Steps 1–4 and 6 below.
- **A platform** — a dialect plus connection config and auth, warehouse execution, project
  scaffolding, a metric layer, dashboards, and its own route family. The incumbent target is
  this, and it is roughly an order of magnitude more code. Work is everything below.

**Question 2 — which of the five artifact families does `<TARGET>` owe?** Model bodies,
project scaffolding, semantic/metric layer, dashboards, reconciliation reports. Only model
bodies are on the main convert request; the rest are separate routes with separate notions of
done, and **the gate ladder speaks only for model bodies.** Run section 9 of
`scripts/discover_seams.sh` to see the current split, then list the families in scope.

**Question 3 — SQL or non-SQL model bodies?**

- **A SQL target** reuses the whole pipeline: finalize, audit, repair, size and reject gates.
- **A non-SQL target** (a semantic model, a BI artifact set, notebook code) skips that pipeline
  entirely and needs a prompt path, a response parser, an emitter and a *new* validation
  family. This is the harder case, because the existing gates assume SQL. A non-SQL target that
  quietly rides the SQL pipeline gets its output rewritten by CTE-shaped transforms.

---

## Step 0 — the trap that comes first

`get_dialect()` never raises. An unregistered name returns the default strategy with only a
`logger.warning`, so the engine emits the incumbent warehouse's SQL, correctly labelled with
your target's name, and nothing downstream can tell. This already shipped once here — seven of
nine strategy operations produced the wrong warehouse's SQL under a Fabric label.

So the acceptance criterion for "registered" is not *"it generated SQL"*. It is:

1. `get_dialect('<target>')` returns an instance whose type is yours, and
2. every operation that must differ from the default actually differs, and
3. no operation silently inherits the base class where the target diverges.

There is an existing test that asserts (3) explicitly for a sibling dialect by comparing
unbound methods against the base class. Extend it rather than writing a new one.

---

## Step 1 — the strategy subclass

Copy `templates/dialect_subclass.py`. Override **every** operation and attribute the base class
declares, even where your target agrees with the default — an inherited method is
indistinguishable from an unconsidered one, and the distinctness test treats it as a gap.

Get these facts right, because they are the ones that silently change results rather than
failing loudly:

- **Identifier quoting.** The same characters mean different things per family: double quotes
  are a string literal in Spark SQL, and are only an identifier quote in T-SQL when a session
  setting is on. Getting this fact right in the strategy also makes two validator behaviours
  correct for free, because they read the quoting fact from the strategy rather than restating
  it.
- **Date-format tokens.** Java-style patterns and warehouse-style patterns look similar and
  silently parse differently.
- **Cast spelling and type names.** A bare string type in some T-SQL contexts defaults to a
  short length and **truncates silently** — a length is not optional there the way it is
  elsewhere.
- **Function existence.** Several date/number helpers exist in one family and not another, and
  at least one exists in both with different argument semantics (a formatter that takes numbers
  in one engine and dates in another).

State your verification status in the class docstring, per house rule: which expressions are
*executed* against a real engine and which are written from documentation and checked for shape
only. The existing Fabric strategy does this explicitly, and the eval harness relies on the
distinction rather than glossing it.

Where two spellings exist, prefer the older and more widely supported one. The existing Fabric
strategy chose pre-modern T-SQL idioms deliberately: the vendor docs list what is unsupported
without confirming what is supported, so a construct that has worked for a decade is the smaller
bet.

## Step 2 — register, including aliases

Add your instance to the registry under its canonical name **and** every alias users will type.
Aliases are how the incumbent handles the fact that people say "spark" and "pyspark" and
"databricks" for overlapping things. Also confirm your `.name` is unique — a test asserts that,
because two dialects sharing a name makes the registry's diagnostics useless.

## Step 3 — the branches that bypass the registry

The orchestration layer string-compares the dialect rather than resolving it. Find and handle
each site:

```bash
rg -n "NON_SQL_DIALECTS|== 'powerbi'|== 'pyspark'|_SNOWFLAKE_ONLY|_SPARK_ONLY" backend/app.py
rg -n "data\.get\('dialect'" backend/app.py
rg -n "def get_dialect_guidance|def get_function_mapping_rules" -A 10 backend/migration/sql_generation.py
```

What you will need to touch:

- the **non-SQL set**, if your target is non-SQL — it gates finalize, audit, repair, the size
  gate and the reject gate in one place
- the **target label** string chain used in prompts and progress messages
- the **dialect-mismatch construct tables**, which are hand-written and have no arm for several
  registered dialects — meaning those targets get no mismatch check at all today
- the **prose guidance dict** and the **function-mapping rules**, which is where the prompt
  learns your target's idioms
- the **prompt tail**, if the generic prompt body contains the incumbent warehouse's examples;
  in the measured snapshot it does, and a later enforcement block exists purely to counteract
  it for one target. Prefer fixing the ordering over adding a second counterweight.
- the **per-route dialect defaults**, which disagree with each other and are not validated
  against an allowlist. Adding validation here converts a silent wrong-target run into an error,
  which is the whole point.

While you are here: the mechanical post-generation rewriter handles exactly one target family
and returns everything else unchanged. If your target needs deterministic rewrites, add a peer
function rather than widening the existing one's membership test.

## Step 4 — validator rules for `<TARGET>`

1. **Add a rule-table entry.** A missing key means **zero** dialect checks — and at least one
   registered dialect currently has an empty list, which is a live example of the hole. Rules
   are pattern/level/code/message/suggestion tuples.

   **The rule table does not normalise aliases.** The strategy registry maps many names to one
   instance, but the validator's rule table is looked up by the raw dialect string — so an
   alias you registered in step 2 resolves to the right *strategy* and gets **zero rules**.
   Confirm which of your names actually have rules:

   ```bash
   rg -n "_DIALECT_RULES\s*(:|=)" -A 40 backend/migration/validator.py
   rg -n "_DIALECT_RULES\.get" backend/migration/validator.py
   ```

   Registered aliases with no rules exist today. Either normalise at lookup or list every
   alias as a key; a registry entry alone is not coverage.
2. **Register every new code prefix** in the category markers, alongside the existing
   per-dialect prefixes. Skip this and every finding for your target is `informational` and
   drives no repair (trap 4).

   **First check for a conflicting decision.** There is an explicit
   "intentionally informational" list, and at least one existing per-dialect code sits in it —
   so blanket-registering that dialect's prefix contradicts a deliberate choice, and the
   classification sweep will fail you either way until the conflict is resolved (usually by
   renaming the outlier code, not by weakening the prefix).

   ```bash
   rg -n "_INTENTIONALLY_INFORMATIONAL" -A 12 backend/migration/sql_generation.py
   ```
3. **Extend the two dialect gates:** the dbt-config allowlist, and the builtin-function check
   (which is gated to one engine family and resolves against that engine's allowlist). For a new
   target you need either its own allowlist — kept honest against the real engine, as the
   existing one is by a dedicated test — or an explicit decision not to run that pass.
4. **Suggestions must be writable on the target.** There is a test asserting no suggestion
   recommends a construct another rule of the *same* dialect forbids. This has bitten before: a
   finding's suggested fix named a function that the target's own dialect pass reports as an
   error, and which the engine rejects on that type anyway. Add your dialect to that test's loop.

## Step 5 — the contract and prompt must speak `<TARGET>`

The contract comment the model is asked to honour is rendered from the IR and contains
target-specific instructions. If it renders in the incumbent's dialect, the prompt tells the
model to write SQL the validator then rejects — and there is a sweep over every fixture × every
dialect for precisely that contradiction. Add your dialect to it.

For a **non-SQL** target, four more things:

- a prompt builder for the target's languages, modelled on the existing non-SQL builder
- section markers in the response parser, added to both the split patterns and the keyword sniff
- per-target stub detection on the one-shot path (so a scaffold-only answer is not scored as
  output)
- an emitter. Prefer a **pure, deterministic, byte-stable** builder: given the same input it
  must produce identical bytes, with any "unique" identifier derived from a stable hash of the
  names involved. There is already one emitter in this repo built that way and another built by
  copying a template directory under a process-global lock. Reuse the first pattern; the second
  cannot be tested or reproduced cleanly.

  **Specifically: no `uuid4()` in emitted artifacts.** One existing emitter mints a fresh UUID
  per artifact identity, so two runs over identical input produce different bytes and cannot be
  diffed at all. That single choice makes every downstream gate impossible — you cannot have a
  golden corpus, a regression baseline or a frozen-output case for an emitter whose output
  changes every run. Check for it before you build anything on top:

  ```bash
  rg -n "uuid4|uuid\.uuid|random\." backend/ --type py | rg -v test
  ```

## Step 6 — gates for `<TARGET>`

**Distinctness.** Add the target to the dialect-coverage harness's target list with per-operation
"must differ" expectations, and make the associated test assert the harness reports nothing
unknown and nothing identical. This is the direct guard against Step 0's trap.

**Executability.** The compile gate runs a real analyzer for one target family only, and renders
corpus cases at that target. You have two honest options:

- write an analyzer for `<TARGET>` that returns **UNKNOWN when it cannot run**, never "clean",
  and parameterise the gate to select it; or
- declare in writing that `<TARGET>` is **shape-checked only**.

The house rule is explicit: saying an expression passes on the strength of a string comparison is
the kind of unverifiable pass this project keeps deleting. Note also that the existing gate's
exit codes distinguish "did not resolve" from "could not run" and never return success for the
latter — preserve that.

**Baseline.** The baseline is a flat case→score map with no dialect dimension. Give `<TARGET>` its
own baseline file (or add a dialect level to the schema); otherwise a run at your target compares
its scores against the incumbent's numbers and the gate is meaningless (trap 3).

**Reconciliation.** The row-count and aggregate query builders use one warehouse's quoting and
three-part naming. Route them through your strategy's identifier quoter. The comparators
themselves are platform-neutral and need nothing.

## Step 7 — sweep for things with no dialect parameter

See `pipeline-anatomy.md` §8. Each of these emits target-specific text with no way to ask for a
different target, and each needs a parameter rather than a second hardcoded branch. Include the
semantic-layer module in the sweep if `<TARGET>` should get metrics — in the measured snapshot it
is one warehouse's feature from its YAML version constant through to its DDL statement form, and
its identifier quoting bypasses the strategy entirely.

## Step 8 — the families beyond model bodies (platform targets only)

Skip this entirely if `<TARGET>` is a dialect. If it is a platform, each family below is its own
piece of work with its own notion of fidelity, and **none of them is covered by the gate
ladder.**

**Project scaffolding.** Emitters for the project file, the connection profile, the sources
declaration and the schema file already exist — but in `backend/integrations/`, not
`backend/migration/`, which is where people look and fail to find them. Locate them before
writing new ones:

```bash
rg -ln "dbt_project|profiles\.yml|sources\.yml|schema\.yml" backend/
```

Expect three findings. The project builder is already parameterised at the identifier level
(there is a quote-character argument) so it is genuinely extensible. The project *file* is not:
its name is a literal, and the connection profile renderer is written for one platform only. And
there are **three separate schema-file generators, only one of which has a production caller** —
extend the wired one; do not add a fourth.

**Semantic / metric layer.** One warehouse's feature end to end: a spec version constant, a
minimum-runtime constant, a platform-specific DDL statement form, and identifier quoting that
bypasses the dialect strategy. For `<TARGET>` this is a new renderer, not a parameter. Critically,
it shares its **expression translator** with the dashboard path on purpose — the module says a
second copy would drift. Route `<TARGET>` through that one translator.

**Dashboards.** The largest hidden surface. In the measured snapshot the generator is bound to
one platform's dashboard API and widget schema, sits on its own route family under that
platform's prefix, and is **not reachable from the main convert request at all**. To produce
dashboards for `<TARGET>` you need: a source-expression → target-query translator (reuse the
shared one), a chart-type map, a dataset/join planner, a widget-spec emitter, a page/layout
packer, and a create-or-update API client.

Its quality story is worth copying and worth being honest about:

- there is a **counted coverage summary** (`mapped` / `skipped` / `non_chart` / `filters` /
  `pages` / `datasets`) — not a 0–1 score
- there is a large fidelity test suite whose docstring is the de-facto spec, written case by
  case against one real app
- there is **no entry in `evals/` and no entry in the deploy gate**

So for a dashboard family, the honest report is the counted summary plus the test suite, stated
as such. Do not let "the gates are green" stand in for it — the gates never looked.

## Step 9 — make `<TARGET>` selectable (or it is not shipped)

The frontend keeps its **own** list of sources and targets, and it is not derived from the
registry. In the measured snapshot the backend fully supports several targets that no user can
select, which is the clearest possible proof that backend completion is not shipping.

```bash
rg -n "MIGRATION_PATHS|DEST_LABELS|DEST_DIALECT|SOURCE_LABELS" frontend/src
rg -n "includes\(_storedDialect\)|qvf_dialect" frontend/src
```

Expect a source→allowed-targets map, label maps, a target→dialect map, a hand-written routing
ladder rather than a table, and a separate allowlist in the client store. Note the "coming soon"
convention: a source whose target list is empty renders disabled with that suffix — which is a
good way to land a partially-finished pair honestly rather than hiding it.

Also add the routes. The house pattern is a `register_<thing>_routes(app, ...)` function with
keyword-only dependency injection, called from the app module; all existing pairs follow it and
you should too. Check what the existing pairs needed:

```bash
rg -n "register_[a-z_]*routes\(" backend/app.py
```

## Step 10 — report

Beyond the standard structure, a destination report must state four things a reviewer cannot
infer:

1. **Which axis** — dialect or platform — and which artifact families were in scope.
2. **Per strategy operation**, whether it was **executed** against a real engine or
   **shape-checked**. A reviewer reading "all gates green" without that split cannot tell your
   target from a relabelled default — exactly the confusion Step 0 describes.
3. **For each family beyond model bodies**, its own evidence, stated as what it is (a counted
   coverage summary and a test suite is a legitimate answer; "the gates passed" is not, because
   the gates do not look at those families).
4. **Whether a user can select it.** Backend-complete and shipped are different states, and the
   repo has live examples of the former being mistaken for the latter.
