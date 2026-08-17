# Counter-examples: the two forks already in this repo

Read this before writing code. Both pairs below were added the fast way, and both now cost more
than they saved. The point is not to criticise them — one has genuinely better architecture in
places than the canonical path — it is that **neither can be measured**, and that is what makes
a pair maintainable.

Verify each claim yourself; these are snapshot observations:

```bash
# Does the second pair import the canonical modules, or reimplement them?
rg -n "^from backend\.(migration|extraction|sources)" backend/cognos/ | sort -u

# Duplicate function names across the canonical and forked generators
comm -12 \
  <(rg -o "^def (\w+)" -r '$1' backend/migration/sql_generation.py | sort -u) \
  <(rg -o "^def (\w+)" -r '$1' backend/cognos/sql_generation.py | sort -u)

# Test coverage per pair
ls tests/ | rg -i "cognos|tableau"
ls tests/__pycache__/ | rg -i "tableau"

# Corpus cases per pair
ls evals/corpus/
```

---

## Fork 1 — Cognos → Power BI (`backend/cognos/`)

**What it did well, and is worth stealing:** a real graph-orchestrated agent pipeline with
explicit conditional retry edges (generate ⇄ validate → finalize, twice: once for SQL, once for
DAX), and a rule-registry semantic classifier with documented rule ordering. Both are cleaner
than the equivalent inline logic in the canonical path. A per-measure confidence score and a
`safe_to_deploy` verdict also exist and are a good model.

**Why it is a fork:**

- It reimplements the generator module under the **same function names** as the canonical one.
  The two have already diverged in signature — the forked `validate_generated_sql` lost its
  `dialect` parameter entirely, so that pair structurally cannot target anything but its default.
- It reimplements the extractor the same way, with the same function names, and those have
  diverged too (extra filter parameters on one side).
- Its dialect handling is a four-entry dict of **prose hints**, standing in for the strategy
  pattern. Prose cannot be unit-tested; a strategy method can.
- Its validator is a handful of regex checks (empty / starts-with-SELECT / paren balance /
  trailing comma / dangling WITH) against the canonical 19 passes — with no codes, no levels, no
  dialect awareness, and none of the plan-coverage, ref-integrity, grain-risk or security passes.
- It keeps its own database file and its own session schema.
- It imports back into the host app module, creating a circular dependency.
- One of its files is ~3,000 lines of which roughly the first half is commented-out dead code.
- **Zero corpus cases. One smoke test.**

**The measurable consequence:** for that pair, "did my change help?" is unanswerable. There is no
baseline to regress against, so every change is a guess, and every improvement is a claim rather
than a measurement.

**If you are asked to extend it:** the cheapest real progress is to delete the duplicate
generator in favour of the canonical one with a `source` parameter, then give the pair five
corpus cases and a baseline. Those two steps make everything after them checkable.

## Fork 2 — Tableau → Power BI (`backend/integrations/tableau_powerbi_*`)

**What it did well:** it is the most *honestly scoped* pair in the repo. It never claims SQL
correctness, its split between deterministic conversion and AI-assisted conversion is documented
in the module docstring, and every AI converter degrades to an annotated scaffold with the
original formula embedded rather than failing — so a result is always usable.

Its Power BI emitter is also the **highest-quality reusable destination code in the repo**: pure
text builders, no network I/O, no randomness, and any "unique" identifier derived from a stable
hash of the names involved so the same input yields byte-identical output. If you need a Power BI
destination, start there.

**Why it is a fork:**

- It reuses exactly one canonical module (the input/output guard), and that behind a
  `try/except` that degrades it to a no-op.
- No IR — a JSON lineage graph is the only intermediate.
- No validation family at all. Its precheck is a name-collision check, not validation.
- No repair loop; a single AI call per calculation, falling back to a TODO scaffold.
- No score. Output quality is a free-text list of assumptions.
- **No test file at all** — only orphaned bytecode in `tests/__pycache__/` where one used to be.
  That stale `.pyc` is the clearest possible signal about this pair's state.

## The pattern to avoid, stated once

Both forks made the same trade: **skip the seam, ship the pair.** In both cases the seam existed
(one as a written contract, one as a registry) and was skipped because using it required changing
shared code. The result is two vocabularies for the same concepts, two copies of the same
functions drifting apart, and no way to tell whether either pair is getting better or worse.

When a canonical module almost fits your pair, the right move is to **add the parameter** — a
`source` argument beside the existing `dialect` argument, a rule table keyed by your format, a
registry entry for your target. It is more work in week one and less in month two, and it is the
difference between an extension and a fork.

## The two Power BI emitters, as a live example

There are currently two independent Power BI emitters that do not interoperate: the pure
deterministic builder described above, and a template-directory-copy path guarded by a
process-global lock and driven by module-level configuration. Both produce Power BI artifacts.
Only one can be reproduced and tested.

This is what "we'll unify it later" looks like at rest. If your pair needs a Power BI
destination, point at the pure builder and say explicitly in your report that you are not using
the other one, so the next person does not have to rediscover which is which.
