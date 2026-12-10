"""`ac run`: one shootout run from a fresh copy of the starter, with its artifacts saved under results/."""

from __future__ import annotations

import getpass
import hashlib
import json
import platform
import re
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path

from . import check, metrics, pihome, prompts, server
from .config import ARM_PROMPTS, RESULTS, ROOT, SETUPS, STARTER, WORK, Setup, work_env
from .driver import Pi, StageResult
from .install import SUPERPOWERS, superpowers_package

STAGE_TIMEOUT = 45 * 60  # a stage that runs longer is stopped (a hung live server, or a loop)
CONTINUES = 3


def _git(work: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=work, capture_output=True, text=True, check=True).stdout.strip()


def machine() -> dict:
    def sysctl(key: str) -> str:
        return subprocess.run(["sysctl", "-n", key], capture_output=True, text=True).stdout.strip()

    power = subprocess.run(["pmset", "-g"], capture_output=True, text=True).stdout
    low_power = next((line.split()[-1] for line in power.splitlines() if "lowpowermode" in line), None)
    return {
        "chip": sysctl("machdep.cpu.brand_string"),
        "memory_gb": round(int(sysctl("hw.memsize") or 0) / 2**30),
        "macos": platform.mac_ver()[0],
        "low_power_mode": low_power,
    }


def versions(setup: Setup) -> dict:
    def out(cmd: list[str]) -> str:
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        except OSError, subprocess.TimeoutExpired:
            return ""
        return (r.stdout + r.stderr).strip().splitlines()[0] if (r.stdout + r.stderr).strip() else ""

    binary = setup.engine.server_path()
    return {
        "pi": out([str(pihome.PI_BIN), "--version"]),
        "engine": setup.engine.version or setup.engine.commit,
        "server_version": out([str(binary), "--version"]) if binary and setup.engine.kind == "release" else "",
        "superpowers": superpowers_package(),
        "files": {k: {"repo": f.repo, "revision": f.revision, "path": f.path} for k, f in setup.files.items()},
        "agentclinic": subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True
        ).stdout.strip(),
    }


def prepare(work: Path, setup: Setup, arm: str) -> str:
    """Copy the starter, write the run's Pi settings, install its Python env, and commit the starting point."""
    if work.exists():
        raise RuntimeError(f"{work} already exists")
    shutil.copytree(STARTER, work, ignore=shutil.ignore_patterns("node_modules", ".venv", "__pycache__"))
    (work / ".pi" / "settings.json").write_text(json.dumps(pihome.run_settings(setup, arm), indent=2) + "\n")
    (work / ".pi" / "project.json").write_text(json.dumps(pihome.run_project(setup), indent=2) + "\n")
    if SUPERPOWERS.exists():
        shutil.copytree(SUPERPOWERS, work / ".pi" / "git" / "github.com" / "obra" / "superpowers", symlinks=True)
    subprocess.run(["uv", "sync", "--frozen", "-q"], cwd=work, check=True, env=work_env())
    _git(work, "init", "-q", "-b", "dev")
    # The model's own commits use this too, so bundles carry no one's name or email.
    _git(work, "config", "user.name", GIT_IDENTITY[0])
    _git(work, "config", "user.email", GIT_IDENTITY[1])
    _git(work, "add", "-A")
    _git(work, "commit", "-q", "-m", "AgentClinic starter: Phase 1 done")
    _git(work, "switch", "-q", "-c", "agentclinic-run")
    return _git(work, "rev-parse", "HEAD")


def run_skills(work: Path) -> list[Path]:
    """The skill folders a run loads: the pinned Superpowers and the starter's own skills, nothing global."""
    return [work / ".pi" / "git" / "github.com" / "obra" / "superpowers" / "skills", work / ".pi" / "skills"]


def kill_leftovers(work: Path) -> list[str]:
    """Stop processes the model left running in the work folder (a live server, a watcher)."""
    found = subprocess.run(["pgrep", "-fl", str(work)], capture_output=True, text=True).stdout.splitlines()
    if found:
        subprocess.run(["pkill", "-f", str(work)], capture_output=True)
    for port in (8000, 5000):
        pids = subprocess.run(
            ["lsof", "-ti", f"TCP:{port}", "-sTCP:LISTEN"], capture_output=True, text=True
        ).stdout.split()
        for pid in pids:
            cwd = subprocess.run(["lsof", "-a", "-p", pid, "-d", "cwd", "-Fn"], capture_output=True, text=True).stdout
            if str(work) in cwd:
                subprocess.run(["kill", pid])
                found.append(f"{pid} listening on {port}")
    return found


def scrub(text: str) -> str:
    """Remove what identifies the machine's owner: home paths, and the login name (e.g. in `ls -l` output)."""
    text = text.replace(str(ROOT), "<agentclinic>").replace(str(Path.home()), "~")
    return re.sub(rf"\b{re.escape(getpass.getuser())}\b", "user", text)


GIT_IDENTITY = ("agentclinic", "agentclinic@example.invalid")


def snapshot(work: Path) -> bool:
    """Commit whatever the model left uncommitted on a separate branch, so the bundle holds the final state."""
    if not _git(work, "status", "--porcelain"):
        return False
    _git(work, "switch", "-q", "-c", "agentclinic-final")
    _git(work, "add", "-A")
    _git(work, "commit", "-q", "-m", "agentclinic: files left uncommitted at the end of the run")
    return True


def _stage(pi: Pi, text: str, out_dir: Path, name: str, timeout: float) -> StageResult:
    with (out_dir / f"{name}.txt").open("w") as out:
        return pi.prompt(text, out, timeout=timeout)


def run_phases(
    pi: Pi,
    work: Path,
    p: dict[str, str],
    phases: list[int],
    out_dir: Path,
    start_commit: str,
    followups: bool,
    timeout: float,
    stages: list[dict] | None = None,
    checks: list[dict] | None = None,
) -> tuple[list[dict], list[dict]]:
    stages = [] if stages is None else stages
    checks = [] if checks is None else checks
    for n in phases:
        pp = prompts.for_phase(p, n)
        before = check.doc_files(work)
        for stage in prompts.STAGES:
            docs_before = check.doc_files(work)
            res = _stage(pi, pp[stage], out_dir, f"{n}-{stage}", timeout)
            sends = [res]
            if followups and stage == "design" and not res.timed_out:
                saved = any(d.startswith(check.SPECS) for d in check.doc_files(work) - docs_before)
                if not saved and "?" in res.last_reply:
                    sends.append(_stage(pi, pp["skip-questions"], out_dir, f"{n}-{stage}-skip-questions", timeout))
            k = 0
            while followups and k < CONTINUES and sends[-1].needs_continue() and not sends[-1].timed_out:
                k += 1
                sends.append(_stage(pi, pp["continue"], out_dir, f"{n}-{stage}-continue{k}", timeout))
            finish_retried = False
            if (
                followups
                and stage == "finish"
                and sends[0].handled_by_extension
                and not sends[-1].timed_out
                and not check.roadmap_done(work, n)
            ):
                # The extensions' finish check refused, and its message (what is missing) is in the model's
                # context. As a person would, let the model act on it once, then send the finish prompt again.
                finish_retried = True
                sends.append(_stage(pi, pp["continue"], out_dir, f"{n}-finish-refused-continue", timeout))
                if not sends[-1].timed_out:
                    sends.append(_stage(pi, pp["finish"], out_dir, f"{n}-finish-again", timeout))
            stages.append(
                {
                    "phase": n,
                    "stage": stage,
                    "start": sends[0].start,
                    "end": sends[-1].end,
                    "prompts": [s.prompt for s in sends],
                    "timed_out": any(s.timed_out for s in sends),
                    "turns": sum(s.turns for s in sends),
                    "model_errors": [e for s in sends for e in s.model_errors],
                    "finish_retried": finish_retried,
                }
            )
            if stages[-1]["timed_out"]:
                break
        leftovers = kill_leftovers(work)
        c = check.check_phase(work, n, sorted(check.doc_files(work) - before), start_commit)
        checks.append({**c.to_dict(), "leftover_processes": leftovers})
        print(
            f"  phase {n}: {'done' if c.done else 'NOT done'}"
            f" (roadmap {c.roadmap_done}, pytest {c.pytest_summary!r}, missing tests {c.missing_tests})",
            flush=True,
        )
        if not c.done or stages[-1]["timed_out"]:
            break
    return stages, checks


def run_once(
    setup: Setup,
    arm: str,
    phases: list[int],
    form: str | None = None,
    followups: bool = True,
    timeout: float = STAGE_TIMEOUT,
    tag: str = "",
) -> Path:
    form = form or ARM_PROMPTS[arm]
    mode = f"p{phases[0]}" if len(phases) == 1 else f"p{phases[0]}-{phases[-1]}"
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S") + (f"-{tag}" if tag else "")
    out_dir = RESULTS / setup.name / arm / mode / run_id
    stage_dir = out_dir / "stages"
    stage_dir.mkdir(parents=True)
    work = WORK / f"{setup.name}-{arm}-{mode}-{run_id}"
    print(f"== {setup.name} {arm} {mode} {run_id}", flush=True)

    start_commit = prepare(work, setup, arm)
    meta: dict = {
        "run_id": run_id,
        "setup": setup.name,
        "arm": arm,
        "mode": mode,
        "phases": phases,
        "prompts": form,
        "followups": followups,
        "stage_timeout": timeout,
        "setup_sha256": hashlib.sha256((SETUPS / f"{setup.name}.toml").read_bytes()).hexdigest(),
        "machine": machine(),
        "versions": versions(setup),
        "work": scrub(str(work)),
        "start_commit": start_commit,
    }
    server_log = out_dir / "server.log"
    state = server.start(setup, server_log)
    meta["server"] = {"argv": [scrub(a) for a in state["argv"]], "ready_seconds": state.get("ready_seconds")}
    session_id = f"{setup.name}-{arm}-{mode}-{run_id}"
    # Raw RPC events stay with the work folder (large, and the session file holds the same conversation).
    pi = Pi(
        work,
        session_id,
        setup.provider,
        setup.model_id,
        events=work.with_name(work.name + ".events.jsonl"),
        skills=run_skills(work),
    )
    with (out_dir / "pi-check.txt").open("w") as out:
        meta["skills"] = pi.loaded_skills(out)
    meta["started"] = time.time()
    stages: list[dict] = []
    checks: list[dict] = []
    error: BaseException | None = None
    try:
        run_phases(pi, work, prompts.load(form), phases, stage_dir, start_commit, followups, timeout, stages, checks)
    except BaseException as e:  # save what the run got to, then re-raise
        error = e
        meta["error"] = f"{type(e).__name__}: {e}"
    finally:
        meta["ended"] = time.time()
        try:
            server.stop()
        except Exception as e:
            meta["stop_error"] = f"{type(e).__name__}: {e}"
        kill_leftovers(work)
    meta["stages"] = stages
    meta["dev_moved"] = _git(work, "rev-parse", "dev") != start_commit
    sessions = list(pihome.session_dir(work).glob(f"*{session_id}*.jsonl")) or list(
        (pihome.PI_HOME / "sessions").rglob(f"*{session_id}*.jsonl")
    )
    session = out_dir / "session.jsonl"
    session.write_text(scrub(sessions[0].read_text()) if sessions else "")
    server_log.write_text(scrub(server_log.read_text(errors="replace")))
    for f in [*stage_dir.glob("*.txt"), out_dir / "pi-check.txt"]:
        if f.exists():
            f.write_text(scrub(f.read_text(errors="replace")))
    meta["snapshot"] = snapshot(work)
    _git(work, "bundle", "create", str(out_dir / "work.bundle"), "--all")
    (out_dir / "meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    (out_dir / "check.json").write_text(json.dumps(checks, indent=2) + "\n")
    m = metrics.run_metrics(session, stages, server_log) if sessions else {}
    (out_dir / "metrics.json").write_text(json.dumps(m, indent=2) + "\n")
    print(f"   saved {out_dir.relative_to(ROOT)}", flush=True)
    if error:
        raise error
    return out_dir


def parse_phases(text: str) -> list[int]:
    if "-" in text:
        a, b = (int(x) for x in text.split("-"))
        return list(range(a, b + 1))
    return [int(text)]
