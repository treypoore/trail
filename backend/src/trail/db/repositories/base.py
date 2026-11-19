"""Repository base.

Rule (SECURITY §2): every public method on a repository takes ``user_id`` and filters by it.
There is no "get by id" without ``user_id``. Repositories never commit; services own the
transaction boundary.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession


class UserScopedRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
