"""`ac bench`: decode and prefill speed of a setup's server, outside Pi, for comparing server settings.

Each variant restarts the server with changed arguments. Rounds alternate the variant order, because a Mac
slows as it heats: the first runs of a session can be 20% faster than later ones.

A variant is NAME=ARGS. ARGS are appended to the setup's server arguments; `!--flag` removes a flag and its
value. For example, drafting off for a llama.cpp setup: `off=!--spec-type !--spec-draft-n-max`.
"""

from __future__ import annotations

import dataclasses
import json
import shlex
import time
import urllib.request
from pathlib import Path

from . import server
from .config import RESULTS, ROOT, Setup

PROMPTS = ROOT / "bench"


def variant_setup(setup: Setup, spec: str) -> Setup:
    args = list(setup.args)
    for token in shlex.split(spec):
        if token.startswith("!"):
            flag = token[1:]
            if flag in args:
                i = args.index(flag)
                takes_value = i + 1 < len(args) and not args[i + 1].startswith("-")
                del args[i : i + (2 if takes_value else 1)]
        else:
            args.append(token)
    return dataclasses.replace(setup, args=tuple(args))


def request(setup: Setup, text: str, seed: int, max_tokens: int) -> dict:
    body = {
        "model": setup.model_id,
        "messages": [{"role": "user", "content": text}],
        "max_tokens": max_tokens,
        "seed": seed,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    req = urllib.request.Request(
        f"{setup.base_url}/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer local"},
    )
    t0 = time.time()
    first = last = None
    usage = timings = None
    with urllib.request.urlopen(req, timeout=1800) as r:
        for raw in r:
            line = raw.decode().strip()
            if not line.startswith("data:") or line == "data: [DONE]":
                continue
            ev = json.loads(line[5:])
            usage = ev.get("usage") or usage
            timings = ev.get("timings") or timings
            for ch in ev.get("choices") or []:
                d = ch.get("delta") or {}
                if d.get("content") or d.get("reasoning_content") or d.get("reasoning"):
                    now = time.time()
                    first = first or now
                    last = now
    n = (usage or {}).get("completion_tokens", 0)
    rate = (n - 1) / (last - first) if first and last and last > first and n > 1 else 0.0
    return {
        "seed": seed,
        "prompt_tokens": (usage or {}).get("prompt_tokens", 0),
        "completion_tokens": n,
        "ttft": round((first or t0) - t0, 2),
        "decode_tps": round(rate, 2),
        "server_timings": timings,
    }


def bench(
    setup: Setup, variants: dict[str, str], rounds: int = 2, seeds: tuple[int, ...] = (1, 2), max_tokens: int = 800
) -> Path:
    out_dir = RESULTS / "bench" / setup.name / time.strftime("%Y%m%d-%H%M%S")
    out_dir.mkdir(parents=True)
    names = list(variants)
    with (out_dir / "results.jsonl").open("w") as out:
        for rnd in range(rounds):
            for name in names if rnd % 2 == 0 else names[::-1]:
                vs = variant_setup(setup, variants[name])
                server.start(vs, out_dir / f"{name}-r{rnd + 1}.log")
                try:
                    request(vs, "Say hello in five words.", 1, 32)  # warm-up, discarded
                    for prompt in sorted(PROMPTS.glob("*.txt")):
                        for seed in seeds:
                            res = request(vs, prompt.read_text(), seed, max_tokens)
                            res |= {"variant": name, "round": rnd + 1, "prompt": prompt.name}
                            print(json.dumps({k: v for k, v in res.items() if k != "server_timings"}), flush=True)
                            out.write(json.dumps(res) + "\n")
                finally:
                    server.stop()
    return out_dir
