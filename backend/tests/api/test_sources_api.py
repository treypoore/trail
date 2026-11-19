"""``/api/v1/sources`` API tests (ARCHITECTURE §5), including the two-user cases that the
registry-driven tests in test_isolation.py do not cover (B's writes leave A's data untouched)."""

from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from trail.db.models import (
    Chunk,
    Concept,
    ConceptMention,
    ConceptStatus,
    Job,
    JobStatus,
    Source,
    SourceStatus,
    UsageDaily,
)

from ..conftest import TestUser

URL = "/api/v1/sources"
NOTE = "Spaced repetition beats cramming because forgetting is exponential. " * 5


async def _post(client: httpx.AsyncClient, user: TestUser, **body: Any) -> httpx.Response:
    return await client.post(URL, headers=user.headers, json=body)


async def _source_with_status(
    session: AsyncSession, user: TestUser, status: SourceStatus, text: str = NOTE
) -> uuid.UUID:
    source = Source(user_id=user.id, kind="text_note", title="Mine", raw_text=text, status=status)
    session.add(source)
    await session.flush()
    return source.id


async def _jobs(session: AsyncSession, user: TestUser) -> list[Job]:
    rows = await session.execute(
        select(Job).where(Job.user_id == user.id).execution_options(populate_existing=True)
    )
    return list(rows.scalars())


# ----------------------------------------------------------------------------------- create
async def test_create_text_note_returns_202_and_job(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    resp = await _post(api_client, user_a, kind="text_note", text=NOTE, title="My note")
    assert resp.status_code == 202
    body = resp.json()
    assert body["duplicate"] is False
    assert body["source"]["status"] == "queued"
    assert body["source"]["title"] == "My note"
    assert body["source"]["kind"] == "text_note"
    [job] = await _jobs(db_session, user_a)
    assert str(job.id) == body["job_id"]
    assert job.dedupe_key == f"ingest_source:{body['source']['id']}:v1"
    assert job.payload == {"source_id": body["source"]["id"]}
    assert job.status == JobStatus.QUEUED


async def test_ac26_duplicate_text_returns_200_without_new_job(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    first = await _post(api_client, user_a, kind="text_note", text=NOTE)
    again = await _post(api_client, user_a, kind="text_note", text="\n" + NOTE.replace(" ", "  "))
    assert again.status_code == 200
    body = again.json()
    assert body["duplicate"] is True
    assert body["job_id"] is None
    assert body["source"]["id"] == first.json()["source"]["id"]
    assert len(await _jobs(db_session, user_a)) == 1
    usage = await db_session.scalar(
        select(UsageDaily.sources_created).where(UsageDaily.user_id == user_a.id)
    )
    assert usage == 1  # a duplicate does not count against the daily limit


async def test_dedupe_is_per_user(
    api_client: httpx.AsyncClient, user_a: TestUser, user_b: TestUser
) -> None:
    a = await _post(api_client, user_a, kind="text_note", text=NOTE)
    b = await _post(api_client, user_b, kind="text_note", text=NOTE)
    assert (a.status_code, b.status_code) == (202, 202)
    assert a.json()["source"]["id"] != b.json()["source"]["id"]


async def test_create_article_and_youtube(api_client: httpx.AsyncClient, user_a: TestUser) -> None:
    art = await _post(api_client, user_a, kind="article_url", url="https://example.com/post")
    assert art.status_code == 202
    assert art.json()["source"]["url"] == "https://example.com/post"
    yt = await _post(api_client, user_a, kind="article_url", url="https://youtu.be/dQw4w9WgXcQ")
    assert yt.status_code == 202
    src = yt.json()["source"]
    assert src["kind"] == "youtube_url"
    assert src["title"] == "YouTube video dQw4w9WgXcQ"
    assert src["url"] == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


@pytest.mark.parametrize(
    "body",
    [
        {"kind": "article_url", "url": "file:///etc/passwd"},
        {"kind": "article_url", "url": "gopher://example.com"},
        {"kind": "article_url", "url": "http://user:pw@example.com/post"},
        {"kind": "article_url", "url": "https://user@example.com/post"},
        {"kind": "article_url", "url": "not a url"},
        {"kind": "text_note"},
        {"kind": "text_note", "text": "x", "url": "https://example.com"},
        {"kind": "youtube_url", "url": "https://youtube.com/watch?v=bad"},
        {"kind": "text_note", "text": "x", "title": "t" * 301},
    ],
)
async def test_create_validation_422(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser, body: dict[str, Any]
) -> None:
    resp = await api_client.post(URL, headers=user_a.headers, json=body)
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "validation_error"
    assert await _jobs(db_session, user_a) == []


async def test_text_over_limit_is_413_too_large(
    api_client: httpx.AsyncClient, user_a: TestUser
) -> None:
    resp = await _post(api_client, user_a, kind="transcript", text="x" * 200_001)
    assert resp.status_code == 413
    assert resp.json()["error"]["code"] == "too_large"
    assert "x" * 50 not in resp.text  # never echo the input


async def test_daily_limit_429(
    api_app: FastAPI, api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    api_app.state.settings = api_app.state.settings.model_copy(update={"limit_sources_day": 2})
    for i in range(2):
        resp = await _post(api_client, user_a, kind="text_note", text=f"{NOTE} {i}")
        assert resp.status_code == 202
    over = await _post(api_client, user_a, kind="text_note", text=f"{NOTE} 3")
    assert over.status_code == 429
    assert over.json()["error"]["code"] == "rate_limited"
    assert int(over.headers["retry-after"]) > 0
    assert len(await _jobs(db_session, user_a)) == 2
    sources = await db_session.scalar(select(func.count()).where(Source.user_id == user_a.id))
    assert sources == 2
    # A duplicate is still answered while over the limit.
    dup = await _post(api_client, user_a, kind="text_note", text=f"{NOTE} 0")
    assert dup.status_code == 200


# ------------------------------------------------------------------------------------- list
async def test_list_filters_and_paginates(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    ids = []
    for i, title in enumerate(["Alpha 100%", "Beta", "Gamma"]):
        resp = await _post(api_client, user_a, kind="text_note", text=f"{NOTE}{i}", title=title)
        ids.append(resp.json()["source"]["id"])
    failed = await _source_with_status(db_session, user_a, SourceStatus.FAILED, "other")

    page1 = (await api_client.get(URL, headers=user_a.headers, params={"limit": 2})).json()
    assert len(page1["items"]) == 2
    assert page1["next_cursor"]
    page2 = (
        await api_client.get(
            URL, headers=user_a.headers, params={"limit": 2, "cursor": page1["next_cursor"]}
        )
    ).json()
    all_ids = [s["id"] for s in page1["items"] + page2["items"]]
    assert len(all_ids) == len(set(all_ids)) == 4
    assert page2["next_cursor"] is None

    by_status = (
        await api_client.get(URL, headers=user_a.headers, params={"status": "failed"})
    ).json()
    assert [s["id"] for s in by_status["items"]] == [str(failed)]
    by_q = (await api_client.get(URL, headers=user_a.headers, params={"q": "100%"})).json()
    assert [s["title"] for s in by_q["items"]] == ["Alpha 100%"]
    wildcard = (await api_client.get(URL, headers=user_a.headers, params={"q": "%"})).json()
    assert [s["title"] for s in wildcard["items"]] == ["Alpha 100%"]  # % is literal


async def test_list_bad_cursor_and_limit(api_client: httpx.AsyncClient, user_a: TestUser) -> None:
    bad = await api_client.get(URL, headers=user_a.headers, params={"cursor": "!!!"})
    assert bad.status_code == 422
    assert (
        await api_client.get(URL, headers=user_a.headers, params={"limit": 101})
    ).status_code == 422


# ----------------------------------------------------------------------------------- detail
async def test_detail_includes_text_preview(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    sid = await _source_with_status(db_session, user_a, SourceStatus.READY, "y" * 2500)
    body = (await api_client.get(f"{URL}/{sid}", headers=user_a.headers)).json()
    assert body["text_preview"] == "y" * 2000
    assert body["text_truncated"] is True
    assert body["status"] == "ready"


async def test_unknown_id_is_404(api_client: httpx.AsyncClient, user_a: TestUser) -> None:
    resp = await api_client.get(f"{URL}/{uuid.uuid4()}", headers=user_a.headers)
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "not_found"
    assert (await api_client.get(f"{URL}/not-a-uuid", headers=user_a.headers)).status_code == 422


# ------------------------------------------------------------------------------------ patch
async def test_patch_rename(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    sid = await _source_with_status(db_session, user_a, SourceStatus.READY)
    resp = await api_client.patch(f"{URL}/{sid}", headers=user_a.headers, json={"title": " New "})
    assert resp.status_code == 200
    assert resp.json()["title"] == "New"
    assert await _jobs(db_session, user_a) == []


async def test_patch_text_only_while_needs_input(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    sid = await _source_with_status(db_session, user_a, SourceStatus.READY)
    resp = await api_client.patch(f"{URL}/{sid}", headers=user_a.headers, json={"text": "hi"})
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "conflict"


async def test_patch_text_resumes_from_extracting(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    created = await _post(
        api_client, user_a, kind="youtube_url", url="https://youtu.be/dQw4w9WgXcQ"
    )
    sid = created.json()["source"]["id"]
    job_id = created.json()["job_id"]
    source = await db_session.get(Source, uuid.UUID(sid))
    assert source is not None
    source.status = SourceStatus.NEEDS_INPUT
    await db_session.flush()

    resp = await api_client.patch(
        f"{URL}/{sid}", headers=user_a.headers, json={"text": "HOST: the transcript"}
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "queued"
    assert resp.json()["status_detail"] is None
    [job] = await _jobs(db_session, user_a)
    assert str(job.id) == job_id  # same row, reset
    assert job.payload == {"source_id": sid, "from_step": "extracting"}
    assert (job.status, job.attempts) == (JobStatus.QUEUED, 0)


async def test_patch_validation(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    sid = await _source_with_status(db_session, user_a, SourceStatus.NEEDS_INPUT)
    assert (
        await api_client.patch(f"{URL}/{sid}", headers=user_a.headers, json={})
    ).status_code == 422
    big = await api_client.patch(
        f"{URL}/{sid}", headers=user_a.headers, json={"text": "x" * 200_001}
    )
    assert big.status_code == 413


# ------------------------------------------------------------------------------------ retry
async def test_retry_only_from_failed(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    ready = await _source_with_status(db_session, user_a, SourceStatus.READY)
    assert (
        await api_client.post(f"{URL}/{ready}/retry", headers=user_a.headers)
    ).status_code == 409

    failed = await _source_with_status(db_session, user_a, SourceStatus.FAILED, "z")
    first = await api_client.post(f"{URL}/{failed}/retry", headers=user_a.headers)
    assert first.status_code == 202
    assert first.json()["source"]["status"] == "queued"
    assert first.json()["source"]["error_code"] is None
    source = await db_session.get(Source, failed, populate_existing=True)
    assert source is not None
    source.status = SourceStatus.FAILED
    await db_session.flush()
    second = await api_client.post(f"{URL}/{failed}/retry", headers=user_a.headers)
    assert second.json()["job_id"] == first.json()["job_id"]  # reset, not duplicated
    assert len(await _jobs(db_session, user_a)) == 1


# ----------------------------------------------------------------------------------- delete
async def test_delete_cascades_and_cleans_up(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    created = await _post(api_client, user_a, kind="text_note", text=NOTE)
    sid = uuid.UUID(created.json()["source"]["id"])
    chunk = Chunk(
        user_id=user_a.id,
        source_id=sid,
        ordinal=0,
        text="x",
        token_count=1,
        start_char=0,
        end_char=1,
    )
    concept = Concept(user_id=user_a.id, name="Spacing", normalized_name="spacing", definition="d")
    db_session.add_all([chunk, concept])
    await db_session.flush()
    db_session.add(
        ConceptMention(
            concept_id=concept.id,
            chunk_id=chunk.id,
            source_id=sid,
            user_id=user_a.id,
            evidence_quote="x",
        )
    )
    await db_session.flush()
    concept_id = concept.id

    resp = await api_client.delete(f"{URL}/{sid}", headers=user_a.headers)
    assert resp.status_code == 204
    assert await db_session.get(Source, sid, populate_existing=True) is None
    assert await db_session.scalar(select(func.count()).where(Chunk.source_id == sid)) == 0
    assert await _jobs(db_session, user_a) == []
    status = await db_session.scalar(select(Concept.status).where(Concept.id == concept_id))
    assert status == ConceptStatus.DELETED
    assert (await api_client.delete(f"{URL}/{sid}", headers=user_a.headers)).status_code == 404


# ------------------------------------------------------------------------------------ chunk
async def test_get_chunk(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    sid = await _source_with_status(db_session, user_a, SourceStatus.READY)
    other = await _source_with_status(db_session, user_a, SourceStatus.READY, "other text")
    chunk = Chunk(
        user_id=user_a.id,
        source_id=sid,
        ordinal=0,
        text="Spaced",
        token_count=1,
        start_char=0,
        end_char=6,
    )
    db_session.add(chunk)
    await db_session.flush()
    resp = await api_client.get(f"{URL}/{sid}/chunks/{chunk.id}", headers=user_a.headers)
    assert resp.status_code == 200
    assert resp.json()["text"] == "Spaced"
    assert resp.json()["source_id"] == str(sid)
    wrong_source = await api_client.get(f"{URL}/{other}/chunks/{chunk.id}", headers=user_a.headers)
    assert wrong_source.status_code == 404


# ------------------------------------------------------------- isolation (writes by B)
async def test_user_b_writes_leave_user_a_source_untouched(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser, user_b: TestUser
) -> None:
    sid = await _source_with_status(db_session, user_a, SourceStatus.FAILED)
    for method, path, body in (
        ("PATCH", f"{URL}/{sid}", {"title": "pwned"}),
        ("POST", f"{URL}/{sid}/retry", None),
        ("DELETE", f"{URL}/{sid}", None),
    ):
        resp = await api_client.request(method, path, headers=user_b.headers, json=body)
        assert resp.status_code == 404, (method, path)
    source = await db_session.get(Source, sid, populate_existing=True)
    assert source is not None
    assert (source.title, source.status) == ("Mine", SourceStatus.FAILED)
    assert await _jobs(db_session, user_a) == []
    assert await _jobs(db_session, user_b) == []


async def test_user_b_cannot_read_a_chunk_through_own_source(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser, user_b: TestUser
) -> None:
    a_source = await _source_with_status(db_session, user_a, SourceStatus.READY)
    b_source = await _source_with_status(db_session, user_b, SourceStatus.READY)
    chunk = Chunk(
        user_id=user_a.id,
        source_id=a_source,
        ordinal=0,
        text="secret",
        token_count=1,
        start_char=0,
        end_char=6,
    )
    db_session.add(chunk)
    await db_session.flush()
    resp = await api_client.get(f"{URL}/{b_source}/chunks/{chunk.id}", headers=user_b.headers)
    assert resp.status_code == 404
    assert "secret" not in resp.text


async def test_queue_outage_marks_the_source_failed_so_the_user_can_retry(
    api_client: httpx.AsyncClient, api_app: FastAPI, db_session: AsyncSession, user_a: TestUser
) -> None:
    from trail.api.deps import get_job_queue

    class _DownQueue:
        async def dispatch(self, job_id: uuid.UUID, *, delay_seconds: int = 0) -> None:
            raise ConnectionError("sqs unreachable")

    api_app.dependency_overrides[get_job_queue] = lambda: _DownQueue()
    resp = await _post(api_client, user_a, kind="text_note", text=NOTE + " outage")
    assert resp.status_code == 202
    source = resp.json()["source"]
    assert source["status"] == "failed"
    assert source["error_code"] == "queue_unavailable"
    assert "sqs unreachable" not in resp.text
