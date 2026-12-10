"""The `ac` command line."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .config import RESULTS, ConfigError, load_setup, server_command, setup_names


def _setup_arg(p: argparse.ArgumentParser, many: bool = False) -> None:
    p.add_argument(
        "setup",
        nargs="+" if many else None,
        choices=setup_names(),
        metavar="SETUP",
        help=f"one of: {', '.join(setup_names())}",
    )


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="ac", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("doctor", help="check this machine and which setups are ready")
    sub.add_parser("status", help="the running server and run, stage by stage, and the latest results")

    p = sub.add_parser("setup", help="install engines and model files, write the isolated Pi home")
    _setup_arg(p, many=True)
    p.add_argument(
        "--use-file",
        action="append",
        default=[],
        metavar="KEY=PATH",
        help="reuse a ds4 model file already on disk, e.g. model=~/ds4/gguf/Qwen4-...gguf",
    )

    p = sub.add_parser("server", help="start, stop or inspect a setup's model server")
    p.add_argument("action", choices=["start", "stop", "status"])
    p.add_argument("setup", nargs="?", choices=setup_names(), metavar="SETUP")
    p.add_argument("--dry-run", action="store_true", help="print the command instead of starting it")

    p = sub.add_parser("run", help="run the shootout prompts on a setup")
    _setup_arg(p)
    p.add_argument("--arm", choices=["noext", "ext"], help="default: the setup's first arm")
    p.add_argument("--prompts", choices=["plain", "skill"], help="default: plain for noext, skill for ext")
    p.add_argument("--phases", default="2", help="2 (default) or 2-4 to continue through Phases 3 and 4")
    p.add_argument("-n", "--runs", type=int, default=1)
    p.add_argument("--gap", type=int, default=300, help="cool-down seconds between runs (default 300)")
    p.add_argument("--no-followups", action="store_true", help="send only the four stage prompts")
    p.add_argument("--stage-timeout", type=int, default=45 * 60, help="seconds before a stage is stopped")

    p = sub.add_parser("batch", help="run a plan file of setups, in a balanced order, with cool-downs")
    p.add_argument("plan", type=Path)
    p.add_argument("--dry-run", action="store_true", help="print the order without running")

    p = sub.add_parser("check", help="re-grade a run's phases from its saved work bundle")
    p.add_argument("run_dir", type=Path)

    p = sub.add_parser("metrics", help="recompute and print a run's metrics")
    p.add_argument("run_dir", type=Path, nargs="+")

    p = sub.add_parser("table", help="print the results table (Markdown)")
    p.add_argument("--setup", action="append", dest="setups", choices=setup_names(), metavar="SETUP")
    p.add_argument("--mode", default="p2", help="p2 (default) or p2-4")

    p = sub.add_parser("bench", help="server speed outside Pi, comparing argument variants")
    _setup_arg(p)
    p.add_argument(
        "--variant",
        action="append",
        default=[],
        metavar="NAME=ARGS",
        help="e.g. off='!--spec-type !--spec-draft-n-max'; the unchanged setup is always 'as-set'",
    )
    p.add_argument("--rounds", type=int, default=2)
    p.add_argument("--max-tokens", type=int, default=800)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return dispatch(args)
    except (ConfigError, RuntimeError, ValueError) as e:
        print(f"ac: {e}", file=sys.stderr)
        return 1


def dispatch(args: argparse.Namespace) -> int:
    if args.cmd == "doctor":
        from .doctor import doctor

        return doctor()

    if args.cmd == "status":
        from .status import status

        print(status())
        return 0

    if args.cmd == "setup":
        from .install import setup

        links = dict(item.split("=", 1) for item in args.use_file)
        setup(args.setup, {k: Path(os.path.expanduser(v)) for k, v in links.items()})
        return 0

    if args.cmd == "server":
        from . import server

        if args.action == "stop":
            server.stop()
            return 0
        if args.action == "status":
            print(json.dumps(server.running(), indent=2) if server.running() else "no server running")
            return 0
        if not args.setup:
            raise ValueError("server start needs a SETUP")
        setup = load_setup(args.setup)
        if args.dry_run:
            argv, cwd = server_command(setup, require_files=False)
            print(json.dumps({"cwd": str(cwd) if cwd else None, "argv": argv}, indent=2))
            return 0
        log = Path(".cache") / "logs" / f"{setup.name}.log"
        state = server.start(setup, log.resolve())
        print(
            f"{setup.name} ready on {setup.base_url} after {state['ready_seconds']}s; log {log}\n"
            "stop with: ac server stop"
        )
        return 0

    if args.cmd == "run":
        import time

        from .run import parse_phases, run_once

        setup = load_setup(args.setup)
        arm = args.arm or setup.arms[0]
        for i in range(args.runs):
            if i:
                print(f"cooling down {args.gap}s", flush=True)
                time.sleep(args.gap)
            run_once(
                setup,
                arm,
                parse_phases(args.phases),
                form=args.prompts,
                followups=not args.no_followups,
                timeout=args.stage_timeout,
            )
        return 0

    if args.cmd == "batch":
        from .batch import batch

        batch(args.plan, dry_run=args.dry_run)
        return 0

    if args.cmd == "check":
        from .check import regrade

        print(json.dumps(regrade(args.run_dir), indent=2))
        return 0

    if args.cmd == "metrics":
        from .metrics import run_metrics

        for d in args.run_dir:
            meta = json.loads((d / "meta.json").read_text())
            m = run_metrics(d / "session.jsonl", meta["stages"], d / "server.log")
            (d / "metrics.json").write_text(json.dumps(m, indent=2) + "\n")
            print(json.dumps({"run": str(d), "total": m["total"], "server": m.get("server")}, indent=2))
        return 0

    if args.cmd == "table":
        from .table import table

        print(table(args.setups, args.mode, RESULTS))
        return 0

    if args.cmd == "bench":
        from .bench import bench

        variants = {"as-set": ""} | dict(v.split("=", 1) for v in args.variant)
        out = bench(load_setup(args.setup), variants, rounds=args.rounds, max_tokens=args.max_tokens)
        print(f"saved {out}")
        return 0

    raise AssertionError(args.cmd)


if __name__ == "__main__":
    sys.exit(main())
