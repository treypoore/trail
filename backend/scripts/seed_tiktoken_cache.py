"""Download the cl100k_base BPE file once into a directory, for bundling into the Lambda package.

Usage (run locally or on the build host, network required)::

    uv run python backend/scripts/seed_tiktoken_cache.py <output_dir>

Writes ``<output_dir>/<sha1 of the BPE URL>`` (the file name tiktoken itself uses), verified by
SHA-256. Copy ``<output_dir>`` into the bundle root as ``tiktoken_cache/``;
``trail.pipeline.chunk.bundled_bpe_path`` picks it up (no env var needed), and tiktoken's own
``TIKTOKEN_CACHE_DIR`` pointing at the same directory works too. Nothing here touches the cloud.
"""

from __future__ import annotations

import hashlib
import sys
import urllib.request
from pathlib import Path

CL100K_BPE_URL = "https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken"
CL100K_BPE_SHA256 = "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7"


def seed(output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / hashlib.sha1(CL100K_BPE_URL.encode()).hexdigest()
    if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == CL100K_BPE_SHA256:
        return target
    with urllib.request.urlopen(CL100K_BPE_URL, timeout=60) as resp:
        data: bytes = resp.read()
    if hashlib.sha256(data).hexdigest() != CL100K_BPE_SHA256:
        raise SystemExit("downloaded cl100k_base file failed its SHA-256 check; not written")
    target.write_bytes(data)
    return target


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    path = seed(Path(argv[1]))
    print(f"wrote {path} ({path.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
