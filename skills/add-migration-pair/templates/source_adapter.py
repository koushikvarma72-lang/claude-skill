"""
<fmt>_source.py — TEMPLATE
==========================
Copy to ``backend/sources/<fmt>_source.py`` and replace every ``<FMT>`` / ``<fmt>``.

Produces the engine's source contract from a ``<FMT>`` input, so the IR / generation /
validation layers consume it unchanged and the engine never forks on where the model
came from.

BEFORE YOU START, read the real contract:

    rg -n "class MigrationSource" -A 30 backend/sources/contract.py

The fields below are from one snapshot. If the contract has grown a field, fill it or
say why you are leaving it empty — an unset field that a consumer reads is a silent
default, which is exactly the failure class this skill is about.

TWO FACTORIES, ON PURPOSE
    from_extracted(...)  — wrap a payload a route already holds, so adoption is free
                           and costs no re-extraction
    load(...)            — extract from a path

Keeping both is what let the QVF adapter be introduced without touching the upload
route's behaviour. If a live-API variant of <FMT> is plausible later, add it as a third
sibling factory here rather than as a copy of this module.
"""

from __future__ import annotations

import os
import tempfile
from typing import Dict, Optional

from backend.extraction.<fmt>_runtime import extract_<fmt>
from backend.sources.contract import MigrationSource


class <FMT>Source:
    """Builds a MigrationSource from a <FMT> input."""

    # Provenance tag. Diagnostics only, but a wrong value makes every downstream log
    # misleading, so set it honestly rather than copying the incumbent's.
    SOURCE_KIND = '<fmt>'

    @staticmethod
    def from_extracted(
        extracted: dict,
        source_name: str = '',
        profiles_by_table: Optional[Dict[str, list]] = None,
    ) -> MigrationSource:
        """Wrap an already-extracted payload — no re-extraction."""
        payload = extracted or {}

        # ── THE DECISION YOU MUST MAKE EXPLICITLY ────────────────────────────────
        # The contract's ``script`` field is documented as the incumbent source's
        # script text. Three honest options (see references/pipeline-anatomy.md §3):
        #
        #   (a) transpile <FMT> into that script shape        -> set script=...
        #   (b) supply a pre-resolved model instead           -> set resolved_model=...
        #   (c) emit the plan directly from your own parser   -> neither; wire your
        #       parser in as a second plan producer and amend the contract docstring
        #
        # Pick one, and record which in the PR. Do NOT populate ``script`` with
        # something that is not that script shape — every consumer downstream parses
        # it as such, and it will "work" while meaning something else.
        return MigrationSource(
            script=payload.get('script') or '',
            profiles_by_table=profiles_by_table,
            resolved_model=payload.get('model') or None,
            source_kind=<FMT>Source.SOURCE_KIND,
            source_name=source_name,
        )

    @staticmethod
    def load(
        path: str,
        extract_dir: Optional[str] = None,
        profiles_by_table: Optional[Dict[str, list]] = None,
    ) -> MigrationSource:
        """Extract the <FMT> file at ``path`` and return its MigrationSource.

        Mirror the route's extraction step exactly, so the plan derived downstream is
        identical whether the route or this adapter did the extracting. A divergence
        here produces two different migrations for one input and is very hard to see.
        """
        own_temp = None
        if extract_dir is None:
            own_temp = tempfile.mkdtemp(prefix='<fmt>_source_')
            extract_dir = own_temp
        try:
            data = extract_<fmt>(path, extract_dir)
        finally:
            if own_temp is not None:
                import shutil

                shutil.rmtree(own_temp, ignore_errors=True)

        return <FMT>Source.from_extracted(
            data,
            source_name=os.path.basename(path),
            profiles_by_table=profiles_by_table,
        )


# ── WIRING (the part that decides extension vs. fork) ────────────────────────────
#
# Register this adapter in ONE lookup that the upload route consults, e.g.
#
#     SOURCE_ADAPTERS = {'qvf': QvfSource, '<fmt>': <FMT>Source}
#
# and resolve by declared or sniffed type. What you are replacing is an extension
# `if/elif` chain whose ``else`` branch means "assume the incumbent format" — which is
# why posting a <FMT> file today feeds it to the QVF extractor and reports success.
#
# Also fix, in the same change:
#   * the dead extension allowlist (defined, never referenced — someone will edit it
#     and observe no effect)
#   * the hardcoded source-type literal persisted on the uploaded-files row
#
# ACCEPTANCE for this step: the incumbent golden corpus does not move. The corpus is
# your only regression net for a refactor of shared code; if it shifts, stop and find
# out why before adding anything.
