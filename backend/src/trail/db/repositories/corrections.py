"""``app.corrections``: an audit log of user edits (CLAUDE rule 5)."""

from __future__ import annotations

import uuid
from typing import Any

from trail.db.models import Correction
from trail.db.repositories.base import UserScopedRepository


class CorrectionRepository(UserScopedRepository):
    async def log(
        self,
        user_id: uuid.UUID,
        entity_type: str,
        entity_id: uuid.UUID,
        action: str,
        before: Any | None,
        after: Any | None,
    ) -> Correction:
        row = Correction(
            user_id=user_id,
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            before=before,
            after=after,
        )
        self.session.add(row)
        await self.session.flush()
        return row
