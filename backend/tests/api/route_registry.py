"""Registry of every ``/api/v1`` route, for the two-user isolation tests (SECURITY §2).

Every route must be classified here; ``test_isolation.py`` fails when one is missing.

- ``ID_ROUTES``: routes with a path parameter. Each entry seeds a resource owned by user A and
  returns the path params; user B must get **404** (not 403) on it.
- ``SELF_ROUTES``: routes without path params that act on the caller only (``/me`` ...).
  Their isolation is asserted by dedicated tests in ``test_isolation.py``.
- ``LIST_ROUTES``: collection endpoints; B's listing must never contain A's items (later phases).

Later phases extend these lists when they add routes.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

# seed(session, owner_user_id) -> path params for a resource owned by that user
Seeder = Callable[[AsyncSession, uuid.UUID], Awaitable[dict[str, str]]]


@dataclass(frozen=True)
class IdRoute:
    method: str
    path: str  # FastAPI path template, e.g. "/api/v1/sources/{source_id}"
    seed: Seeder
    json: dict[str, Any] | None = None
    headers: dict[str, str] = field(default_factory=dict)

    @property
    def key(self) -> tuple[str, str]:
        return (self.method, self.path)


@dataclass(frozen=True)
class ListRoute:
    method: str
    path: str
    seed: Seeder  # returns {"id": <A's item id>}
    items_key: str = "items"

    @property
    def key(self) -> tuple[str, str]:
        return (self.method, self.path)


ID_ROUTES: list[IdRoute] = []

LIST_ROUTES: list[ListRoute] = []

SELF_ROUTES: set[tuple[str, str]] = {
    ("GET", "/api/v1/me"),
    ("PATCH", "/api/v1/me"),
    ("GET", "/api/v1/me/export"),
    ("DELETE", "/api/v1/me"),
}

# Routes that need no auth at all. Must stay tiny.
PUBLIC_ROUTES: set[tuple[str, str]] = {("GET", "/healthz")}
