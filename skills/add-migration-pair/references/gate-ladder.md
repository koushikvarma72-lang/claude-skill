# The gate ladder

A pair is finished when these pass and the report says which rungs were **measured** and which
were **shape-checked only**. Run them bottom-up: the cheap deterministic ones first, so you are
not paying for AI calls to discover a parse bug.

Commands assume the repo root. Re-derive the exact script names from `ls evals/` — this table is
a snapshot.

| Rung | Command | Pass condition | Notes |
|---|---|---|---|
| Unit suite | `python -m pytest tests/ -x -q` | green | ~130 files; the property-named ones are invariants, not features |
| Classification completeness | `python -m pytest tests/test_every_validator_code_is_classified.py -q` | no code falls through to `informational`; anti-vacuity guards satisfied | fails you for trap 4 — that is the good outcome |
| Golden corpus + regression | `python evals/run_evals.py` | exit 0 (`gate.ok` **and** zero failing cases) | `--update` rewrites the baseline; `--json` for machine output; `--dialect <target>` for a non-default target |
| Corpus mean | `python -m pytest tests/test_evaluation_framework.py -q` | mean score at the pinned value, zero failures | also enforces a minimum case count |
| Source construct coverage | `python evals/<fmt>_coverage.py` | zero `LOST`, zero `CRASH`; `UNKNOWN` named individually | new source only |
| … drift lock | `python -m pytest tests/test_<fmt>_constructs_reach_the_plan.py -q` | green | the test imports the harness so spec and impl can't diverge |
| Destination distinctness | `python evals/dialect_coverage.py` | nothing `unknown`, nothing `identical` | new destination only; direct guard against the silent-fallback trap |
| … no accidental inheritance | the base-class comparison test for your dialect | every declared operation overridden | an inherited method reads as unconsidered |
| Executability | `python evals/compile_gate.py` | exit 0 = every model resolved; exit 1 = something didn't; **exit 2 = could not run, never a pass** | real analyzer for one family today; other targets are shape-only and must say so |
| Contract ↔ validator agreement | the fixture × dialect sweep test | no contract line written in a dialect its own rules reject | add your dialect/source to its loop |
| Repair convergence | the repair-deadlock / candidate-retention tests | blocking findings jointly satisfiable; withheld findings non-blocking; a better candidate is never discarded | |
| Reconciliation | the reconciliation tests + a live run if a warehouse is reachable | row counts exact, aggregates within tolerance; **missing measurements report `unverified`, never pass** | quoting must come from the dialect strategy. **Not a blocking gate** — see below |
| Input/output safety | the extraction-security and guardrail tests | secrets scrubbed on every prompt path; zero output-leak findings for values absent from the source | run this early if `<FMT>` can carry credentials |

## What the ladder does NOT cover

Read this before writing "all gates green" anywhere.

**The deploy gate decides what "gated" means, and it is narrower than this table.** Check it
yourself rather than assuming:

```bash
rg -n "def evaluate_gate|THRESHOLD" backend/deploy_gate.py
```

In the measured snapshot it blocks on the migration **score**, the **issue** list and
**adversarial** findings. Everything else in this document is a check you can run, not a barrier
that stops a bad artifact shipping.

Concretely unguarded, however many tests they carry:

- **Dashboards.** No entry in `evals/`, no entry in the deploy gate. What exists is a counted
  coverage summary (`mapped` / `skipped` / `non_chart` / …) and a large fidelity test suite whose
  docstring is the de-facto spec. Both are legitimate evidence — report them *as* that, not as a
  gate result.
- **The semantic / metric layer.** Emitted by a module with no production caller in the measured
  snapshot. Check before you rely on it.
- **Project scaffolding.** Produced by download and runner routes, outside the convert flow.
- **The reconciliation oracle.** It returns "no metadata" as a null result and **nothing
  consumes it** — and the expectation builder that reads it has no production caller outside one
  platform's route module. So a missing oracle does **not** move the score and does **not** block
  the gate. It costs you verification and key-direction evidence, which is a real cost, but
  stating it as "the score will be lower" is wrong and a reviewer will catch it.

The rule this implies: **report per artifact family, with the evidence that family actually
has.** A single green summary spanning families the gates never looked at is the same
silent-green shape this whole skill is about.

## What "measured" means here

The distinction is a house rule, not pedantry. In the measured snapshot:

- Databricks output is **executed** against a real Spark analyzer by the compile gate.
- Fabric output is **shape-checked** — every expression is written from documented surface area
  and none is verified by execution, because no endpoint is reachable from the build environment.
  The strategy's own docstring says so, and the coverage harness draws the same line rather than
  glossing it.

Report your pair the same way. "All gates green" without this split does not distinguish a real
target from a relabelled default.

## Is the gate you are relying on reachable?

Before trusting any existing check, confirm the code path it lives on actually runs. Two live
examples from this repo, both found by audit rather than by failure:

- **A guard in dead code.** Roughly half of one module is commented out or unreachable, and the
  **only** copies of the prompt-injection guard and the output-leakage guard live in that
  section — with two passing tests exercising them. The tests are green, the guards are green,
  and neither protects production traffic.
- **An AI validation step whose failure path returns pass.** A validation agent returns
  `{"verdict": "pass"}` on an empty response, an unparseable response, or an exception. So a
  provider outage validates every artifact silently. Any AI-assisted check you add must
  degrade to **UNKNOWN**, never to pass — the same rule the compile gate follows with its
  "could not run" exit code.

```bash
# Is the guard you are counting on called from a live path?
rg -n "scan_output_leakage|scrub_secrets" --type py | rg -v "^tests/"
# Do any validators return a pass verdict from an except/empty branch?
rg -n "verdict.*pass|'passed': True|\"ok\": True" -B 4 --type py | rg -i "except|not .*response|if not"
```

## Anti-vacuity

Several gates guard against becoming trivially true, and a new pair can break them without
noticing:

- The code sweep asserts a **minimum number of discovered codes**, on the reasoning that if
  discovery stops seeing the validator, every other assertion in that file is vacuous.
- The corpus gate asserts a **minimum number of cases**, because a runner that silently skips
  malformed case directories would otherwise report green over nothing (trap 2).
- The coverage harness reports `UNKNOWN` rather than passing when it has no crisp signal.

If you add a gate for your pair, give it the same property: make it possible for the gate to say
"I did not check this."

## Deliberately bounded coverage

If you cap anything — top-N processing, no retry, sampling, a construct declared out of scope —
**log what was dropped**. Silent truncation reads as "covered everything". Naming a gap is worth
more than a clean summary that hides it, because the next person can act on a named gap.
