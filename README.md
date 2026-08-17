# claude-skill

Shared Claude skills for the `qvf_decoder` migration engine.

## Skills in this repo

### `add-migration-pair`

End-to-end playbook for extending the migration engine with a **new source format** (a BI
file, ETL scripts, a metadata API) or a **new destination platform** (a warehouse dialect,
dbt, a semantic model, a BI tool) — reconstructing the whole flow the way the canonical
Qlik→Databricks path does it: decode, route payloads, parse to plan, build IR, render for
target, validate, repair, score, gate.

It is a *discovery-first* skill. It does not hardcode line numbers into instructions to be
followed blindly; Phase 0 re-derives the seam map against the checkout as it stands, and the
reference docs say plainly that where the repo disagrees with them, the repo wins.

**Contents**

| Path | What it is |
|---|---|
| `SKILL.md` | Router — the six stages, the dialect-vs-platform axis, the five artifact families, Phase 0 discovery, the five silent-green traps, Phase A seam wiring, Phase B routes, Phase C gates |
| `scripts/discover_seams.sh` | Phase 0 in one command — 14 sections, each labelled with what an *empty* result means, because most findings here are absences |
| `references/pipeline-anatomy.md` | Where the seams actually are, with re-derivation commands for every claim |
| `references/add-source.md` | Adding a source format, step by step, with the hazard at each step |
| `references/add-destination.md` | Adding a destination — dialect vs platform, SQL vs non-SQL, the families beyond model bodies, and the exposure layer |
| `references/gate-ladder.md` | The gates a new pair must re-earn, **and what they do not cover** |
| `references/counter-examples.md` | The two forks already in the repo, and why neither can be measured |
| `templates/` | Source adapter, dialect subclass, corpus expectation file, coverage harness, PR checklist |

**Two distinctions the skill leads with**, because getting either wrong is how a pair ends up
half-built:

- **A dialect is not a platform.** Snowflake is registered, strategy-backed and covered by the
  distinctness harness — and has no deploy route, no execution path and no dashboard emitter
  anywhere in the repo. Databricks has all three plus OAuth, scaffolding and a metric layer.
  "Add a destination" with no axis named is not a scoped task.
- **There are five artifact families and only one is on the main convert request.** Model bodies
  are; project scaffolding, the semantic layer, dashboards and reconciliation reports are not.
  So "all gates green" is a statement about model bodies only — the dashboard path is absent from
  both `evals/` and the deploy gate, however many unit tests it carries.

**Why it exists.** The engine has one finished pair (Qlik QVF → Databricks/dbt) and two forks.
Both extension points — the source contract and the dialect registry — exist on paper, and
neither is the seam a request actually flows through. Adding a pair before wiring the seam is
not a shortcut; it is how the forks were created. The skill's job is to stop a third one.

**Validation.** Two rounds, both with and without the skill, graded against assertions written
before the runs finished.

*Round 1* — add a Tableau source, add a BigQuery target, audit the Cognos fork:
**21/21 with the skill vs 15/21 without**, at ~14% fewer tokens.

*Round 2*, written specifically to attack the blind spots round 1 shared with the skill — scope
Power BI as a real destination, and explain why Fabric is unselectable: **15/15 vs 12/15**, at
~12% *more* tokens and ~33% more wall-clock. The skill now buys correctness with effort rather
than for free, which is the honest read.

The strongest single result is not the pass rate. On the Power BI task the two configurations
gave **opposite advice**: the unskilled run listed the byte-unstable, template-copying Power BI
emitter under "existing emitters — reuse these", while the skilled run listed the same file under
"do not extend: byte-unstable by construction". Following the unskilled advice makes a golden
corpus impossible for that pair, because two runs over identical input never produce identical
bytes.

Where the skill does **not** help: when the fact is discoverable by reading one module, a capable
engineer finds it anyway. The round-2 Fabric task scored 7/7 both ways — its prompt names the
dropdown, which makes the frontend the first place anyone looks. It is kept as a regression guard,
not as evidence. The skill earns its keep on facts that are *absences* — a gate nobody wrote, a
list nobody derived, a family nobody measured.

---

## Installing

Four routes, for different audiences. Pick by who needs it.

### 1. Per-repo, for engineers in the checkout

Copy the skill into the target repo so it versions alongside the code it describes:

```bash
mkdir -p /path/to/qvf_decoder/.claude/skills
cp -r skills/add-migration-pair /path/to/qvf_decoder/.claude/skills/
```

Anyone who starts Claude Code, or a Cowork task, in that checkout gets it automatically.
Project skills also load from `.claude/skills/` in every parent directory up to the repo root,
and edits are picked up live without a restart.

Precedence, if a name collides: **enterprise overrides personal, personal overrides project.**

### 2. Org-wide (admin, Team/Enterprise)

Organization settings → **Skills** → Organization skills → **+ Add** → select
`dist/add-migration-pair.zip`. It is provisioned to every user in the organization
immediately.

### 3. Share to named colleagues or a group

Customize → **Skills** → **+ Create skill** → **Upload a skill**, using
`dist/add-migration-pair.zip`, then share with specific people, a group, or the whole org.

Two things to know first: **sharing is off by default** — an org owner has to enable the
toggles (peer-to-peer, group and org-wide are three separate switches, with group and
org-wide off by default) — and recipients can enable and use a shared skill but cannot edit
it. Free, Pro and Max accounts cannot share; custom skills stay private to the account.

### 4. Personal, for all your own sessions

```bash
cp -r skills/add-migration-pair ~/.claude/skills/
```

Or save `dist/add-migration-pair.skill` from a Claude conversation using the **Save skill**
button on the file card, which installs it to your account.

---

## Working on the skill itself

`.claude/skills/add-migration-pair` in this repo is a **symlink** to `skills/add-migration-pair`.
Claude Code follows symlinks in a skills directory, so opening Claude Code *here* loads the
skill you are editing — you can invoke it and see the effect of a change immediately.

Re-package after editing:

```bash
zip -r dist/add-migration-pair.zip add-migration-pair -x '*.DS_Store' \
  # run from a staging dir where the folder is named add-migration-pair
```

The uploaders require a `.zip` whose archive contains the skill **folder** with `SKILL.md`
inside it. `dist/*.skill` is the same archive under the extension Claude conversations use for
the savable file card.

Two constraints the packagers enforce, both of which will reject an otherwise-valid skill:

- the frontmatter `description` must be **≤ 1024 characters**
- the frontmatter is YAML, so a bare `: ` inside an unquoted `description` breaks parsing —
  use an em dash instead of a colon

## Using it

Start with the discovery script — it replaces the fourteen greps that Phase 0 would otherwise
have every engineer retype, and each section says what an empty result means:

```bash
bash skills/add-migration-pair/scripts/discover_seams.sh /path/to/qvf_decoder > seam-map.txt
```

Then read `references/pipeline-anatomy.md`, which explains what the results mean and which are
traps, and take the route in `SKILL.md` that matches the work.

## Keeping the skill honest

The skill's reference docs describe a specific checkout. When the engine changes, the parts
most likely to go stale are the registry contents, the validator pass list, and the corpus
fixture convention. Each reference section ships the `rg` command that re-derives its claim,
so a drift check is a few minutes rather than a re-read — and the skill instructs whoever uses
it to trust the repo over the document and report the difference.
