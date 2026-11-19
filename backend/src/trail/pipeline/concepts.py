"""Pipeline step 5 (``mapping``): concept extraction and canonicalization.

Phase 2 seam: a no-op that only lets the status pass through ``mapping``. Phase 3 plugs the
concept extraction (AI_SPEC §4) in here.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from trail.pipeline.run import PipelineContext


async def run_mapping(ctx: PipelineContext) -> None:
    return None
