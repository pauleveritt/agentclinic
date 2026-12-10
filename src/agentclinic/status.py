"""`ac status`: what is running now, for a person or an agent checking on a detached run."""

from __future__ import annotations

import json
import time
from pathlib import Path

from . import server
from .config import RESULTS, ROOT

_END = ("DONE in", "TIMED OUT in")


def stage_line(path: Path) -> tuple[str, bool]:
    """The stage's DONE line, or its latest progress line while it runs."""
    lines = [line for line in path.read_text(errors="replace").splitlines() if line.strip()]
    done = next((line for line in lines if line.startswith(_END)), None)
    if done:
        return done, True
    progress = [line for line in lines if line.lstrip().startswith("[") or line.startswith(("PROMPT", "EXTENSION"))]
    return (progress[-1] if progress else "starting").strip()[:160], False


def runs(results: Path = RESULTS) -> tuple[list[Path], list[Path]]:
    """Run folders still in progress (no meta.json yet) and finished ones, oldest first."""
    dirs = sorted((d for d in results.glob("*/*/*/*") if (d / "stages").is_dir()), key=lambda d: d.name)
    return [d for d in dirs if not (d / "meta.json").exists()], [d for d in dirs if (d / "meta.json").exists()]


def status(results: Path = RESULTS) -> str:
    out = []
    state = server.running()
    if state:
        up = time.time() - state["started"]
        out.append(f"Server: {state['setup']} on port {state['port']}, up {up / 60:.0f} min")
    else:
        out.append("Server: none")
    active, finished = runs(results)
    for d in active:
        out.append(f"\nIn progress: {d.relative_to(ROOT)}")
        for f in sorted((d / "stages").glob("*.txt"), key=lambda p: p.stat().st_mtime):
            line, done = stage_line(f)
            out.append(f"  {f.stem:28s} {line if done else 'running: ' + line}")
    if not active:
        out.append("No run in progress.")
    for d in finished[-3:]:
        checks = json.loads((d / "check.json").read_text()) if (d / "check.json").exists() else []
        meta = json.loads((d / "meta.json").read_text())
        verdict = ", ".join(f"phase {c['phase']} {'done' if c['done'] else 'NOT done'}" for c in checks) or "no checks"
        err = f"; error: {meta['error']}" if meta.get("error") else ""
        out.append(f"Finished: {d.relative_to(ROOT)}: {verdict}{err}")
    return "\n".join(out)
