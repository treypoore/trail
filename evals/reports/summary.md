# Eval run summary

One row per `make eval` run (appended by `evals/run_evals.py`). Hard gates: E1, E2 (stored), E3, E8.

| Run (UTC) | Suites | Prompt versions | E1 | E2 gen/stored | E3 | E4 in/out | E5 | E6 | E7 merge/false | E8 | E9 | E10 tutor p95 / ingest | E11 $/ingest, $/answer | Hard gates |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 20261119T074136Z | ingest | concept_extract/v1, canonicalize/v1 | - | - | - | - | - | 01:60% / 02:86% / 03:67% | 100% / 0 | 0 failures | - | - / 6 s | $0.0007 / - | E8 pass; ingest pass |
| 20261119T074300Z | ingest | concept_extract/v2, canonicalize/v1 | - | - | - | - | - | 01:90% / 02:86% / 03:100% | 67% / 0 | 0 failures | - | - / 8 s | $0.0011 / - | E8 pass; ingest pass |
