"""`ac table`: the shootout's results table, one column per setup/arm/mode, medians over its runs."""

from __future__ import annotations

import json
import statistics
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path

from .config import RESULTS
from .prompts import STAGES


def load_runs(results: Path = RESULTS) -> list[dict]:
    runs = []
    for meta_file in sorted(results.glob("*/*/*/*/meta.json")):
        d = meta_file.parent
        run = {"dir": d, "meta": json.loads(meta_file.read_text())}
        for name in ("metrics", "check"):
            f = d / f"{name}.json"
            run[name] = json.loads(f.read_text()) if f.exists() else {}
        runs.append(run)
    return runs


def _median(values: list[float | None]) -> float | None:
    present = [v for v in values if v is not None]
    return statistics.median(present) if present else None


def _mmss(seconds: float | None) -> str:
    if seconds is None:
        return "–"
    s = round(seconds)
    return f"{s // 60}:{s % 60:02d}"


def _num(value: float | None) -> str:
    return "–" if value is None else f"{value:,.0f}"


def _k(value: float | None) -> str:
    return "–" if value is None else f"{value / 1000:.0f}K"


def rows_for(runs: list[dict], phases: list[int]) -> list[tuple[str, Callable[[list[dict]], str]]]:
    def stage_secs(phase: int, stage: str) -> Callable[[list[dict]], str]:
        def get(rs: list[dict]) -> str:
            vals = [
                next(
                    (
                        s["seconds"]
                        for s in r["metrics"].get("stages", [])
                        if s["phase"] == phase and s["stage"] == stage
                    ),
                    None,
                )
                for r in rs
            ]
            return _mmss(_median(vals))

        return get

    def total(key: str, fmt: Callable[[float | None], str] = _num) -> Callable[[list[dict]], str]:
        return lambda rs: fmt(_median([r["metrics"].get("total", {}).get(key) for r in rs]))

    def server(key: str, fmt: Callable[[float | None], str] = _num) -> Callable[[list[dict]], str]:
        return lambda rs: fmt(_median([r["metrics"].get("server", {}).get(key) for r in rs]))

    def done(phase: int) -> Callable[[list[dict]], str]:
        def get(rs: list[dict]) -> str:
            ok = sum(1 for r in rs if any(c["phase"] == phase and c["done"] for c in r["check"]))
            return f"{ok}/{len(rs)}"

        return get

    def retried(phase: int) -> Callable[[list[dict]], str]:
        def get(rs: list[dict]) -> str:
            n = sum(
                1
                for r in rs
                if any(s["phase"] == phase and s.get("finish_retried") for s in r["meta"].get("stages", []))
            )
            return f"{n}/{len(rs)}"

        return get

    rows: list[tuple[str, Callable[[list[dict]], str]]] = [("Runs", lambda rs: str(len(rs)))]
    for n in phases:
        prefix = f"P{n} " if len(phases) > 1 else ""
        rows += [(f"{prefix}{stage.capitalize()}", stage_secs(n, stage)) for stage in STAGES if stage != "finish"]
        rows.append(
            (
                f"{prefix}Total (finish left out)",
                lambda rs, n=n: _mmss(
                    _median([r["metrics"].get("phases", {}).get(str(n), {}).get("timed_seconds") for r in rs])
                ),
            )
        )
        rows.append((f"{prefix}Finish", stage_secs(n, "finish")))
        rows.append((f"{prefix}Phase done", done(n)))
        rows.append((f"{prefix}Finish retried", retried(n)))
    rows += [
        ("Compactions", total("compactions")),
        ("Prefill (t/s)", total("prefill_tps")),
        ("Generation (t/s)", total("generation_tps")),
        ("Server prefill (t/s)", server("prefill_tps")),
        ("Server generation (t/s)", server("generation_tps")),
        ("Drafts accepted", server("acceptance", lambda v: "–" if v is None else f"{v:.0%}")),
        ("Turns", total("turns")),
        ("Tool calls", total("tool_calls")),
        ("Failed tool calls", total("failed_tool_calls")),
        ("Output tokens", total("output_tokens", _k)),
    ]
    return rows


def table(setups: list[str] | None = None, mode: str = "p2", results: Path = RESULTS) -> str:
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in load_runs(results):
        m = r["meta"]
        if m["mode"] == mode and (not setups or m["setup"] in setups):
            groups[(m["setup"], m["arm"])].append(r)
    if not groups:
        return f"No runs in {results} for mode {mode}."
    phases = sorted({p for rs in groups.values() for r in rs for p in r["meta"]["phases"]})
    cols = sorted(groups)
    header = "| | " + " | ".join(f"{s} ({a})" for s, a in cols) + " |"
    lines = [header, "|---|" + "---|" * len(cols)]
    for label, get in rows_for([r for rs in groups.values() for r in rs], phases):
        lines.append(f"| {label} | " + " | ".join(get(groups[c]) for c in cols) + " |")
    note = (
        "Medians over each column's runs. Times are m:ss; prefill and generation from the Pi session "
        "(docs/metrics.md), server rows from the server's own log."
    )
    return "\n".join(lines) + "\n\n" + note
