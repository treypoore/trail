# Trail backend

FastAPI API, local worker and AI pipeline. Managed with `uv`; run commands from this directory.

```bash
uv sync
PYTHONPATH=src uv run uvicorn --factory trail.main:create_app --reload --host 127.0.0.1 --port 8000
PYTHONPATH=src uv run python -m trail.worker.local
uv run pytest -q
```
