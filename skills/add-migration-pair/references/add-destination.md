# Adding a new destination `<TARGET>`

Destinations split cleanly in two, and the split decides most of your work:

- **A SQL target** (another warehouse or dialect) reuses the whole pipeline. Work is a strategy
  subclass, a rule table, and the branches that bypass the registry.
- **A non-SQL target** (a semantic model, a BI artifact set, notebook code) skips the SQL
  finalize/audit/repair pipeline entirely. Work is a prompt path, a response parser, an emitter,
  and a *new* validation family — and this is the harder of the two, because the existing gates
  assume SQL.

Decide which you are, in writing, before Step 1. A non-SQL target that quietly rides the SQL
pipeline gets its output rewritten by CTE-shaped transforms.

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

## Step 8 — report

Beyond the standard structure, a destination report must state, per strategy operation, whether
it was **executed** against a real engine or **shape-checked**. A reviewer reading "all gates
green" without that split cannot tell your target from a relabelled default — which is exactly
the confusion Step 0 describes.
