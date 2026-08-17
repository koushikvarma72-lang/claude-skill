# Migration pair checklist — `<FMT>` → `<TARGET>`

Copy into the PR description. Strike out what does not apply and say why; an unexplained
blank reads as an oversight.

## Phase 0 — discovery

- [ ] Seam map re-derived against this checkout (not taken from the skill's snapshot)
- [ ] Divergences from the skill's notes recorded in the PR
- [ ] Source seam checked: does the source contract have callers outside its own package?
- [ ] Destination registry checked: who actually resolves through it vs. string-compares?
- [ ] Validator pass call list read (the docstring list is stale; the call list is truth)

## Phase A — seam wiring (skip only with a stated reason)

- [ ] Source contract has a real caller on the incumbent path, output byte-identical
- [ ] Contract docstring no longer claims one source's format is universal — or the
      transpile choice is documented
- [ ] `plan` shape written down (dataclass, or a derived key inventory in the PR)
- [ ] Validator dispatcher takes a `source` parameter beside `dialect`
- [ ] Corpus runner can see a case whose fixture is not named for the incumbent format
      — **verified by deliberately breaking a case and watching the gate go red**

## The four silent-green traps

- [ ] **1 Silent dialect fallback** — target resolves to its own strategy; no operation
      inherits the base class; coverage harness reports nothing `identical`
- [ ] **2 Skipped corpus cases** — malformed case dir fails rather than being skipped
- [ ] **3 Baseline decoration** — every new case written into the right baseline; a new
      target has its own baseline (the schema has no dialect dimension)
- [ ] **4 Unclassified findings** — every new code has a category marker, with no conflict
      against the intentionally-informational list; classification sweep test green
- [ ] An empty plan is a first-class error, not a clean high-scoring run (several passes
      early-return on an empty plan)
- [ ] Every guard being relied on is reachable from a live path, and no validation step
      returns "pass" from an empty/exception branch
- [ ] No `uuid4()` or randomness in emitted artifacts — two runs over one input must diff clean

## Source `<FMT>` (delete if destination-only)

- [ ] Capability inventory table in the PR (representable / lossy / not-present)
- [ ] Every `not-present` row resolved as IR extension **or** declared incompleteness
- [ ] Decoder: multiple candidates, added not replaced; healthy path byte-identical
- [ ] Degeneracy detector with a threshold derived from measurement, not tuned
- [ ] Payload router classifies by structural signature, never by value; no payload
      reaching the prompt twice
- [ ] Adapter registered in one lookup; extension `if/elif` and its `else` gone
- [ ] Dead extension allowlist and hardcoded source-type literal removed
- [ ] Parser emits the documented plan shape — no parallel vocabulary
- [ ] Masking before splitting (comments, literals, brackets, nested parens)
- [ ] Control-flow bodies recursed into (missing entities outrank wrong details)
- [ ] Renderer merges same-named contributions instead of skipping them
- [ ] Source names preserved exactly; qualified names split by character scan
- [ ] Unrepresentable constructs **reported**, never guessed
- [ ] Source-coupled validator passes generalised or documented no-ops
- [ ] Validator message text no longer names the incumbent source
- [ ] Coverage harness written, running the real entry point, multi-surface, with UNKNOWN
- [ ] Drift-lock test imports the harness
- [ ] Incumbent corpus unmoved

## Destination `<TARGET>` (delete if source-only)

- [ ] SQL vs non-SQL decided **in writing**
- [ ] Strategy subclass overrides every declared operation and attribute
- [ ] Verification status in the class docstring: executed vs. shape-checked, per operation
- [ ] Registered under canonical name **and** aliases; `.name` unique
- [ ] Non-SQL set updated (non-SQL targets only) — it gates finalize/audit/repair/size/reject
- [ ] Target-label chain, guidance dict, function-mapping rules, prompt tail updated
- [ ] Per-route dialect defaults validated against an allowlist
- [ ] Validator rule-table entry added (a missing key = zero checks)
- [ ] Builtin-function allowlist provided, or that pass explicitly not run for this target
- [ ] dbt-config gate allowlist updated
- [ ] Suggestions writable on this target (no rule contradicting another of the same dialect)
- [ ] Contract renderer emits this target's idioms; contract↔validator sweep includes it
- [ ] Non-SQL only: prompt builder, response section markers **and** keyword sniff, stub
      detection, pure/deterministic/byte-stable emitter
- [ ] Reconciliation quoting routed through the strategy
- [ ] Functions with no dialect parameter given one (see pipeline-anatomy §8)
- [ ] Customer-specific repair functions in the finalize path checked for name collisions
      with `<FMT>`'s tables

## Gates (see gate-ladder.md for commands)

- [ ] Unit suite green
- [ ] Classification completeness green
- [ ] Corpus + regression gate exit 0
- [ ] Corpus mean at the pinned value
- [ ] Source construct coverage: zero LOST, zero CRASH; UNKNOWNs named individually
- [ ] Destination distinctness: nothing unknown, nothing identical
- [ ] Executability: real analyzer green, **or** shape-only declared in writing
- [ ] Repair convergence tests green
- [ ] Reconciliation: exact counts / in-tolerance aggregates, or `unverified` reported
- [ ] Secrets scrubbed on every prompt path; zero output-leak findings

## Report

- [ ] Seam map, and where it differed from the skill's notes
- [ ] What was wired vs. forked, and the cost of any fork
- [ ] Gate results with measured vs. shape-checked split
- [ ] All four traps addressed **with evidence**, not asserted
- [ ] Known gaps named: LOST/UNKNOWN constructs, unexecuted operations, no-op'd passes,
      anything capped or sampled
