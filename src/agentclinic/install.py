"""`ac setup`: install the pinned engine and model files a setup needs, then write the isolated Pi home."""

from __future__ import annotations

import json
import shutil
import subprocess
import tarfile
import urllib.request
from pathlib import Path

from . import pihome
from .config import ARMS, CACHE, Engine, FileSpec, Setup, file_path, load_setups

DOWNLOADS = CACHE / "downloads"
SUPERPOWERS = CACHE / "superpowers"


def say(msg: str) -> None:
    print(msg, flush=True)


def _run(cmd: list[str], cwd: Path | None = None) -> None:
    say(f"  $ {' '.join(cmd)}")
    subprocess.run(cmd, cwd=cwd, check=True)


def install_engine(engine: Engine) -> Path:
    """Download or build the engine into .cache/engines/<name>; reuse it when already there."""
    if (found := engine.server_path()) is not None and engine.kind == "release":
        return found
    engine.dir.mkdir(parents=True, exist_ok=True)
    if engine.kind == "release":
        assert engine.url
        DOWNLOADS.mkdir(parents=True, exist_ok=True)
        archive = DOWNLOADS / engine.url.rsplit("/", 1)[-1]
        if not archive.exists():
            say(f"  downloading {engine.url}")
            urllib.request.urlretrieve(engine.url, archive)
        with tarfile.open(archive) as tar:
            tar.extractall(engine.dir, filter="tar")
        subprocess.run(["xattr", "-dr", "com.apple.quarantine", str(engine.dir)], capture_output=True)
    elif engine.kind == "git":
        assert engine.repo and engine.commit
        if not (engine.dir / ".git").exists():
            _run(["git", "clone", engine.repo, str(engine.dir)])
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=engine.dir, capture_output=True, text=True
        ).stdout.strip()
        if head != engine.commit:
            _run(["git", "fetch", "origin"], cwd=engine.dir)
            _run(["git", "checkout", "--detach", engine.commit], cwd=engine.dir)
        if engine.server_path() is None or head != engine.commit:
            _run(list(engine.build), cwd=engine.dir)
    found = engine.server_path()
    if found is None:
        raise RuntimeError(f"{engine.name}: {engine.server} not found after install in {engine.dir}")
    if engine.version_check:
        out = subprocess.run([str(found), "--version"], capture_output=True, text=True)
        if engine.version_check not in out.stdout + out.stderr:
            raise RuntimeError(f"{found} is not {engine.version_check}: {(out.stdout + out.stderr).strip()[:200]}")
    return found


def install_file(setup: Setup, spec: FileSpec) -> Path:
    if spec.ds4_target:
        target = setup.engine.dir / spec.path
        if not target.exists():
            _run(["./download_model.sh", spec.ds4_target], cwd=setup.engine.dir)
        return target
    from huggingface_hub import hf_hub_download

    assert spec.repo
    say(f"  {spec.repo}@{(spec.revision or 'main')[:7]} {spec.path} ({spec.size_gb:g} GB)")
    return Path(hf_hub_download(spec.repo, spec.path, revision=spec.revision))


def missing_gb(setup: Setup) -> float:
    return sum(f.size_gb for k, f in setup.files.items() if file_path(setup, k) is None)


def check_disk(setups: list[Setup]) -> None:
    from huggingface_hub.constants import HF_HUB_CACHE

    need = sum(missing_gb(s) for s in setups)
    free = shutil.disk_usage(Path(HF_HUB_CACHE).parent if not Path(HF_HUB_CACHE).exists() else HF_HUB_CACHE).free / 1e9
    say(f"Model files still to download: {need:.1f} GB; free disk: {free:.0f} GB")
    if need > free - 10:
        raise RuntimeError(f"not enough disk: need {need:.0f} GB plus 10 GB headroom, have {free:.0f} GB")


def link_file(setup: Setup, key: str, source: Path) -> None:
    """Use a model file that is already on disk (ds4 files only; Hugging Face files share the HF cache)."""
    spec = setup.files[key]
    if not spec.ds4_target:
        raise ValueError(f"{key} comes from Hugging Face; it is reused from the HF cache automatically")
    target = setup.engine.dir / spec.path
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() or target.is_symlink():
        target.unlink()
    target.symlink_to(source.resolve())
    say(f"  linked {target} -> {source}")


def superpowers_package() -> str:
    """The pinned Superpowers package both arms load, e.g. git:github.com/obra/superpowers@<sha>."""
    pkgs = {
        p for arm in ARMS.glob("*.json") for p in json.loads(arm.read_text()).get("packages", []) if isinstance(p, str)
    }
    (pkg,) = [p for p in pkgs if "obra/superpowers" in p]
    return pkg


def install_superpowers() -> Path:
    """One clone of the pinned Superpowers commit, copied into each run instead of cloning per run."""
    pkg = superpowers_package()
    commit = pkg.rsplit("@", 1)[1]
    if not (SUPERPOWERS / ".git").exists():
        _run(["git", "clone", "https://github.com/obra/superpowers", str(SUPERPOWERS)])
    _run(["git", "checkout", "-q", "--detach", commit], cwd=SUPERPOWERS)
    return SUPERPOWERS


def setup(names: list[str], links: dict[str, Path] | None = None) -> None:
    chosen = load_setups(names)
    for s in chosen:  # engines first: ds4's files live inside its checkout, which must be cloned into an empty folder
        say(f"engine {s.engine.name}: {install_engine(s.engine)}")
        for key, source in (links or {}).items():
            if key in s.files and s.files[key].ds4_target:
                link_file(s, key, source)
    check_disk(chosen)
    for s in chosen:
        say(f"\n== {s.name}: {s.title}")
        for spec in s.files.values():
            install_file(s, spec)
    install_superpowers()
    pihome.write_home(load_setups())
    if not pihome.PI_BIN.exists():
        _run(["npm", "ci", "--no-audit", "--no-fund"], cwd=pihome.ROOT)
    say(f"\nPi home written to {pihome.PI_HOME}; ready: {', '.join(s.name for s in chosen)}")
