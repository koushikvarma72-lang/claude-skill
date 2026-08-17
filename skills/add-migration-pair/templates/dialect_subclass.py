"""
<TARGET>Dialect — TEMPLATE
==========================
Paste into ``backend/migration/dialect_strategy.py`` (keep it in that module; the
registry and the strategies belong together) and replace every ``<TARGET>``.

FIRST, re-derive the real operation surface — the base class may have grown methods
since this template was written, and an operation you don't override is an operation
you didn't consider:

    rg -n "class SqlDialect" -A 80 backend/migration/dialect_strategy.py
    rg -n "_DIALECTS|DEFAULT_DIALECT|def get_dialect" backend/migration/dialect_strategy.py

WHY OVERRIDING EVERYTHING MATTERS
    The resolver never raises. An unregistered name returns the DEFAULT strategy with
    only a log warning, so the engine emits the incumbent warehouse's SQL under your
    target's label and nothing downstream can tell. That shipped once here: seven of
    nine operations produced the wrong warehouse's SQL under a Fabric label, and the
    caller had no way to find out.

    An INHERITED method has the same shape one level down — it reads as "the default
    answer is correct for this target" whether or not anyone checked. There is a test
    that compares your unbound methods against the base class for exactly this. So
    override every operation, even where you agree with the default.
"""


class <TARGET>Dialect(SqlDialect):
    """<TARGET> — <one line on the family: T-SQL / Spark / ANSI-ish / etc.>

    VERIFICATION STATUS, stated plainly:
      * executed against a real engine:  <list operations, or "none">
      * written from documented surface, shape-checked only:  <list operations>

    State this honestly. The house rule is that a target checked only by string
    comparison is never described as passing — the compile gate executes one family and
    the coverage harness draws the same line rather than glossing it. A docstring that
    overclaims here is worse than one that admits the gap, because the gap is then
    invisible to everyone downstream.

    Divergences from the default worth calling out for <TARGET>:
      * <identifier quoting — get this right first; two validator behaviours read the
        quoting fact from this class rather than restating it>
      * <date-format token style — engine-native vs Java-style patterns look alike and
        parse differently>
      * <cast spelling, and whether a bare string type has a default length that
        TRUNCATES silently>
      * <functions that don't exist here, or exist with different argument semantics>

    Where two spellings exist, prefer the older, more widely supported one: vendor docs
    tend to list what is unsupported without confirming what is supported, so a
    construct that has worked for a decade is the smaller bet.
    """

    name = '<target>'          # must be unique; a test asserts it
    string_type = '<STRING>'   # include a length if a bare type truncates here
    number_type = '<NUMBER>'
    yyyymm_format = '<token>'  # engine-native vs Java-style — verify, don't assume

    # ── Identifiers ──────────────────────────────────────────────────────────────
    def quote_identifier(self, name: str) -> str:
        # Escape the closing delimiter per this engine's rule, THEN wrap.
        raise NotImplementedError

    # ── Casts ────────────────────────────────────────────────────────────────────
    def cast(self, expr: str, type_: str) -> str:
        raise NotImplementedError

    def try_cast(self, expr: str, type_: str) -> str:
        """Best-effort cast yielding NULL rather than erroring. If this engine has no
        such construct, emit the widely-supported equivalent and say so here."""
        raise NotImplementedError

    def typed_null(self, type_: str) -> str:
        raise NotImplementedError

    # ── Dates ────────────────────────────────────────────────────────────────────
    def yyyymm_to_date(self, expr: str) -> str:
        """Parse a YYYYMM integer/string column into a DATE."""
        raise NotImplementedError

    def add_months(self, date_expr: str, n) -> str:
        raise NotImplementedError

    def date_trunc_month(self, expr: str) -> str:
        raise NotImplementedError

    def month_abbrev(self, expr: str) -> str:
        """Abbreviated month name. Two traps live here, both measured before:
        one engine's formatter takes NUMBERS not dates (so the obvious call fails on a
        date), and another's name function follows the SERVER's language setting — which
        makes the same query return different strings in different regions, and a
        migration cannot be reproducible on top of that. Pin the culture explicitly if
        this engine has that behaviour."""
        raise NotImplementedError

    def date_to_yyyymm_string(self, expr: str) -> str:
        """Inverse of yyyymm_to_date."""
        raise NotImplementedError


# ── REGISTRATION ─────────────────────────────────────────────────────────────────
#
# _<TARGET> = <TARGET>Dialect()
#
# _DIALECTS.update({
#     '<target>': _<TARGET>,
#     # every alias a user might type — this is how one strategy serves several names
#     '<alias1>': _<TARGET>,
#     '<alias2>': _<TARGET>,
# })
#
# ── THEN, AND THIS IS NOT OPTIONAL ───────────────────────────────────────────────
#
# 1. Add '<target>' to the dialect-coverage harness target list with per-operation
#    "must differ" expectations, and confirm the harness reports nothing `unknown` and
#    nothing `identical`. Registration without this proves nothing.
# 2. Add a validator rule-table entry for '<target>'. A missing key means ZERO dialect
#    checks — one registered dialect has an empty list today, which is the live example.
# 3. Register your DIALECT_<TARGET>_* code prefix in the issue-category markers, or
#    every finding for your target is `informational` and drives no repair.
# 4. Add '<target>' to the contract-vs-validator sweep and to the suggestion-writability
#    test, so the prompt cannot tell the model to write something your own rules reject.
