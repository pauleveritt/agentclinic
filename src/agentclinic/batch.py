"""`ac batch`: several runs in a row (an overnight plan), in a balanced order, with cool-down gaps.

A plan file is TOML:

    rounds = 6
    gap_seconds = 300          # cool-down between runs
    [[runs]]
    setup = "qwen4-llamacpp"
    arm = "noext"
    phases = "2"
    [[runs]]
    setup = "mellum-q8-llamacpp"
    arm = "ext"
    phases = "2-4"
"""

from __future__ import annotations

import subprocess
import sys
import time
import tomllib
from pathlib import Path

from .config import load_setup
from .run import parse_phases, run_once


def order(n_items: int, round_index: int) -> list[int]:
    """Round `round_index` of a balanced Latin square (Williams design).

    Over each cycle (n rounds, or 2n for an odd n) every item runs once in every position, and follows every other
    item equally often, so neither a cold first run nor heat from the run before favors one setup.
    """
    base = [0]
    low, high = 1, n_items - 1
    while len(base) < n_items:
        base.append(low)
        low += 1
        if len(base) < n_items:
            base.append(high)
            high -= 1
    cycle = n_items if n_items % 2 == 0 else 2 * n_items
    k = round_index % cycle
    row = [(x + k) % n_items for x in base]
    return row[::-1] if k >= n_items else row


def batch(plan_file: Path, dry_run: bool = False) -> None:
    plan = tomllib.loads(plan_file.read_text())
    items = plan.get("runs")
    if not items:
        raise ValueError(f"{plan_file} has no [[runs]] entries")
    for s in {i["setup"] for i in items}:
        load_setup(s)  # fail early on a typo
    gap = plan.get("gap_seconds", 300)
    first = True
    for rnd in range(plan.get("rounds", 1)):
        for idx in order(len(items), rnd):
            item = items[idx]
            label = f"round {rnd + 1}: {item['setup']} {item['arm']} phases {item.get('phases', '2')}"
            if dry_run:
                print(label)
                continue
            if not first:
                print(f"cooling down {gap}s", flush=True)
                time.sleep(gap)
            first = False
            print(label, flush=True)
            try:
                run_once(
                    load_setup(item["setup"]),
                    item["arm"],
                    parse_phases(str(item.get("phases", "2"))),
                    form=item.get("prompts"),
                    tag=f"r{rnd + 1}",
                )
            except Exception as e:  # one failed run should not end an overnight batch
                print(f"   run failed: {e}", file=sys.stderr, flush=True)


def caffeinated(argv: list[str]) -> int:
    """Re-run this command under `caffeinate -i` so the Mac does not sleep during a batch."""
    return subprocess.call(["caffeinate", "-i", *argv])
