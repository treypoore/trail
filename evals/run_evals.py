"""Eval runner (docs/EVALS.md §3). Deadline-mode scope: ``--only ingest``
(E2, E6, E7, E8, E10, E11).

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
import re
import sys
import time
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.engine import make_url

from trail.ai.guards import normalize_concept_name
from trail.ai.providers import build_llm, get_embedding_provider
from trail.ai.providers.base import AIConfigurationError
from trail.config import Settings, get_settings
from trail.db.models import (
    Concept,
    ConceptEdge,
    ConceptMention,
    LlmCall,
    Source,
    SourceKind,
    SourceStatus,
)
from trail.db.repositories.sources import SourceRepository
from trail.db.repositories.users import UserRepository
from trail.db.session import create_engine, create_session_factory
from trail.pipeline.embed import embed_texts
from trail.pipeline.run import PipelineContext, run_pipeline
from trail.queue.base import PermanentJobError, RetryableJobError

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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--only", choices=["ingest", "tutor", "report"], required=True)
    parser.add_argument("--fixture", help="substring of a fixture file name")
    parser.add_argument("--dry-run", action="store_true", help="AI_FAKE: free, deterministic")
    parser.add_argument("--database-url", help="local database URL (default: DATABASE_URL)")
    args = parser.parse_args()
    if args.only != "ingest":
        sys.exit(f"--only {args.only} is not implemented yet (deadline mode: ingest only)")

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
