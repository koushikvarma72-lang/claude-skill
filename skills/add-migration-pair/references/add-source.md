# Adding a new source format `<FMT>`

Work in this order. Each step ends with something you can run, because the whole point of the
order is that you are never more than one step from evidence.

Before starting, confirm Phase A from SKILL.md is done — specifically that the source
contract has a real caller, the `plan` shape is written down, and the corpus runner can see
a case whose fixture is not named `source.qvs`. If those three are not true, adding `<FMT>`
means putting it beside the Qlik code, and you have written a fork.

---

## Step 1 — capability inventory (before any code)

Produce a three-column table of every construct `<FMT>` can express, mapped to what the
engine's `plan` and IR can represent:

| `<FMT>` construct | Plan/IR representation | Verdict |
|---|---|---|
| … | … | `representable` / `lossy` / `not-present` |

This is not busywork; it is the artifact that prevents the worst outcome. A source whose
gaps are unknown produces migrations that look complete and are not — and the project has
already been burned by exactly this at the front of the pipeline, where one real app decoded
partially and the extractor reported success, handing sheet JSON downstream as if it were a
load script.

For every `not-present` row, decide now: extend the IR, or declare incompleteness. There is
no third option. "It'll usually be fine" is how a silent truncation ships.

Write the table into the PR. It becomes the spec for Step 6's coverage harness.

## Step 2 — acquire and decode

Add `backend/extraction/<fmt>_runtime.py` (or extend an existing extractor if `<FMT>` shares
a container format) exposing something shaped like `extract_<fmt>(path, work_dir) -> dict`
with at least the payload the parser needs.

Two lessons from the QVF decoder worth copying:

- **Try multiple decode candidates, and add rather than replace.** The QVF decoder recovers
  sections that fail a trailing checksum by retrying as a raw stream two bytes in. It was
  added as an *extra* candidate and verified byte-for-byte against healthy streams, because a
  fix that degrades the already-working path is worse than the bug.
- **Recovery ships with detection.** Partially-recovered content is more dangerous than none:
  an empty plan produces an obviously empty migration, while a third of a script produces a
  *confident* migration of a third of the app. Add a degeneracy detector, and derive its
  threshold from measurement — the existing one reads its cutoff off an observed bimodal gap
  in longest-repeated-character runs, and the first version of that detector was deleted for
  flagging every section in the corpus, i.e. having zero discriminating power.

If `<FMT>` carries mixed payloads in one blob (metadata, model JSON, script, variables),
write a payload router that classifies each segment **by structural signature, never by
value**, and returns each payload once. The existing router exists because the same script
was reaching the prompt twice — once escaped inside JSON, once decoded — and the parser was
treating JSON lines as script statements.

## Step 2b — secrets, before any text reaches a prompt

Do this the moment the decoder produces text, not later. Source files embed connection
strings, DSNs and inline credentials, and there is **one** scrubbing registry that runs at the
top of every prompt-building path so no caller can forget it. A weaker duplicate of those
patterns once existed elsewhere and was deleted for being a second place to be wrong.

```bash
rg -n "def scrub_secrets|def scan_output_leakage" backend/migration/input_guard.py
rg -n "scrub_secrets|scan_output_leakage" --type py | grep -v "^tests/"
```

`<FMT>` will have credential syntax the incumbent patterns do not match. Add those patterns
**to that module**, and add a test that a `<FMT>` fixture containing a credential produces no
leak finding and no secret in the plan, the rendered output or the prompt. The incumbent has
exactly that test, and it is what justifies having done redaction before opening up parsing.

## Step 3 — the source adapter

Copy `templates/source_adapter.py` to `backend/sources/<fmt>_source.py`. It produces the
engine's source contract from a `<FMT>` input, with a `from_extracted` factory (so a route
holding an already-extracted payload can adopt it for free) and a `load` factory.

Set the provenance fields honestly — they are diagnostics, and a wrong `source_kind` makes
every subsequent log misleading.

**The contract is narrower than its consumers.** Before you decide `<FMT>` "fits", check what
the downstream families actually ask for. In the measured snapshot the dashboard and semantic
paths need visualizations, sheets, master measures, master dimensions, associations and
variables — and the variables matter more than they look, because a measure carrying an
unresolved variable reference is *refused* rather than guessed. None of those fields are in the
source contract; the dashboard path reads them from the stored extraction blob instead. Same
for the reconciliation oracle payload (see Step 6b).

So decide explicitly, and write it in the PR: which of those consumers can `<FMT>` feed, and
which are out of scope for this increment? Widening the contract is the better fix, but an
honest "this source cannot feed the dashboard path yet" is a legitimate increment. Silently
feeding it `None` is not.

Then wire the dispatch. This is the part that decides fork-or-extension:

- Route the upload by **declared or sniffed source type**, resolved through one lookup, not
  through a chain of `endswith` checks whose `else` branch means "assume the incumbent".
- Stop persisting a hardcoded source-type literal in the uploaded-files row.
- If a live-API variant of `<FMT>` is plausible later, note that the contract already
  anticipates two producers for one format (a file and a live engine) — design the adapter so
  the second one is a sibling factory, not a copy.

Run: the Qlik corpus. It must not move. A source addition that changes the incumbent's
scores has changed shared behaviour, and you want to know that now.

## Step 4 — parse to the plan

This is the largest item. Budget accordingly; the incumbent's parser is thousands of lines
and earned that size through measured defects.

Emit the documented `plan` shape (Phase A item 3). Do not invent parallel keys — a second
vocabulary means every downstream consumer needs a branch, which is the fork again.

Techniques from the incumbent parser that are worth copying rather than rediscovering:

- **Mask first, then split.** Comments, string literals, bracketed identifiers and nested
  parens must not be able to split a statement or a field list. The same masking approach
  fixed at least half a dozen separate defects in this repo; the recurring bug class is a
  keyword or delimiter inside a literal being treated as structure.
- **Recurse into control flow.** Constructs nested inside conditionals and loops were dropped
  entirely, so whole tables vanished from the plan. Whole missing entities outrank wrong
  details — fix this class first.
- **Never dedup by name in the renderer.** Merging is right; skipping is not. A table built
  from three contributions rendered as single-source because a name-based dedup skipped the
  later ones.
- **Preserve source names exactly.** Resolving a qualified name with a file-path regex threw
  away the object and kept the qualifier, so every model pointed at a relation named after
  its schema. Split qualified names with a character scan, not a regex, and keep the raw name
  for the preservation check.
- **Report, don't guess.** Where the source states something the plan cannot represent
  faithfully (a joined pass-through query, an auto-named intermediate), emit a finding rather
  than fabricating a plausible answer. A fabricated join condition is a fabricated grain.

Run: parse the sample files you have. Compare plan entry count against a hand count. Zero
entries with a non-empty payload is the failure mode to watch for — it means the migration
would be attempted against an app the engine read nothing of.

## Step 5 — validator: parameterise, don't fork

With the plan shape preserved, the dispatcher and every source-agnostic pass work unchanged.
What needs attention:

1. **Source-coupled passes** (see `pipeline-anatomy.md` §6). For each one, decide: generalise,
   or make it a documented no-op for `<FMT>`. Prefer a `_SOURCE_RULES`-style table keyed by
   source name, mirroring the existing dialect rule table, over scattered `if source ==`.
2. **Message text.** Any message naming the incumbent source will lie to `<FMT>` users.
   Parameterise it.
3. **New codes** — anything like `<FMT>_FUNCTION_RESIDUE` must be registered in the category
   markers, or it lands in `informational` and drives nothing (trap 4). The classification
   sweep test will fail you for this, which is the good outcome.
4. **Do not make a new finding blocking until repair can be shown to discharge it.** A
   blocking finding that no repair can clear is a deadlock, and it has happened here before.

Run: the classification sweep test, and the validator over your own generated output.

## Step 6 — the coverage harness

Copy `templates/coverage_harness.py` to `evals/<fmt>_coverage.py`. One case per construct
from your Step 1 table: a minimal, syntactically real snippet plus a **signal** — a predicate
over the pipeline's output that is true only if the construct's meaning survived.

Three design points that the incumbent harness learned the hard way:

- **Run the real entry point**, not the parser directly. Reading the parser in isolation
  scored a variable-expansion construct as lost, for input the real pipeline would never have
  seen unresolved.
- **Check every surface, not just the plan.** A construct is handled if the engine
  *represents* it anywhere a downstream consumer can see — plan, IR warnings, or the emitted
  log line. The first version of the incumbent harness read the plan only and scored two
  deliberately-handled constructs as lost. A coverage report that is wrong pessimistically is
  still wrong, and sends work at the wrong problems.
- **UNKNOWN is a status.** Where no crisp signal exists, report UNKNOWN rather than claiming a
  pass. An unverifiable pass turns a coverage report into a marketing document.

Then add `tests/test_<fmt>_constructs_reach_the_plan.py` that imports the harness and asserts
nothing is `LOST` or `CRASH`. Importing it from a test is the mechanism that stops the spec
and the implementation drifting apart — the incumbent does exactly this for both of its
harnesses.

Run: `python evals/<fmt>_coverage.py`. Report the fraction captured. Do not round it up.

## Step 6b — the ground-truth oracle is probably source-specific

The incumbent source hands the engine a measurement of its own reloaded model — rows per
table, distinct values per field — taken by the source system itself. That is a better oracle
than anything re-derived from generated output, and the engine uses it for two things: checking
built tables against real counts, and deriving **key direction** from per-table field
uniqueness (evidence, not inference).

Two facts about it that change your plan:

1. **It is keyed to the incumbent's wire format** and travels **out-of-band** through the
   stored extraction metadata, because the source contract has no slot for it. So a `<FMT>`
   that *does* have an equivalent measurement still cannot supply it through the documented
   contract — that is a contract change, not a config change.
2. **`<FMT>` probably has no equivalent at all.** Say so up front rather than discovering it at
   review.

What actually degrades without it — be precise here, because overclaiming is its own failure:

| Affected | How |
|---|---|
| Key-direction evidence | Falls back to inference; joins whose direction cannot be evidenced are marked unsafe and **dropped from generated SQL**, and metric measures spanning them are refused |
| Row-count / distinct reconciliation | Cannot run; correctly reports "no metadata" rather than passing |
| The expectation-derived schema file | Empty |
| **The migration score** | **Unaffected** |
| **The deploy gate** | **Unaffected** — it blocks on score, issues and adversarial findings only |

That last row is the one to get right. Do not tell a user their `<FMT>` migrations will "score
lower for lack of an oracle" — they will not. What they lose is *verification* and *key
evidence*, which is worse in a quieter way, and worth stating in exactly those terms.

There is one source-agnostic fallback: measure the warehouse itself once the tables exist
(`COUNT(*)`, `COUNT(field)`, `COUNT(DISTINCT field)`). It needs a live target connection and in
the measured snapshot is wired for one platform only — but it is the right place to point a new
source that has no oracle of its own.

## Step 7 — corpus, baseline, tests

- ≥5 cases under the corpus directory the runner can now see, each with an expectation file
  (`templates/expected.json` explains every key).
- At least one case freezing **real generated output** verbatim, pinned at zero errors and
  zero warnings, with a `forbidden_codes` list naming anything that previously fired on it.
  Without this the corpus only ever sees shapes the deterministic renderer produces itself —
  a structural blind spot the incumbent corpus explicitly closed.
- Write the case names into the baseline, or they cannot fail the gate (trap 3).
- Mirror the source-contract test for `<FMT>`.
- Check whether the cross-dialect contract sweep globs for the incumbent's fixture extension;
  if so, widen it, or your cases silently fall out of that sweep.

## Step 8 — expose it, or it is not shipped

The frontend keeps its own source list, independent of anything in the backend, plus a
source→allowed-targets map that gates which destinations appear:

```bash
rg -n "MIGRATION_PATHS|SOURCE_LABELS|DEST_DIALECT" frontend/src
```

Note the honest halfway state the convention already supports: a source whose target list is
empty renders **disabled with a "coming soon" suffix**. If `<FMT>` parses but is not gated yet,
that is the right way to land it — visible, unselectable, not pretending.

Routes follow the house pattern: a `register_<fmt>_routes(app, ...)` function with keyword-only
dependency injection, called from the app module. Every existing pair does this. For a source
you will also need the upload gate opened — both the extension allowlist and any
`endswith` check inside the multi-file branch.

Persistence needs nothing: the extraction tables are JSON-blob shaped with a format tag column
already present, and there is a real versioned migration runner if you do need a column. **Do
not fork the database.** One existing pair ships an entire second database file with its own
re-declared tables and no migration runner, and that is a large part of why it cannot be
measured.

## Step 9 — report

Use the SKILL.md reporting structure. For a source specifically, the two numbers a reviewer
will look for are **construct coverage** (captured / total, with LOST and UNKNOWN named) and
**corpus mean score with the baseline diff**. Give both, and name which constructs you chose
to declare incomplete rather than support.

Then state three things a reviewer cannot infer: which downstream consumers `<FMT>` can feed
and which it cannot (dashboard path, semantic layer, oracle), whether `<FMT>` has a
ground-truth oracle and therefore what is verified versus merely generated, and whether a user
can select it in the UI yet.
