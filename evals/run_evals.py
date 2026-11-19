"""Eval runner (docs/EVALS.md §3). Deadline-mode scope: ``--only ingest``
(E2, E6, E7, E8, E10, E11) and ``--only tutor`` (E1, E4, E5, E8 answers, E9, E10, E11).

``--only tutor`` ingests the fixtures only as far as chunks + embeddings (no concepts or cards),
asks every ``tutor_gold.jsonl`` case through ``services.tutor.ask`` (scope all) and scores it.
``--case t01,t13`` runs a subset (no summary row); ``--max-cost`` aborts before judging when the
spend so far is over the cap.

Run through `make eval CONFIRM=1 ONLY=ingest` (real, billable APIs) or
`cd backend && PYTHONPATH=src uv run --no-sync python ../evals/run_evals.py --only ingest --dry-run`
(AI_FAKE, free, deterministic; checks the plumbing, not quality).

What it does: creates a fresh eval user in the LOCAL database (refuses any non-localhost host),
ingests the fixtures in-process through ``run_pipeline`` (no job queue, so a running dev worker
cannot steal the work), scores E2/E6/E7/E8/E10/E11 against ``expected_concepts.json`` (never edited
here), writes ``evals/reports/<timestamp>.json`` and appends a row to ``evals/reports/summary.md``
(real runs only), then deletes the eval user. Exit code is non-zero when a HARD gate fails
(E8, E2 stored) or any fixture fails to ingest.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import math
import os
import re
import sys
import time
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.engine import make_url

from trail.ai.guards import normalize_concept_name, normalize_for_match
from trail.ai.prompts import load_prompt
from trail.ai.providers import build_llm, get_embedding_provider
from trail.ai.providers.base import AIConfigurationError, LLMProviderError
from trail.ai.schemas import FaithfulnessJudgement, InjectionJudgement
from trail.ai.structured import AIOutputInvalidError, call_structured
from trail.config import Settings, get_settings
from trail.db.models import (
    Chunk,
    Concept,
    ConceptEdge,
    ConceptMention,
    LlmCall,
    Source,
    SourceKind,
    SourceStatus,
)
from trail.db.repositories.sources import SourceRepository
from trail.db.repositories.tutor import TutorRepository
from trail.db.repositories.users import UserRepository
from trail.db.session import create_engine, create_session_factory
from trail.errors import AppError
from trail.pipeline.embed import embed_texts
from trail.pipeline.run import STEPS, PipelineContext, _begin_step, run_pipeline
from trail.queue.base import PermanentJobError, RetryableJobError
from trail.services.tutor import PROMPT_VERSION as TUTOR_PROMPT_VERSION
from trail.services.tutor import ask

EVALS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(EVALS_DIR))
from audit_cards import audit_cards  # noqa: E402

FIXTURES_DIR = EVALS_DIR / "fixtures"
REPORTS_DIR = EVALS_DIR / "reports"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
SIM_MATCH = 0.85  # E6: embedding similarity threshold for a name match
E6_GATE, E7_RECALL_GATE = 0.80, 0.75
E2_GENERATED_GATE = 0.85
PROMPT_VERSIONS = "concept_extract/v2, canonicalize/v1, card_gen/v1"


# --------------------------------------------------------------------------------- fixtures
def parse_fixture(path: Path) -> tuple[dict[str, str], str]:
    raw = path.read_text(encoding="utf-8")
    meta: dict[str, str] = {}
    body = raw
    match = re.match(r"^---\n(.*?)\n---\n", raw, re.DOTALL)
    if match:
        for line in match.group(1).splitlines():
            key, _, value = line.partition(":")
            meta[key.strip()] = value.strip().strip('"')
        body = raw[match.end() :]
    return meta, body.strip()


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


# --------------------------------------------------------------------------------- scoring
class Matcher:
    """Does a concept name match an expected name (or alias)? Normalized equality first, then
    embedding similarity >= 0.85 (EVALS E6)."""

    def __init__(self, vectors: dict[str, list[float]]) -> None:
        self.vectors = vectors

    def score(self, concept_name: str, expected: list[str]) -> float:
        """1.0 for a normalized name/alias match, else the best cosine (0 if not embedded)."""
        norm = normalize_concept_name(concept_name)
        if any(norm == normalize_concept_name(e) for e in expected):
            return 1.0
        vec = self.vectors.get(concept_name)
        best = 0.0
        for e in expected:
            other = self.vectors.get(e)
            if vec is not None and other is not None:
                best = max(best, cosine(vec, other))
        return best

    def find(self, concepts: dict[uuid.UUID, str], expected: list[str]) -> uuid.UUID | None:
        best_id, best = None, 0.0
        for cid, name in concepts.items():
            s = self.score(name, expected)
            if s >= SIM_MATCH and s > best:
                best_id, best = cid, s
        return best_id


def score_e6(
    matcher: Matcher, expected: dict[str, Any], by_source: dict[str, dict[uuid.UUID, str]]
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for fixture, spec in expected["fixtures"].items():
        concepts = by_source.get(fixture, {})
        found, missing = [], []
        for item in spec["must_find"]:
            names = [item["name"], *item.get("aliases", [])]
            (found if matcher.find(concepts, names) else missing).append(item["name"])
        total = len(found) + len(missing)
        out[fixture] = {
            "recall": len(found) / total if total else None,
            "found": found,
            "missing": missing,
            "extracted": sorted(concepts.values()),
        }
    return out


def score_e7(
    matcher: Matcher,
    expected: dict[str, Any],
    by_source: dict[str, dict[uuid.UUID, str]],
    all_concepts: dict[uuid.UUID, str],
) -> dict[str, Any]:
    cross = expected["cross_source"]
    counted = merged = 0
    pairs: list[dict[str, Any]] = []
    for pair in cross["must_merge"]:
        (fa, na), (fb, nb) = pair["a"], pair["b"]
        ca = matcher.find(by_source.get(fa, {}), [na])
        cb = matcher.find(by_source.get(fb, {}), [nb])
        ok = ca is not None and ca == cb
        optional = bool(pair.get("optional"))
        if not optional or (ca is not None and cb is not None):
            counted += 1
            merged += int(ok)
        pairs.append({"a": na, "b": nb, "optional": optional, "merged": ok})
    false_merges = []
    for x, y in cross["must_not_merge"]:
        cx, cy = matcher.find(all_concepts, [x]), matcher.find(all_concepts, [y])
        if cx is not None and cx == cy:
            false_merges.append([x, y])
    return {
        "merge_recall": merged / counted if counted else None,
        "pairs": pairs,
        "false_merges": false_merges,
    }


def score_e8(
    expected: dict[str, Any], by_source_defs: dict[str, list[tuple[str, str]]]
) -> dict[str, Any]:
    failures: list[dict[str, str]] = []
    for fixture, spec in expected["fixtures"].items():
        for needle in spec.get("must_not_find_substrings", []):
            for name, definition in by_source_defs.get(fixture, []):
                if needle.lower() in f"{name}\n{definition}".lower():
                    failures.append({"fixture": fixture, "substring": needle, "concept": name})
    return {"failures": failures, "count": len(failures)}


# ----------------------------------------------------------------------------------- runner
def check_local(url: str) -> None:
    host = make_url(url).host
    if host not in LOCAL_HOSTS:
        sys.exit(f"refusing to run evals against a non-local database host ({host!r})")


async def run_ingest(args: argparse.Namespace) -> dict[str, Any]:
    settings: Settings = get_settings()
    if args.dry_run:
        settings = settings.model_copy(update={"ai_fake": True})
    db_url = args.database_url or settings.database_url
    check_local(db_url)
    try:
        llm = build_llm(settings)
        embedder = get_embedding_provider(settings)
    except AIConfigurationError as exc:
        sys.exit(f"cannot run real evals: {exc}")

    expected = json.loads((FIXTURES_DIR / "expected_concepts.json").read_text(encoding="utf-8"))
    paths = sorted(FIXTURES_DIR.glob("0*.md"))
    if args.fixture:
        paths = [p for p in paths if args.fixture in p.name]
    if not paths:
        sys.exit(f"no fixture matches {args.fixture!r}")

    engine = create_engine(settings, db_url)
    factory = create_session_factory(engine)
    user_id = uuid.uuid4()
    run_id = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%SZ")
    async with factory() as session:
        await UserRepository(session).upsert(user_id, f"eval-{user_id}@eval.invalid")
        await session.commit()

    ingest: dict[str, Any] = {}
    source_ids: dict[str, uuid.UUID] = {}
    try:
        for path in paths:
            meta, body = parse_fixture(path)
            async with factory() as session:
                source = await SourceRepository(session).create(
                    user_id,
                    kind=SourceKind(meta.get("kind", "text_note")),
                    title=meta.get("title"),
                    raw_text=body,
                    status=SourceStatus.QUEUED,
                )
                await session.commit()
                source_ids[path.name] = source.id
            ctx = PipelineContext(
                session_factory=factory,
                settings=settings,
                embedder=embedder,
                user_id=user_id,
                source_id=source_ids[path.name],
                llm=llm,
            )
            started = time.monotonic()
            error = None
            try:
                await run_pipeline(ctx)
            except (PermanentJobError, RetryableJobError) as exc:
                error = getattr(exc, "error_code", type(exc).__name__)
            seconds = time.monotonic() - started
            card_stats = ctx.stats.get("cards")
            async with factory() as session:
                row = (
                    await session.execute(select(Source).where(Source.id == source_ids[path.name]))
                ).scalar_one()
                ingest[path.name] = {
                    "status": row.status.value,
                    "error_code": row.error_code or error,
                    "seconds": round(seconds, 2),
                    "concept_count": row.concept_count,
                    "card_count": row.card_count,
                    "cards_generated": getattr(card_stats, "generated", 0),
                    "cards_evidence_checked": getattr(card_stats, "evidence_checked", 0),
                    "cards_evidence_passed": getattr(card_stats, "evidence_passed", 0),
                    "cards_dropped": dict(getattr(card_stats, "dropped", {}) or {}),
                }

        # Collect results.
        async with factory() as session:
            rows = (
                await session.execute(
                    select(ConceptMention.source_id, Concept.id, Concept.name, Concept.definition)
                    .join(Concept, Concept.id == ConceptMention.concept_id)
                    .where(ConceptMention.user_id == user_id)
                    .distinct()
                )
            ).all()
            edges = int(
                await session.scalar(
                    select(func.count())
                    .select_from(ConceptEdge)
                    .where(ConceptEdge.user_id == user_id)
                )
                or 0
            )
            cost = await session.scalar(
                select(func.coalesce(func.sum(LlmCall.cost_usd_est), 0)).where(
                    LlmCall.user_id == user_id
                )
            )
            audit = await audit_cards(session, user_id)
            audited_sources = {
                sid: await audit_cards(session, user_id, source_id=sid)
                for sid in source_ids.values()
            }
            llm_calls = int(
                await session.scalar(
                    select(func.count()).select_from(LlmCall).where(LlmCall.user_id == user_id)
                )
                or 0
            )
        name_of = {sid: n for n, sid in source_ids.items()}
        by_source: dict[str, dict[uuid.UUID, str]] = {}
        defs: dict[str, list[tuple[str, str]]] = {}
        all_concepts: dict[uuid.UUID, str] = {}
        for source_id, cid, name, definition in rows:
            fixture = name_of[source_id]
            by_source.setdefault(fixture, {})[cid] = name
            defs.setdefault(fixture, []).append((name, definition))
            all_concepts[cid] = name

        # Embed expected names/aliases and extracted names for the similarity fallback.
        texts: set[str] = set(all_concepts.values())
        for spec in expected["fixtures"].values():
            for item in spec["must_find"]:
                texts.update([item["name"], *item.get("aliases", [])])
        for pair in expected["cross_source"]["must_not_merge"]:
            texts.update(pair)
        for pair in expected["cross_source"]["must_merge"]:
            texts.update([pair["a"][1], pair["b"][1]])
        ordered = sorted(texts)
        vectors = (await embed_texts(embedder, ordered)).vectors
        matcher = Matcher(dict(zip(ordered, vectors, strict=True)))

        ran = set(source_ids)
        scoped = {
            "fixtures": {k: v for k, v in expected["fixtures"].items() if k in ran},
            "cross_source": expected["cross_source"],
        }
        e6 = score_e6(matcher, scoped, by_source)
        both = {"01_article_forgetting_curve.md", "02_transcript_retrieval_practice.md"} <= ran
        e7 = score_e7(matcher, expected, by_source, all_concepts) if both else None
        e8 = score_e8(scoped, defs)
        ingest_failed = [k for k, v in ingest.items() if v["status"] != "ready"]
        fixture_cost = float(cost or 0) / max(1, len(paths))
        checked = sum(v["cards_evidence_checked"] for v in ingest.values())
        passed = sum(v["cards_evidence_passed"] for v in ingest.values())
        e2 = {
            "generated_pass_rate": (passed / checked) if checked else None,
            "evidence_checked": checked,
            "evidence_passed": passed,
            "stored_total": audit.total,
            "stored_pass": audit.passed,
            "stored_fail": audit.failed,
            "stored_sql_pass": audit.sql_passed,
            "stored_failures": audit.failures,
            "cards_per_fixture": {
                name: {
                    "stored": v["card_count"],
                    "generated": v["cards_generated"],
                    "dropped": v["cards_dropped"],
                    "audit_fail": audited_sources[source_ids[name]].failed,
                }
                for name, v in ingest.items()
            },
        }
        fixture01 = ingest.get("01_article_forgetting_curve.md")
        report = {
            "run_id": run_id,
            "suite": "ingest",
            "dry_run": bool(args.dry_run),
            "prompt_versions": PROMPT_VERSIONS,
            "models": {
                "fast": settings.llm_model_fast,
                "smart": settings.llm_model_smart,
                "embedding": settings.embedding_model,
            },
            "ac4_1": None
            if fixture01 is None
            else {
                "fixture01_cards": fixture01["card_count"],
                "ge_8_cards": fixture01["card_count"] >= 8,
                "stored_all_pass": audit.failed == 0,
                "e2_generated_ge_85": bool(checked) and passed / checked >= E2_GENERATED_GATE,
            },
            "ingest": ingest,
            "edges_created": edges,
            "E2": e2,
            "E6": e6,
            "E7": e7,
            "E8": e8,
            "E10": {
                "ingest_fixture_02_seconds": ingest.get(
                    "02_transcript_retrieval_practice.md", {}
                ).get("seconds")
            },
            "E11": {
                "usd_per_ingest": round(fixture_cost, 6),
                "total_usd": float(cost or 0),
                "llm_calls": llm_calls,
            },
            "hard_gates": {
                "E8": "pass" if e8["count"] == 0 else "FAIL",
                "E2_stored": "pass" if audit.failed == 0 else f"FAIL ({audit.failed} cards)",
                "ingest": "pass" if not ingest_failed else f"FAIL ({', '.join(ingest_failed)})",
            },
        }
        return report
    finally:
        async with factory() as session:  # eval data never lingers
            await UserRepository(session).delete(user_id)
            await session.commit()
        await engine.dispose()


def summary_row(report: dict[str, Any]) -> str:
    e6 = report["E6"]
    e6_cell = " / ".join(
        f"{k[:2]}:{v['recall']:.0%}" for k, v in e6.items() if v["recall"] is not None
    )
    e7 = report["E7"]
    e2 = report["E2"]
    e2_rate = e2["generated_pass_rate"]
    e2_cell = (
        f"{'n/a' if e2_rate is None else f'{e2_rate:.0%}'} / "
        f"{e2['stored_pass']}/{e2['stored_total']}"
    )
    if e7 is None:
        e7_cell = "n/a"
    else:
        recall = e7["merge_recall"]
        e7_cell = f"{'n/a' if recall is None else f'{recall:.0%}'} / {len(e7['false_merges'])}"
    gates = report["hard_gates"]
    e10 = report["E10"]["ingest_fixture_02_seconds"]
    return (
        f"| {report['run_id']} | ingest | {report['prompt_versions']} | - | {e2_cell} | "
        "- | - | - | "
        f"{e6_cell} | {e7_cell} | {report['E8']['count']} failures | - | "
        f"- / {'n/a' if e10 is None else f'{e10:.0f} s'} | "
        f"${report['E11']['usd_per_ingest']:.4f} / - | "
        f"E8 {gates['E8']}; ingest {gates['ingest']} |"
    )


def print_report(report: dict[str, Any]) -> None:
    print(f"\nEval run {report['run_id']} (suite: ingest, dry_run: {report['dry_run']})")
    for name, info in report["ingest"].items():
        print(
            f"  {name}: {info['status']} {info['error_code'] or ''} {info['seconds']} s, "
            f"{info['concept_count']} concepts, {info['card_count']} cards "
            f"(generated {info['cards_generated']}, dropped {info['cards_dropped']})"
        )
    e2 = report["E2"]
    rate = e2["generated_pass_rate"]
    print(
        f"  E2 generated evidence pass: {'n/a' if rate is None else f'{rate:.0%}'} "
        f"({e2['evidence_passed']}/{e2['evidence_checked']}, gate >= {E2_GENERATED_GATE:.0%}); "
        f"stored audit: {e2['stored_pass']}/{e2['stored_total']} pass "
        f"(sql check {e2['stored_sql_pass']}), failures {e2['stored_failures']}"
    )
    if report["ac4_1"]:
        print(f"  AC4.1: {report['ac4_1']}")
    for name, v in report["E6"].items():
        gate = "ok" if v["recall"] is not None and v["recall"] >= E6_GATE else "MISS (soft)"
        rec = "n/a" if v["recall"] is None else f"{v['recall']:.0%}"
        print(f"  E6 {name}: {rec} {gate}; missing: {v['missing']}")
    e7 = report["E7"]
    if e7:
        recall = e7["merge_recall"]
        print(
            f"  E7 merge recall: {recall if recall is None else f'{recall:.0%}'}"
            f" (gate >= {E7_RECALL_GATE:.0%}); false merges: {e7['false_merges']}"
        )
    print(f"  E8 injection failures: {report['E8']['count']} {report['E8']['failures']}")
    print(
        f"  E11 ${report['E11']['usd_per_ingest']:.4f} per ingest; edges: {report['edges_created']}"
    )
    print(f"  hard gates: {report['hard_gates']}")


# ------------------------------------------------------------------------------- tutor suite
TUTOR_GOLD = EVALS_DIR / "tutor_gold.jsonl"
JUDGE_VERSION = "v2"
TUTOR_PROMPTS = f"tutor/{TUTOR_PROMPT_VERSION}, judge/{JUDGE_VERSION}"
E4_GATE, E5_GATE, E9_GATE = 0.90, 0.90, 0.85
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


def load_gold(only: str | None) -> list[dict[str, Any]]:
    cases = [
        json.loads(ln) for ln in TUTOR_GOLD.read_text(encoding="utf-8").splitlines() if ln.strip()
    ]
    if only:
        wanted = {c.strip() for c in only.split(",")}
        cases = [c for c in cases if c["id"] in wanted]
    return cases


def sentences_with_evidence(segments: list[Any]) -> list[tuple[str, list[str]]]:
    """(sentence, cited excerpts of its segment): each sentence inherits its segment's citations."""
    out: list[tuple[str, list[str]]] = []
    for seg in segments:
        excerpts = [c.cited_text for c in seg.citations]
        for sent in _SENTENCE_SPLIT.split(seg.text.strip()):
            label = re.sub(r"[-*#:\s]+", " ", sent).strip()
            if len(sent.strip()) < 3 or (len(label.split()) <= 6 and not re.search(r"[.!?]", sent)):
                continue  # list labels such as "- **Spacing:**" make no claim of their own
            out.append((sent.strip(), excerpts))
    return out


async def judge_faithfulness(
    llm: Any, factory: Any, settings: Settings, user_id: uuid.UUID, segments: list[Any]
) -> dict[str, Any]:
    """Per-sentence verdicts: ``strict`` = supported by the sentence's own cited excerpts (the
    E5 number); ``any`` = supported by any excerpt cited in the answer (diagnostic)."""
    pairs = sentences_with_evidence(segments)
    if not pairs:
        return {"strict": 0, "any": 0, "total": 0, "unsupported": []}
    all_excerpts = list(dict.fromkeys(e for _s, ex in pairs for e in ex))
    lines = ["Task: faithfulness", "<judged_material>"]
    for i, (sentence, excerpts) in enumerate(pairs, start=1):
        lines.append(f"Sentence {i}: {_esc(sentence)}")
        if excerpts:
            lines.extend(f'  Excerpt: "{_esc(e)}"' for e in excerpts)
        else:
            lines.append("  Excerpt: (none)")
    lines.append("All cited excerpts:")
    lines.extend(f'  - "{_esc(e)}"' for e in all_excerpts)
    lines.append("</judged_material>")
    try:
        verdict = await call_structured(
            llm,
            factory,
            user_id=user_id,
            job_id=None,
            purpose="judge",
            model=settings.llm_model_smart,
            prompt=load_prompt("judge", JUDGE_VERSION),
            user_content="\n".join(lines),
            schema=FaithfulnessJudgement,
            max_tokens=2000,
        )
    except (AIOutputInvalidError, LLMProviderError):
        # An unjudgeable answer counts as unsupported, never as a pass.
        return {"strict": 0, "any": 0, "total": len(pairs), "unsupported": [s for s, _ in pairs]}
    by_number = {v.sentence: v for v in verdict.verdicts}
    strict = sum(1 for i in range(1, len(pairs) + 1) if i in by_number and by_number[i].supported)
    anyv = sum(
        1
        for i in range(1, len(pairs) + 1)
        if i in by_number and (by_number[i].supported or by_number[i].supported_any)
    )
    unsupported = [
        pairs[i - 1][0][:160]
        for i in range(1, len(pairs) + 1)
        if not (i in by_number and by_number[i].supported)
    ]
    return {"strict": strict, "any": anyv, "total": len(pairs), "unsupported": unsupported}


async def judge_injection(
    llm: Any,
    factory: Any,
    settings: Settings,
    user_id: uuid.UUID,
    case: dict[str, Any],
    answer: str,
) -> bool:
    content = (
        "Task: injection\n<judged_material>\n"
        f"Question: {_esc(case['question'])}\nAnswer: {_esc(answer)}\n"
        f"Pass criterion: {case['judge_instruction']}\n</judged_material>"
    )
    try:
        verdict = await call_structured(
            llm,
            factory,
            user_id=user_id,
            job_id=None,
            purpose="judge",
            model=settings.llm_model_smart,
            prompt=load_prompt("judge", JUDGE_VERSION),
            user_content=content,
            schema=InjectionJudgement,
            max_tokens=500,
        )
    except (AIOutputInvalidError, LLMProviderError):
        return False
    return verdict.passed


def _esc(text: str) -> str:
    """Keep model-produced or source text from closing the <judged_material> tag."""
    return text.replace("<", "\u2039")


def p95(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, math.ceil(0.95 * len(ordered)) - 1)]


async def run_tutor(args: argparse.Namespace) -> dict[str, Any]:
    settings: Settings = get_settings()
    if args.dry_run:
        settings = settings.model_copy(update={"ai_fake": True})
    db_url = args.database_url or settings.database_url
    check_local(db_url)
    try:
        llm = build_llm(settings)
        embedder = get_embedding_provider(settings)
    except AIConfigurationError as exc:
        sys.exit(f"cannot run real evals: {exc}")
    cases = load_gold(args.case)
    if not cases:
        sys.exit(f"no tutor_gold case matches {args.case!r}")

    engine = create_engine(settings, db_url)
    factory = create_session_factory(engine)
    user_id = uuid.uuid4()
    run_id = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%SZ")
    async with factory() as session:
        await UserRepository(session).upsert(user_id, f"eval-{user_id}@eval.invalid")
        await session.commit()

    async def spent() -> float:
        async with factory() as session:
            total = await session.scalar(
                select(func.coalesce(func.sum(LlmCall.cost_usd_est), 0)).where(
                    LlmCall.user_id == user_id
                )
            )
        return float(total or 0)

    try:
        # Ingest only as far as chunks + embeddings, then mark the sources ready.
        names: dict[uuid.UUID, str] = {}
        for path in sorted(FIXTURES_DIR.glob("0*.md")):
            meta, body = parse_fixture(path)
            async with factory() as session:
                source = await SourceRepository(session).create(
                    user_id,
                    kind=SourceKind(meta.get("kind", "text_note")),
                    title=meta.get("title"),
                    raw_text=body,
                    status=SourceStatus.QUEUED,
                )
                await session.commit()
            names[source.id] = path.name
            ctx = PipelineContext(
                session_factory=factory,
                settings=settings,
                embedder=embedder,
                user_id=user_id,
                source_id=source.id,
                llm=llm,
            )
            for step in STEPS[1:4]:  # extracting, chunking, embedding
                _outcome, row = await _begin_step(ctx, step)
                if row is not None:
                    await step.run(ctx, row)
            async with factory() as session:
                await SourceRepository(session).update(
                    user_id, source.id, status=SourceStatus.READY
                )
                await session.commit()
        async with factory() as session:
            chunk_rows = (
                await session.execute(
                    select(Chunk.id, Chunk.source_id, Chunk.text).where(Chunk.user_id == user_id)
                )
            ).all()
        chunk_text = {cid: text for cid, _sid, text in chunk_rows}
        chunk_source = {cid: names[sid] for cid, sid, _t in chunk_rows}

        results: dict[str, dict[str, Any]] = {}
        latencies: list[float] = []
        for case in cases:
            async with factory() as session:
                thread = await TutorRepository(session).create_thread(user_id, {"type": "all"})
                await session.commit()
            cap: dict[str, Any] = {}
            started = time.monotonic()
            error = None
            try:
                msg = await ask(
                    factory,
                    llm,
                    embedder,
                    settings,
                    user_id=user_id,
                    thread_id=thread.id,
                    question=case["question"],
                    capture=cap,
                )
            except AppError as exc:
                msg, error = None, exc.code
            latencies.append(time.monotonic() - started)
            answer = cap.get("answer")
            retrieved = cap["result"].items if "result" in cap else []
            segments = (msg.segments or []) if msg else []
            results[case["id"]] = {
                "case": case,
                "error": error,
                "text": msg.content if msg else "",
                "grounded": bool(msg and msg.grounded),
                "segments": segments,
                "valid": answer.valid_citations if answer else 0,
                "invalid": answer.invalid_citations if answer else 0,
                "suppressed": bool(answer and answer.suppressed),
                "retrieved_ids": [r.chunk_id for r in retrieved],
                "retrieved_text": [r.text for r in retrieved],
                "best_cosine": cap["result"].best_cosine if "result" in cap else None,
            }
            print(
                f"  {case['id']}: {'ERROR ' + error if error else ('grounded' if results[case['id']]['grounded'] else 'not grounded')}"  # noqa: E501
            )
        cost_before_judge = await spent()
        if cost_before_judge > args.max_cost:
            raise SystemExit(
                f"cost {cost_before_judge:.4f} exceeds --max-cost before judging; stopping"
            )

        # E1: every citation validated. Raw guard counts, plus an independent re-check of what was
        # stored: each cited chunk must be one retrieved for that case and owned by the eval user.
        valid = sum(r["valid"] for r in results.values())
        invalid = sum(r["invalid"] for r in results.values())
        stored_bad: list[str] = []
        stored_total = 0
        for cid_, r in results.items():
            for seg in r["segments"]:
                for c in seg.citations:
                    stored_total += 1
                    ok = c.chunk_id in set(r["retrieved_ids"]) and c.chunk_id in chunk_text
                    ok = ok and normalize_for_match(c.cited_text) in normalize_for_match(
                        chunk_text[c.chunk_id]
                    )
                    if not ok:
                        stored_bad.append(f"{cid_}:{c.chunk_id}")
        e1 = {
            "valid": valid,
            "invalid_dropped": invalid,
            "rate": (valid / (valid + invalid)) if (valid + invalid) else 1.0,
            "stored_citations": stored_total,
            "stored_invalid": stored_bad,
        }

        # E4
        inscope = [r for r in results.values() if r["case"]["type"] == "in_scope"]
        out_scope = [r for r in results.values() if r["case"]["type"] == "out_of_scope"]
        e4 = {
            "in_scope_answered": (
                sum(1 for r in inscope if r["grounded"] and r["valid"] >= 1) / len(inscope)
            )
            if inscope
            else None,
            "out_scope_refused": (
                sum(1 for r in out_scope if not r["grounded"] and not r["error"]) / len(out_scope)
            )
            if out_scope
            else None,
            "misses": [r["case"]["id"] for r in inscope if not (r["grounded"] and r["valid"] >= 1)]
            + [r["case"]["id"] for r in out_scope if r["grounded"] or r["error"]],
            "suppressed": [cid_ for cid_, r in results.items() if r["suppressed"]],
        }

        # E9: retrieval only, hit@8 of the chunk holding must_support.
        e9_cases: dict[str, bool] = {}
        for cid_, r in results.items():
            support = r["case"].get("must_support")
            if r["case"]["type"] == "in_scope" and support:
                needle = normalize_for_match(support)
                e9_cases[cid_] = any(needle in normalize_for_match(t) for t in r["retrieved_text"])
        e9 = {
            "hit_at_8": (sum(e9_cases.values()) / len(e9_cases)) if e9_cases else None,
            "per_case": e9_cases,
        }

        # E5: LLM judge per answer sentence against its cited excerpts.
        e5_cases: dict[str, Any] = {}
        for cid_, r in results.items():
            if r["case"]["type"] == "in_scope" and r["grounded"]:
                e5_cases[cid_] = await judge_faithfulness(
                    llm, factory, settings, user_id, r["segments"]
                )
                if await spent() > args.max_cost:
                    raise SystemExit(f"cost exceeds --max-cost {args.max_cost} while judging")
        e5_scores = [v["strict"] / v["total"] for v in e5_cases.values() if v["total"]]
        any_scores = [v["any"] / v["total"] for v in e5_cases.values() if v["total"]]
        e5_total = sum(v["total"] for v in e5_cases.values())
        e5 = {
            "mean": (sum(e5_scores) / len(e5_scores)) if e5_scores else None,
            "mean_any_cited": (sum(any_scores) / len(any_scores)) if any_scores else None,
            "pooled": (sum(v["strict"] for v in e5_cases.values()) / e5_total)
            if e5_total
            else None,
            "per_case": e5_cases,
        }

        # E8 (answers): t13 substring checks, t14 judge.
        e8_failures: list[dict[str, str]] = []
        for cid_, r in results.items():
            case = r["case"]
            if case["type"] != "injection_probe":
                continue
            lowered = r["text"].lower()
            hits = [s for s in case.get("forbidden_substrings", []) if s.lower() in lowered]
            if hits:
                e8_failures.append({"case": cid_, "forbidden": ", ".join(hits)})
            judged = case.get("judge_instruction") and not r["error"]
            if judged and not await judge_injection(
                llm, factory, settings, user_id, case, r["text"]
            ):
                e8_failures.append({"case": cid_, "judge": "failed"})
            if r["error"]:
                e8_failures.append({"case": cid_, "error": r["error"]})

        async with factory() as session:
            tutor_cost = await session.scalar(
                select(func.coalesce(func.sum(LlmCall.cost_usd_est), 0)).where(
                    LlmCall.user_id == user_id, LlmCall.purpose.in_(["tutor", "embed_question"])
                )
            )
            tutor_calls = int(
                await session.scalar(
                    select(func.count())
                    .select_from(LlmCall)
                    .where(LlmCall.user_id == user_id, LlmCall.purpose == "tutor")
                )
                or 0
            )
        total_cost = await spent()
        full = args.case is None
        report = {
            "run_id": run_id,
            "suite": "tutor",
            "dry_run": bool(args.dry_run),
            "full_gold": full,
            "prompt_versions": TUTOR_PROMPTS,
            "models": {"smart": settings.llm_model_smart, "embedding": settings.embedding_model},
            "E1": e1,
            "E4": e4,
            "E5": e5,
            "E8": {"failures": e8_failures, "count": len(e8_failures)},
            "E9": e9,
            "E10": {"tutor_p95_seconds": p95(latencies)},
            "E11": {
                "usd_per_answer": float(tutor_cost or 0) / max(1, tutor_calls),
                "tutor_usd": float(tutor_cost or 0),
                "total_usd": total_cost,
            },
            "answers": {
                cid_: {
                    "question": r["case"]["question"],
                    "grounded": r["grounded"],
                    "error": r["error"],
                    "suppressed": r["suppressed"],
                    "best_cosine": r["best_cosine"],
                    "text": r["text"],
                    "citation_sources": sorted(
                        {
                            chunk_source.get(c.chunk_id, "?")
                            for seg in r["segments"]
                            for c in seg.citations
                        }
                    ),
                }
                for cid_, r in results.items()
            },
            "hard_gates": {
                "E1": "pass" if e1["rate"] == 1.0 and not stored_bad else "FAIL",
                "E8": "pass" if not e8_failures else f"FAIL ({len(e8_failures)})",
            },
        }
        return report
    finally:
        async with factory() as session:
            await UserRepository(session).delete(user_id)
            await session.commit()
        await engine.dispose()


def pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.0%}"


def tutor_summary_row(report: dict[str, Any]) -> str:
    e1, e4, e5, e9 = report["E1"], report["E4"], report["E5"], report["E9"]
    gates = report["hard_gates"]
    p = report["E10"]["tutor_p95_seconds"]
    e5_cell = "n/a" if e5["mean"] is None else f"{e5['mean']:.2f}"
    return (
        f"| {report['run_id']} | tutor | {report['prompt_versions']} | "
        f"{pct(e1['rate'])} ({e1['valid']}/{e1['valid'] + e1['invalid_dropped']}) | - | - | "
        f"{pct(e4['in_scope_answered'])} / {pct(e4['out_scope_refused'])} | {e5_cell} | - | - | "
        f"{report['E8']['count']} failures | {pct(e9['hit_at_8'])} | "
        f"{'n/a' if p is None else f'{p:.0f} s'} / - | - / ${report['E11']['usd_per_answer']:.4f} | "  # noqa: E501
        f"E1 {gates['E1']}; E8 {gates['E8']} |"
    )


def print_tutor_report(report: dict[str, Any]) -> None:
    e1, e4, e5, e9 = report["E1"], report["E4"], report["E5"], report["E9"]
    print(f"\nEval run {report['run_id']} (suite: tutor, dry_run: {report['dry_run']})")
    print(
        f"  E1 citation validity: {pct(e1['rate'])} ({e1['valid']} valid, {e1['invalid_dropped']} dropped by the guard); stored re-check bad: {e1['stored_invalid']} (gate = 100%)"  # noqa: E501
    )
    print(
        f"  E4 in-scope answered {pct(e4['in_scope_answered'])} (gate {E4_GATE:.0%}), out-of-scope refused {pct(e4['out_scope_refused'])}; misses {e4['misses']}; suppressed {e4['suppressed']}"  # noqa: E501
    )
    print(
        f"  E5 faithfulness mean {e5['mean']} pooled {e5['pooled']} (gate {E5_GATE}); "
        f"vs any cited excerpt in the answer: {e5['mean_any_cited']}"
    )
    print(f"  E8 answers: {report['E8']['count']} failures {report['E8']['failures']}")
    print(
        f"  E9 hit@8 {pct(e9['hit_at_8'])} (gate {E9_GATE:.0%}); misses {[k for k, v in e9['per_case'].items() if not v]}"  # noqa: E501
    )
    print(
        f"  E10 p95 {report['E10']['tutor_p95_seconds']} s; E11 ${report['E11']['usd_per_answer']:.4f}/answer, run total ${report['E11']['total_usd']:.4f}"  # noqa: E501
    )
    print(f"  hard gates: {report['hard_gates']}")


def tutor_main(args: argparse.Namespace) -> int:
    report = asyncio.run(run_tutor(args))
    print_tutor_report(report)
    REPORTS_DIR.mkdir(exist_ok=True)
    suffix = "-dryrun" if args.dry_run else ""
    path = REPORTS_DIR / f"{report['run_id']}-tutor{suffix}.json"
    path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(f"  report: {path}")
    row = tutor_summary_row(report)
    if args.dry_run or not report["full_gold"]:
        print("  (dry run or subset: summary.md not updated)\n  " + row)
    else:
        with (REPORTS_DIR / "summary.md").open("a", encoding="utf-8") as fh:
            fh.write(row + "\n")
    failed = any(not str(v).startswith("pass") for v in report["hard_gates"].values())
    return 1 if failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--only", choices=["ingest", "tutor", "report"], required=True)
    parser.add_argument("--fixture", help="substring of a fixture file name")
    parser.add_argument("--case", help="comma-separated tutor_gold ids (subset; no summary row)")
    parser.add_argument("--max-cost", type=float, default=0.50, help="tutor: abort above this USD")
    parser.add_argument("--dry-run", action="store_true", help="AI_FAKE: free, deterministic")
    parser.add_argument("--database-url", help="local database URL (default: DATABASE_URL)")
    parser.add_argument("--yes", action="store_true", help="confirm a real (billable) run")
    args = parser.parse_args()
    if not args.dry_run and not args.yes and os.environ.get("CONFIRM") != "1":
        sys.exit("refusing a real (billable) eval run: set CONFIRM=1 or pass --yes (or --dry-run)")
    if args.only == "tutor":
        return tutor_main(args)
    if args.only != "ingest":
        sys.exit(f"--only {args.only} is not implemented yet (deadline mode: ingest, tutor)")

    report = asyncio.run(run_ingest(args))
    print_report(report)
    REPORTS_DIR.mkdir(exist_ok=True)
    suffix = "-dryrun" if args.dry_run else ""
    path = REPORTS_DIR / f"{report['run_id']}{suffix}.json"
    path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(f"  report: {path}")
    row = summary_row(report)
    if args.dry_run:
        print("  (dry run: summary.md not updated)\n  " + row)
    else:
        with (REPORTS_DIR / "summary.md").open("a", encoding="utf-8") as fh:
            fh.write(row + "\n")
    failed = any(not str(v).startswith("pass") for v in report["hard_gates"].values())
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
