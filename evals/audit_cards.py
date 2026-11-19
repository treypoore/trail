"""Audit stored cards: every card must carry a ``chunk_id`` and an ``evidence_quote`` that appears
verbatim (after whitespace normalization) in that chunk (CLAUDE.md rule 4, AC4.1).

Two independent checks per card: a SQL check (whitespace-collapsed, case-insensitive substring in
Postgres) and the Python guard ``trail.ai.guards.quote_in_chunk`` (also unifies curly quotes and
dashes). A card passes only when the Python check passes; the SQL check is reported separately so
a disagreement is visible.

    cd backend && PYTHONPATH=src uv run --no-sync python ../evals/audit_cards.py --user-id <uuid>
    cd backend && PYTHONPATH=src uv run --no-sync python ../evals/audit_cards.py --all
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import uuid
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from trail.ai.guards import quote_in_chunk
from trail.config import get_settings
from trail.db.models import Card, CardStatus, Chunk
from trail.db.session import create_engine, create_session_factory

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


@dataclass(slots=True)
class AuditResult:
    total: int = 0
    passed: int = 0
    sql_passed: int = 0
    failures: list[dict[str, str]] = field(default_factory=list)  # card_id, reason

    @property
    def failed(self) -> int:
        return self.total - self.passed


def _collapse(expr):  # type: ignore[no-untyped-def]
    return func.lower(func.regexp_replace(expr, r"\s+", " ", "g"))


async def audit_cards(
    session: AsyncSession, user_id: uuid.UUID | None = None, *, source_id: uuid.UUID | None = None
) -> AuditResult:
    """Re-check every non-deleted card of ``user_id`` (all users when ``None``)."""
    sql_ok = (
        func.strpos(_collapse(Chunk.text), _collapse(func.btrim(Card.evidence_quote))) > 0
    ).label("sql_ok")
    stmt = (
        select(Card.id, Card.chunk_id, Card.evidence_quote, Chunk.text, sql_ok)
        .outerjoin(Chunk, Chunk.id == Card.chunk_id)
        .where(Card.status != CardStatus.DELETED)
    )
    if user_id is not None:
        stmt = stmt.where(Card.user_id == user_id)
    if source_id is not None:
        stmt = stmt.where(Card.source_id == source_id)
    result = AuditResult()
    for card_id, chunk_id, quote, chunk_text, sql_flag in await session.execute(stmt):
        result.total += 1
        result.sql_passed += int(bool(sql_flag))
        if chunk_id is None or chunk_text is None:
            result.failures.append({"card_id": str(card_id), "reason": "no_chunk"})
        elif not (quote or "").strip():
            result.failures.append({"card_id": str(card_id), "reason": "empty_quote"})
        elif not quote_in_chunk(quote, chunk_text):
            result.failures.append({"card_id": str(card_id), "reason": "quote_not_in_chunk"})
        else:
            result.passed += 1
    return result


def format_result(result: AuditResult) -> str:
    lines = [
        f"cards audited: {result.total}",
        f"  pass (python quote_in_chunk): {result.passed}",
        f"  pass (sql strpos check):      {result.sql_passed}",
        f"  FAIL: {result.failed}",
    ]
    lines += [f"    {f['card_id']}: {f['reason']}" for f in result.failures]
    return "\n".join(lines)


async def _main(args: argparse.Namespace) -> int:
    settings = get_settings()
    url = args.database_url or settings.database_url
    if make_url(url).host not in LOCAL_HOSTS:
        sys.exit("refusing to audit a non-local database")
    engine = create_engine(settings, url)
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            result = await audit_cards(session, None if args.all else args.user_id)
    finally:
        await engine.dispose()
    print(format_result(result))
    return 1 if result.failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--user-id", type=uuid.UUID)
    group.add_argument("--all", action="store_true", help="audit every user's cards")
    parser.add_argument("--database-url")
    return asyncio.run(_main(parser.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
