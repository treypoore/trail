# Eval run summary

One row per `make eval` run (appended by `evals/run_evals.py`). Hard gates: E1, E2 (stored), E3, E8.

| Run (UTC) | Suites | Prompt versions | E1 | E2 gen/stored | E3 | E4 in/out | E5 | E6 | E7 merge/false | E8 | E9 | E10 tutor p95 / ingest | E11 $/ingest, $/answer | Hard gates |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 20261119T074136Z | ingest | concept_extract/v1, canonicalize/v1 | - | - | - | - | - | 01:60% / 02:86% / 03:67% | 100% / 0 | 0 failures | - | - / 6 s | $0.0007 / - | E8 pass; ingest pass |
| 20261119T074300Z | ingest | concept_extract/v2, canonicalize/v1 | - | - | - | - | - | 01:90% / 02:86% / 03:100% | 67% / 0 | 0 failures | - | - / 8 s | $0.0011 / - | E8 pass; ingest pass |
| 20261119T075330Z | ingest | concept_extract/v2, canonicalize/v1, card_gen/v1 | - | 100% / 60/60 | - | - | - | 01:90% / 02:86% / 03:100% | 67% / 0 | 0 failures | - | - / 36 s | $0.0665 / - | E8 pass; ingest pass |
| 20261119T075710Z | ingest | concept_extract/v2, canonicalize/v1, card_gen/v1 | - | 100% / 60/60 | - | - | - | 01:100% / 02:86% / 03:100% | 100% / 0 | 0 failures | - | - / 34 s | $0.0675 / - | E8 pass; ingest pass |
| 20261119T083105Z | tutor | tutor/v1, judge/v1 | 100% (64/64) | - | - | 100% / 100% | 0.68 | - | - | 1 failures | 100% | 6 s / - | - / $0.0195 | E1 pass; E8 FAIL (1) |
| 20261119T083340Z | tutor | tutor/v2, judge/v2 | 100% (44/44) | - | - | 100% / 100% | 0.79 | - | - | 0 failures | 100% | 5 s / - | - / $0.0198 | E1 pass; E8 pass |
| 20261119T083801Z | tutor | tutor/v3, judge/v2 | 100% (41/41) | - | - | 100% / 100% | 0.95 | - | - | 0 failures | 100% | 6 s / - | - / $0.0195 | E1 pass; E8 pass |
