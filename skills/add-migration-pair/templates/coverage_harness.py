"""
<fmt>_coverage.py — TEMPLATE
============================
Copy to ``evals/<fmt>_coverage.py``.

THE QUESTION THIS ANSWERS
    Not "does the engine score well on the apps we have" — that is a property of those
    apps. This asks the universal question: for each construct in the <FMT> language,
    does the engine's PLAN represent its semantics AT ALL?

    Everything downstream reads the plan. A construct the plan cannot see is a construct
    the migration cannot be faithful to, no matter how good the generator is. The
    incumbent harness exists because ~60 rounds of evidence came from one estate, and a
    second real app then turned out to be unreadable for a reason no amount of work on
    the first would have surfaced.

    Read the incumbent before writing yours; it encodes several hard-won decisions:
        rg -n "class Evidence" -A 30 evals/language_coverage.py

THREE DESIGN RULES, each learned by getting it wrong
  1. RUN THE REAL ENTRY POINT. Calling the parser directly skips preprocessing the real
     pipeline does, and scores constructs as lost for input the pipeline would never have
     seen in that state.
  2. CHECK EVERY SURFACE. A construct is handled if the engine REPRESENTS it anywhere a
     downstream consumer can see — the plan, the IR's warnings, the emitted log line, the
     contract. The first version of the incumbent read the plan only and scored two
     deliberately-handled constructs as LOST. A coverage report that is wrong in the
     pessimistic direction is still wrong, and sends work at the wrong problems.
  3. UNKNOWN IS A STATUS. Where no crisp signal exists, report UNKNOWN rather than
     claiming a pass. An unverifiable pass turns a coverage report into a marketing
     document.
"""

from __future__ import annotations

import logging

# Import the REAL pipeline entry points, not the low-level parser.
# from backend.sources.<fmt>_source import <FMT>Source
# from backend.migration.ir import build_migration_ir
# from backend.migration.sql_generation import extract_sql_generation_plan

UNKNOWN = 'UNKNOWN'


class Evidence:
    """Everything the engine said about one input, not just its plan.

    Deliberate, documented handling is still handling: a construct the engine refuses
    with an explicit warning is represented, and scoring it LOST would misdirect work.
    So a signal may consult any of these surfaces.
    """

    def __init__(self, source_text: str):
        self.source = source_text
        self.logs: list[str] = []
        self.plan: list = []
        self.ir = None
        self.crashed: Exception | None = None

        handler = _ListHandler(self.logs)
        root = logging.getLogger()
        root.addHandler(handler)
        try:
            # Mirror the production path exactly, including any preprocessing step.
            # migration_source = <FMT>Source.from_extracted({'script': source_text})
            # self.plan = extract_sql_generation_plan(migration_source.script)
            # self.ir = build_migration_ir(self.plan, migration_source.script)
            raise NotImplementedError('wire the real pipeline entry points')
        except NotImplementedError:
            raise
        except Exception as exc:  # noqa: BLE001 - a crash is a reportable status
            self.crashed = exc
        finally:
            root.removeHandler(handler)

    # Convenience predicates for signals to use.
    def table(self, name: str):
        return next((t for t in self.plan if (t.get('table') or '') == name), None)

    def warned(self, needle: str) -> bool:
        warnings = list(getattr(self.ir, 'warnings', []) or [])
        return any(needle.lower() in str(w).lower() for w in warnings)

    def logged(self, needle: str) -> bool:
        return any(needle.lower() in line.lower() for line in self.logs)


class _ListHandler(logging.Handler):
    def __init__(self, sink: list):
        super().__init__()
        self.sink = sink

    def emit(self, record):
        self.sink.append(record.getMessage())


# ── CASES ────────────────────────────────────────────────────────────────────────
#
# One entry per construct from your Step 1 capability inventory. Scripts must be
# MINIMAL and SYNTACTICALLY REAL — a fake snippet proves nothing about the real parser.
#
# A signal returns True (captured), False (lost), or UNKNOWN.

CASES = (
    (
        '<construct_name>',
        '''<minimal real <FMT> snippet>''',
        lambda ev: bool(ev.table('ExpectedTable')),
        '<category: load | transform | combine | model | control | semantics | security>',
    ),
    (
        '<construct_the_engine_refuses_deliberately>',
        '''<minimal real <FMT> snippet>''',
        # Represented as an explicit incompleteness marker, not as a plan entry — which
        # is correct handling, so it counts as captured.
        lambda ev: ev.warned('incomplete') or ev.logged('<fmt>_unsupported'),
        'control',
    ),
    (
        '<construct_with_no_crisp_signal>',
        '''<minimal real <FMT> snippet>''',
        lambda ev: UNKNOWN,
        'semantics',
    ),
)


def run() -> list:
    """Return rows of (category, name, status, detail). Worst status first when printed.

    Statuses, ordered worst-first: CRASH, LOST, UNKNOWN, CAPTURED.
    """
    rows = []
    for name, script, signal, category in CASES:
        try:
            ev = Evidence(script)
        except NotImplementedError:
            raise
        if ev.crashed is not None:
            rows.append((category, name, 'CRASH', repr(ev.crashed)))
            continue
        try:
            verdict = signal(ev)
        except Exception as exc:  # noqa: BLE001 - a signal that raises is not a pass
            rows.append((category, name, 'CRASH', f'signal raised: {exc!r}'))
            continue
        if verdict is UNKNOWN:
            rows.append((category, name, UNKNOWN, 'no crisp signal — not claimed as pass'))
        else:
            rows.append((category, name, 'CAPTURED' if verdict else 'LOST', ''))
    return rows


if __name__ == '__main__':
    order = {'CRASH': 0, 'LOST': 1, UNKNOWN: 2, 'CAPTURED': 3}
    rows = sorted(run(), key=lambda r: (order.get(r[2], 9), r[0], r[1]))
    for category, name, status, detail in rows:
        print(f'{status:9} {category:10} {name}' + (f'  — {detail}' if detail else ''))
    captured = sum(1 for r in rows if r[2] == 'CAPTURED')
    pct = (100.0 * captured / len(rows)) if rows else 0.0
    # Do not round this up. The number's only value is that it is honest.
    print(f'\ncoverage: {captured}/{len(rows)} = {pct:.1f}%')


# ── THE DRIFT LOCK ───────────────────────────────────────────────────────────────
#
# Add tests/test_<fmt>_constructs_reach_the_plan.py:
#
#     def test_every_tested_construct_is_represented(self):
#         """The harness is the specification these fixes were written against; running
#         it here stops the two drifting apart."""
#         import evals.<fmt>_coverage as coverage
#         bad = [(n, s) for _, n, s, _ in coverage.run() if s in ('LOST', 'CRASH')]
#         self.assertEqual([], bad)
#
# Importing the harness from a test is what makes it a specification rather than a
# report. The incumbent does this for both of its harnesses, for that reason.
