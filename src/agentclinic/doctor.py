"""`ac doctor`: what this machine has, and which setups are ready to run."""

from __future__ import annotations

import shutil
import subprocess

from . import pihome, server
from .config import file_path, load_setups
from .run import machine


def _version(cmd: list[str]) -> str:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    except OSError, subprocess.TimeoutExpired:
        return "missing"
    text = (r.stdout + r.stderr).strip()
    return text.splitlines()[0] if text else "missing"


def doctor() -> int:
    m = machine()
    print(f"Machine: {m['chip']}, {m['memory_gb']} GB, macOS {m['macos']}")
    if m["low_power_mode"] == "1":
        print("  WARNING: Low Power Mode is on; it throttles inference hard (System Settings > Battery).")
    free = shutil.disk_usage(pihome.ROOT).free / 1e9
    print(f"Free disk: {free:.0f} GB")
    for name, cmd in (
        ("uv", ["uv", "--version"]),
        ("node", ["node", "--version"]),
        ("just", ["just", "--version"]),
        ("git", ["git", "--version"]),
        ("Pi (repo-local)", [str(pihome.PI_BIN), "--version"]),
    ):
        print(f"{name}: {_version(cmd)}")
    if not pihome.PI_BIN.exists():
        print("  Run `npm ci` (or `ac setup`) to install the pinned Pi.")
    print(f"Pi home: {'written' if (pihome.PI_HOME / 'models.json').exists() else 'missing; run ac setup'}")
    state = server.running()
    print(f"Server running: {state['setup'] + ' on port ' + str(state['port']) if state else 'none'}")
    print("\nSetups:")
    for s in load_setups():
        engine = "installed" if s.engine.server_path() else "not installed"
        missing = [k for k in s.files if file_path(s, k) is None]
        to_get = sum(s.files[k].size_gb for k in missing)
        fits = "" if m["memory_gb"] >= s.memory_gb else f"  (needs about {s.memory_gb:g} GB of memory)"
        files = f"{len(missing)} model file(s) to download ({to_get:.1f} GB)" if missing else "model files cached"
        state = "ready" if engine == "installed" and not missing else f"engine {engine}, {files}"
        print(f"  {s.name:22s} {state}{fits}")
        print(f"  {'':22s} {s.title}; arms {', '.join(s.arms)}")
    return 0
