"""`ac server`: start, wait for and stop a setup's model server. One server at a time, tracked by a pid file."""

from __future__ import annotations

import contextlib
import json
import os
import signal
import subprocess
import time
import urllib.request
from pathlib import Path

from .config import CACHE, Setup, server_command

STATE = CACHE / "server.json"


def _get(url: str, timeout: float = 2) -> dict | None:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read() or b"{}")
    except OSError, ValueError:
        return None


def ready(setup: Setup) -> bool:
    """The server answers and lists the setup's model id."""
    data = _get(f"{setup.base_url}/models")
    return bool(data) and any(m.get("id") == setup.model_id for m in data.get("data", []))


def alive(pid: int) -> bool:
    """Whether pid still runs. A server this process started stays a zombie until reaped, so reap it first."""
    try:
        done, _ = os.waitpid(pid, os.WNOHANG)
        if done == pid:
            return False
    except ChildProcessError:
        pass  # not our child: started by an earlier `ac server start`
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def running() -> dict | None:
    if not STATE.exists():
        return None
    state = json.loads(STATE.read_text())
    if not alive(state["pid"]):
        STATE.unlink()
        return None
    return state


def port_in_use(port: int) -> bool:
    return subprocess.run(["lsof", "-ti", f"TCP:{port}", "-sTCP:LISTEN"], capture_output=True).returncode == 0


def _signal_group(pid: int, sig: int) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(pid, sig)


def stop(timeout: float = 60) -> None:
    state = running()
    if not state:
        return
    _signal_group(state["pid"], signal.SIGTERM)
    deadline = time.time() + timeout
    while alive(state["pid"]) and time.time() < deadline:
        time.sleep(0.5)
    if alive(state["pid"]):
        _signal_group(state["pid"], signal.SIGKILL)
    while port_in_use(state["port"]) and time.time() < deadline + 10:
        time.sleep(0.5)
    STATE.unlink(missing_ok=True)


def start(setup: Setup, log: Path, timeout: float = 900) -> dict:
    """Start the server fresh (stopping any other first), log to `log`, and wait until it lists the model."""
    stop()
    if port_in_use(setup.port):
        raise RuntimeError(f"port {setup.port} is taken by a process agentclinic did not start; stop it first")
    argv, cwd = server_command(setup)
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("ab") as out:
        out.write(f"$ {' '.join(argv)}\n".encode())
        out.flush()
        proc = subprocess.Popen(argv, cwd=cwd, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
    state = {
        "setup": setup.name,
        "pid": proc.pid,
        "port": setup.port,
        "log": str(log),
        "argv": argv,
        "started": time.time(),
    }
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=2))
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc.poll() is not None:
            STATE.unlink(missing_ok=True)
            raise RuntimeError(f"{setup.name} server exited with {proc.returncode}; see {log}")
        if ready(setup):
            state["ready_seconds"] = round(time.time() - state["started"], 1)
            STATE.write_text(json.dumps(state, indent=2))
            return state
        time.sleep(2)
    stop()
    raise RuntimeError(f"{setup.name} server not ready after {timeout:.0f}s; see {log}")
