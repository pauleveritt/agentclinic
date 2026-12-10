"""Telemetry from a run: the Pi session file (what the agent did) and the server log (how fast the model ran).

Definitions are documented in docs/metrics.md. The session-based rates follow the thresholds the shootout has
always used, so new tables stay comparable with the old ones.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

GEN_MIN_OUTPUT = 300  # a reply counts toward generation speed with at least this much output...
GEN_MAX_NEW_INPUT = 1500  # ...and little new input to read first
PREFILL_MIN_NEW_INPUT = 4000  # a reply counts toward prefill speed with at least this much new input...
PREFILL_MAX_OUTPUT = 200  # ...and little output


def _stamp(record: dict) -> float | None:
    t = record.get("timestamp")
    if isinstance(t, str):
        return datetime.fromisoformat(t.replace("Z", "+00:00")).timestamp()
    if isinstance(t, (int, float)):
        return t / 1000 if t > 1e12 else float(t)
    return None


@dataclass
class Window:
    """Totals over one span of the session (a stage, a phase or the whole run)."""

    seconds: float = 0.0
    turns: int = 0
    tool_calls: int = 0
    failed_tool_calls: int = 0
    output_tokens: int = 0
    new_input_tokens: int = 0
    compactions: int = 0
    largest_context: int = 0
    gen_tokens: int = 0
    gen_seconds: float = 0.0
    prefill_tokens: int = 0
    prefill_seconds: float = 0.0

    @property
    def generation_tps(self) -> float | None:
        return self.gen_tokens / self.gen_seconds if self.gen_seconds else None

    @property
    def prefill_tps(self) -> float | None:
        return self.prefill_tokens / self.prefill_seconds if self.prefill_seconds else None

    def to_dict(self) -> dict:
        return {**asdict(self), "generation_tps": self.generation_tps, "prefill_tps": self.prefill_tps}


def read_session(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def session_window(records: list[dict], start: float | None = None, end: float | None = None) -> Window:
    """Totals for the records timestamped in [start, end). The gap before an assistant reply is its time."""
    w = Window()
    cache_split = any((r.get("message") or {}).get("usage", {}).get("cacheRead") for r in records)
    prev = None
    for r in records:
        t = _stamp(r)
        inside = t is not None and (start is None or t >= start) and (end is None or t < end)
        m = r.get("message") or {}
        if inside and r.get("type") == "compaction":
            w.compactions += 1
        if inside and m.get("role") == "assistant":
            u = m.get("usage") or {}
            out = u.get("output", 0)
            new = u.get("input", 0) + u.get("cacheWrite", 0)
            w.turns += 1
            w.output_tokens += out
            w.new_input_tokens += new
            w.largest_context = max(w.largest_context, new + u.get("cacheRead", 0) + out)
            w.tool_calls += sum(1 for part in m.get("content") or [] if part.get("type") == "toolCall")
            dt = t - prev if prev is not None else None
            if dt and dt > 0:
                # Without a cache split (e.g. LM Studio) every reply reports its whole prompt as new input,
                # so the new-input limit would exclude everything; generation then includes some reading time.
                if out >= GEN_MIN_OUTPUT and (new < GEN_MAX_NEW_INPUT or not cache_split):
                    w.gen_tokens += out
                    w.gen_seconds += dt
                if cache_split and new >= PREFILL_MIN_NEW_INPUT and out < PREFILL_MAX_OUTPUT:
                    w.prefill_tokens += new
                    w.prefill_seconds += dt
        if inside and m.get("role") == "toolResult" and m.get("isError"):
            w.failed_tool_calls += 1
        if t is not None:
            prev = t
    if start is not None and end is not None:
        w.seconds = end - start
    else:
        stamps = [t for r in records if (t := _stamp(r)) is not None]
        w.seconds = stamps[-1] - stamps[0] if stamps else 0.0
    return w


@dataclass
class ServerRates:
    prefill_tokens: int = 0
    prefill_seconds: float = 0.0
    gen_tokens: int = 0
    gen_seconds: float = 0.0
    drafted: int = 0
    accepted: int = 0
    requests: int = 0
    first_requests: list[dict] = field(default_factory=list)

    @property
    def prefill_tps(self) -> float | None:
        return self.prefill_tokens / self.prefill_seconds if self.prefill_seconds else None

    @property
    def generation_tps(self) -> float | None:
        return self.gen_tokens / self.gen_seconds if self.gen_seconds else None

    @property
    def acceptance(self) -> float | None:
        return self.accepted / self.drafted if self.drafted else None

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("first_requests")
        return {
            **d,
            "prefill_tps": self.prefill_tps,
            "generation_tps": self.generation_tps,
            "acceptance": self.acceptance,
        }


_LLAMA = re.compile(r"(?P<kind>prompt eval|eval) time =\s*(?P<ms>[\d.]+) ms /\s*(?P<n>\d+) tokens")
_DRAFT = re.compile(r"draft acceptance = [\d.]+ \(\s*(?P<a>\d+) accepted /\s*(?P<g>\d+) generated\)")
_DS4_PREFILL = re.compile(r"prefill chunk (?P<done>\d+)/(?P<total>\d+) \(100\.0%\).* (?P<s>[\d.]+)s$")
_DS4_DECODE = re.compile(r"gen=(?P<gen>\d+) .*decoding .* (?P<s>[\d.]+)s$")


def server_rates(log: str) -> ServerRates:
    """Server-side prefill and generation speed: llama.cpp's print_timing lines, or ds4's progress lines."""
    r = ServerRates()
    last_decode = None
    for line in log.splitlines():
        if m := _LLAMA.search(line):
            if m["kind"] == "prompt eval":
                r.prefill_tokens += int(m["n"])
                r.prefill_seconds += float(m["ms"]) / 1000
                r.requests += 1
            else:
                r.gen_tokens += int(m["n"])
                r.gen_seconds += float(m["ms"]) / 1000
        elif m := _DRAFT.search(line):
            r.accepted += int(m["a"])
            r.drafted += int(m["g"])
        elif m := _DS4_PREFILL.search(line):
            r.prefill_tokens += int(m["total"])
            r.prefill_seconds += float(m["s"])
        elif m := _DS4_DECODE.search(line):
            last_decode = (int(m["gen"]), float(m["s"]))
        elif "finish=" in line and "ds4-server" in line:
            r.requests += 1
            if last_decode:
                r.gen_tokens += last_decode[0]
                r.gen_seconds += last_decode[1]
            last_decode = None
    return r


def run_metrics(session: Path, stages: list[dict], server_log: Path | None = None) -> dict:
    """Metrics for a run: per stage, per phase, the timed total (finish excluded) and the server's rates.

    stages: [{"phase": 2, "stage": "design", "start": <epoch>, "end": <epoch>}, ...] from the run's meta.json.
    """
    records = read_session(session)
    out: dict = {"stages": [], "phases": {}}
    for s in stages:
        w = session_window(records, s["start"], s["end"])
        w.seconds = s["end"] - s["start"]
        out["stages"].append({"phase": s["phase"], "stage": s["stage"], **w.to_dict()})
    for phase in sorted({s["phase"] for s in stages}):
        ps = [s for s in stages if s["phase"] == phase]
        timed = [s for s in ps if s["stage"] != "finish"]
        whole = session_window(records, min(s["start"] for s in ps), max(s["end"] for s in ps))
        whole.seconds = sum(s["end"] - s["start"] for s in ps)
        out["phases"][str(phase)] = {
            **whole.to_dict(),
            "timed_seconds": sum(s["end"] - s["start"] for s in timed),
            "finish_seconds": sum(s["end"] - s["start"] for s in ps if s["stage"] == "finish"),
        }
    total = session_window(records)
    out["total"] = {
        **total.to_dict(),
        "seconds": sum(s["end"] - s["start"] for s in stages),
        "timed_seconds": sum(s["end"] - s["start"] for s in stages if s["stage"] != "finish"),
    }
    if server_log and server_log.exists():
        out["server"] = server_rates(server_log.read_text(errors="replace")).to_dict()
    return out
