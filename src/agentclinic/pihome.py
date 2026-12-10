"""Pi configuration: the repo's own agent directory (.pi-home) and each run's project settings.

Every Pi call made by agentclinic sets PI_CODING_AGENT_DIR to .pi-home, so the user's ~/.pi (cloud defaults,
cached model lists, other providers) never takes part in a run.
"""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any

from .config import ARMS, PI_HOME, ROOT, STARTER, Setup

PI_BIN = ROOT / "node_modules" / ".bin" / "pi"


def _nulls(value: Any) -> Any:
    """TOML has no null; setup files write "" where Pi expects null (a thinking level the model lacks)."""
    if isinstance(value, dict):
        return {k: _nulls(v) for k, v in value.items()}
    return None if value == "" else value


def model_entry(setup: Setup) -> dict[str, Any]:
    m = copy.deepcopy(setup.pi.get("model", {}))
    entry: dict[str, Any] = {
        "id": setup.model_id,
        "name": m.pop("name", setup.model_id),
        "reasoning": m.pop("reasoning", True),
        "input": m.pop("input", ["text"]),
        "cost": {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0},
        "contextWindow": setup.context_window,
    }
    if "thinkingLevelMap" in m:
        entry["thinkingLevelMap"] = _nulls(m.pop("thinkingLevelMap"))
    entry.update(m)
    return entry


def models_json(setups: list[Setup]) -> dict[str, Any]:
    providers: dict[str, dict[str, Any]] = {}
    for s in setups:
        p = providers.setdefault(
            s.provider, {"baseUrl": s.base_url, "api": "openai-completions", "apiKey": "local", "models": []}
        )
        if p["baseUrl"] != s.base_url:
            raise ValueError(f"provider {s.provider} has two ports: {p['baseUrl']} and {s.base_url}")
        p["models"].append(model_entry(s))
    return {"providers": providers}


def home_settings(setups: list[Setup]) -> dict[str, Any]:
    first = setups[0]
    return {
        "defaultProvider": first.provider,
        "defaultModel": first.model_id,
        "enabledModels": sorted({f"{s.provider}/{s.model_id}" for s in setups}),
    }


def write_home(setups: list[Setup], home: Path = PI_HOME) -> None:
    """Write .pi-home with every setup's model, so switching setups only changes the project settings."""
    home.mkdir(parents=True, exist_ok=True)
    for name, data in (("models.json", models_json(setups)), ("settings.json", home_settings(setups))):
        (home / name).write_text(json.dumps(data, indent=2) + "\n")


def _merge(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for k, v in extra.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else copy.deepcopy(v)
    return out


def run_settings(setup: Setup, arm: str) -> dict[str, Any]:
    """The run's .pi/settings.json: the arm's template plus this setup's model and its own overrides."""
    path = ARMS / f"{arm}.json"
    if not path.exists():
        raise ValueError(f"no arm {arm!r}; choose from: {', '.join(sorted(p.stem for p in ARMS.glob('*.json')))}")
    settings = json.loads(path.read_text())
    key = f"{setup.provider}/{setup.model_id}"
    settings.update(
        {
            "defaultProvider": setup.provider,
            "defaultModel": setup.model_id,
            "enabledModels": [key],
            "modelThinkingLevels": {key: setup.thinking},
        }
    )
    return _merge(settings, setup.pi.get("settings", {}))


def run_project(setup: Setup) -> dict[str, Any]:
    """The run's .pi/project.json: the starter's, with the model block the setup check expects."""
    project = json.loads((STARTER / ".pi" / "project.json").read_text())
    project["model"] = {"contextWindow": setup.context_window, "thinkingLevel": setup.thinking}
    return project


def pi_env(home: Path = PI_HOME) -> dict[str, str]:
    env = dict(os.environ)
    env["PI_CODING_AGENT_DIR"] = str(home)
    return env


def session_dir(work: Path, home: Path = PI_HOME) -> Path:
    """Where Pi keeps sessions for a working directory: the path with '/' turned into '-', wrapped in '--'."""
    return home / "sessions" / ("-" + str(work.resolve()).replace("/", "-") + "--")
