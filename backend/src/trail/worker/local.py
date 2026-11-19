"""Local worker entrypoint: ``python -m trail.worker.local``.

Phase 0 stub: logs a heartbeat periodically and exits cleanly on SIGINT/SIGTERM. The Postgres
job-polling loop arrives with the JobQueue in a later phase.
"""

from __future__ import annotations

import asyncio
import signal

from trail.config import get_settings
from trail.logging import configure_logging, get_logger

HEARTBEAT_SECONDS = 30.0

log = get_logger("trail.worker.local")


async def run(stop: asyncio.Event, heartbeat_seconds: float = HEARTBEAT_SECONDS) -> int:
    """Emit heartbeats until ``stop`` is set. Returns the number of heartbeats logged."""
    beats = 0
    log.info("worker_started", mode="stub", heartbeat_seconds=heartbeat_seconds)
    while not stop.is_set():
        beats += 1
        log.info("worker_heartbeat", beat=beats)
        try:
            await asyncio.wait_for(stop.wait(), timeout=heartbeat_seconds)
        except TimeoutError:
            continue
    log.info("worker_stopped", beats=beats)
    return beats


async def _main() -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    await run(stop)


def main() -> None:
    configure_logging(get_settings().log_level)
    asyncio.run(_main())


if __name__ == "__main__":
    main()
