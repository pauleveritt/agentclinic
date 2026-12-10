"""Read the prompt files in prompts/: one `## name` section per prompt, the text in its fenced block."""

from __future__ import annotations

import re
from pathlib import Path

from .config import PROMPTS

STAGES = ("design", "plan", "execute", "finish")
FOLLOWUPS = ("skip-questions", "continue")

_SECTION = re.compile(r"^## (?P<name>[\w-]+)\s*$(?P<body>.*?)(?=^## |\Z)", re.M | re.S)
_FENCE = re.compile(r"^```[\w-]*\n(?P<text>.*?)\n```", re.M | re.S)


def parse(text: str) -> dict[str, str]:
    prompts = {}
    for m in _SECTION.finditer(text):
        fence = _FENCE.search(m["body"])
        if fence:
            prompts[m["name"]] = fence["text"].strip()
    return prompts


def load(form: str, directory: Path = PROMPTS) -> dict[str, str]:
    path = directory / f"{form}.md"
    if not path.exists():
        forms = sorted(p.stem for p in directory.glob("*.md"))
        raise ValueError(f"no prompt form {form!r}; choose from: {', '.join(forms)}")
    prompts = parse(path.read_text())
    missing = [s for s in (*STAGES, *FOLLOWUPS) if s not in prompts]
    if missing:
        raise ValueError(f"{path.name} lacks: {', '.join(missing)}")
    return prompts


def for_phase(prompts: dict[str, str], phase: int) -> dict[str, str]:
    return {name: text.replace("{n}", str(phase)) for name, text in prompts.items()}
