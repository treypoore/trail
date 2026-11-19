# Trail backend

FastAPI API, local worker and AI pipeline. Managed with `uv`; run commands from this directory.

```bash
uv sync
uv run uvicorn trail.main:app --reload --host 127.0.0.1 --port 8000
uv run python -m trail.worker.local
uv run pytest -q
```
