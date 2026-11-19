"""Prompt files: ``ai/prompts/<name>/v<N>.md`` (CLAUDE.md §7). A shipped version is never edited;
a behavior change is a new version file."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parent
_NAME = re.compile(r"^[a-z][a-z0-9_]*$")
_VERSION = re.compile(r"^v[0-9]+$")


@dataclass(frozen=True, slots=True)
class Prompt:
    text: str
    version: str  # "<name>/v<N>", logged to app.llm_calls.prompt_version


def load_prompt(name: str, version: str) -> Prompt:
    if not _NAME.match(name) or not _VERSION.match(version):
        raise ValueError(f"bad prompt reference {name!r}/{version!r}")
    path = PROMPTS_DIR / name / f"{version}.md"
    return Prompt(text=path.read_text(encoding="utf-8").strip(), version=f"{name}/{version}")
