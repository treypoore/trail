"""Pipeline step 6 (``generating_cards``): card generation with the evidence guard.

Phase 2 seam: a no-op that only lets the status pass through ``generating_cards``. Phase 4
plugs card generation (AI_SPEC §5) in here.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from trail.pipeline.run import PipelineContext


async def run_cards(ctx: PipelineContext) -> None:
    return None
