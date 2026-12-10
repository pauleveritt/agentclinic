"""Load the setup and engine definitions in setups/ and resolve them to files, commands and Pi entries."""

from __future__ import annotations

import os
import subprocess
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(os.environ.get("AGENTCLINIC_ROOT") or Path(__file__).resolve().parents[2])
SETUPS = ROOT / "setups"
CACHE = ROOT / ".cache"
ENGINES_DIR = CACHE / "engines"
PI_HOME = ROOT / ".pi-home"
WORK = ROOT / "work"
RESULTS = ROOT / "results"
STARTER = ROOT / "starter"
ARMS = ROOT / "pi" / "arms"
PROMPTS = ROOT / "prompts"

ARM_PROMPTS = {"noext": "plain", "ext": "skill"}


def work_env() -> dict[str, str]:
    """The environment for anything run in a work folder: without this repo's own virtualenv.

    `uv run ac` exports VIRTUAL_ENV; passed on, every `uv run` the model makes in the work folder warns about it.
    """
    env = dict(os.environ)
    for key in ("VIRTUAL_ENV", "VIRTUAL_ENV_PROMPT", "UV_PROJECT_ENVIRONMENT", "PYTHONPATH"):
        env.pop(key, None)
    return env


class ConfigError(Exception):
    """A setup, engine or file that cannot be used as described."""


@dataclass(frozen=True)
class FileSpec:
    key: str
    path: str
    size_gb: float
    repo: str | None = None
    revision: str | None = None
    ds4_target: str | None = None


@dataclass(frozen=True)
class Engine:
    name: str
    title: str
    kind: str
    server: str
    version: str | None = None
    url: str | None = None
    repo: str | None = None
    commit: str | None = None
    build: tuple[str, ...] = ()
    version_check: str | None = None

    @property
    def dir(self) -> Path:
        return ENGINES_DIR / self.name

    def server_path(self) -> Path | None:
        """The server binary inside the installed engine, or None when not installed."""
        if not self.dir.exists():
            return None
        direct = self.dir / self.server
        if direct.is_file():
            return direct
        found = sorted(p for p in self.dir.rglob(self.server) if p.is_file() and os.access(p, os.X_OK))
        return found[0] if found else None


@dataclass(frozen=True)
class Setup:
    name: str
    title: str
    arms: tuple[str, ...]
    memory_gb: float
    engine: Engine
    port: int
    args: tuple[str, ...]
    cwd: str | None
    files: dict[str, FileSpec]
    pi: dict[str, Any] = field(default_factory=dict)

    @property
    def provider(self) -> str:
        return self.pi["provider"]

    @property
    def model_id(self) -> str:
        return self.pi["model_id"]

    @property
    def thinking(self) -> str:
        return self.pi["thinking"]

    @property
    def context_window(self) -> int:
        return int(self.pi["context_window"])

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/v1"

    def download_gb(self) -> float:
        return sum(f.size_gb for f in self.files.values())


def load_engines() -> dict[str, Engine]:
    data = tomllib.loads((SETUPS / "engines.toml").read_text())
    engines = {}
    for name, d in data.items():
        engines[name] = Engine(
            name=name,
            title=d["title"],
            kind=d["kind"],
            server=d["server"],
            version=d.get("version"),
            url=d.get("url"),
            repo=d.get("repo"),
            commit=d.get("commit"),
            build=tuple(d.get("build", ())),
            version_check=d.get("version_check"),
        )
    return engines


def setup_names() -> list[str]:
    return sorted(p.stem for p in SETUPS.glob("*.toml") if p.stem != "engines")


def load_setup(name: str) -> Setup:
    path = SETUPS / f"{name}.toml"
    if not path.exists():
        raise ConfigError(f"no setup named {name!r}; choose from: {', '.join(setup_names())}")
    d = tomllib.loads(path.read_text())
    engines = load_engines()
    server = d["server"]
    if server["engine"] not in engines:
        raise ConfigError(f"{name}: unknown engine {server['engine']!r}")
    files = {key: FileSpec(key=key, **spec) for key, spec in d.get("files", {}).items()}
    return Setup(
        name=name,
        title=d["title"],
        arms=tuple(d.get("arms", ("noext",))),
        memory_gb=float(d.get("memory_gb", 0)),
        engine=engines[server["engine"]],
        port=int(server["port"]),
        args=tuple(server["args"]),
        cwd=server.get("cwd"),
        files=files,
        pi=d["pi"],
    )


def load_setups(names: list[str] | None = None) -> list[Setup]:
    return [load_setup(n) for n in (names or setup_names())]


def hf_cache_path(spec: FileSpec) -> Path | None:
    """The file's path in the Hugging Face cache, or None when it has not been downloaded."""
    from huggingface_hub import try_to_load_from_cache

    assert spec.repo
    found = try_to_load_from_cache(spec.repo, spec.path, revision=spec.revision)
    return Path(found) if isinstance(found, str) else None


def file_path(setup: Setup, key: str) -> Path | None:
    spec = setup.files[key]
    if spec.ds4_target:
        p = setup.engine.dir / spec.path
        return p if p.exists() else None
    return hf_cache_path(spec)


def machine_memory_gib() -> int:
    """This Mac's memory in GiB (AGENTCLINIC_MEMORY_GIB overrides it, for tests)."""
    if override := os.environ.get("AGENTCLINIC_MEMORY_GIB"):
        return int(override)
    out = subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout.strip()
    return round(int(out or 0) / 2**30)


def _lock_gib(keep_free: int) -> str:
    """{lock_gb:KEEP}: lock all but KEEP GiB, so every Mac leaves the same memory for macOS and its file cache.

    Empty when the Mac has no more than KEEP GiB: it is already the small machine being simulated.
    """
    lock = machine_memory_gib() - keep_free
    return f"{lock}GB" if lock > 0 else ""


def server_command(setup: Setup, *, require_files: bool = True) -> tuple[list[str], Path | None]:
    """The argv and working directory that start this setup's server.

    With require_files=False, files and binaries that are not installed yet are shown as placeholders,
    so `ac server start --dry-run` works before `ac setup`.
    """
    binary = setup.engine.server_path()
    if binary is None:
        if require_files:
            raise ConfigError(f"{setup.engine.name} is not installed; run: ac setup {setup.name}")
        binary = setup.engine.dir / setup.engine.server

    def resolve(token: str) -> str:
        out = token.replace("{port}", str(setup.port)).replace("{model_id}", setup.model_id)
        out = out.replace("{engine_dir}", str(setup.engine.dir))
        if out.startswith("{lock_gb:") and out.endswith("}"):
            return _lock_gib(int(out[len("{lock_gb:") : -1]))
        while "{file:" in out:
            start = out.index("{file:")
            end = out.index("}", start)
            key = out[start + 6 : end]
            if key not in setup.files:
                raise ConfigError(f"{setup.name}: argument names unknown file {key!r}")
            path = file_path(setup, key)
            if path is None:
                if require_files:
                    raise ConfigError(
                        f"{setup.name}: {setup.files[key].path} is not downloaded; run: ac setup {setup.name}"
                    )
                path = Path(f"<{setup.files[key].path}>")
            out = out[:start] + str(path) + out[end + 1 :]
        return out

    argv = [str(binary)]
    for token in setup.args:
        value = resolve(token)
        if value == "" and token.startswith("{lock_gb:"):
            argv.pop()  # no lock needed: drop the flag that takes it
        else:
            argv.append(value)
    cwd = Path(resolve(setup.cwd)) if setup.cwd else None
    return argv, cwd
