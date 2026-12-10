import json
import re

import pytest

from agentclinic import config, pihome, prompts
from agentclinic.check import planned_tests, roadmap_done

SETUPS = config.setup_names()


def test_all_five_setups_load():
    assert SETUPS == ["bonsai-prism", "mellum-q8-llamacpp", "qwen4-ds4", "qwen4-ds4-ssd", "qwen4-llamacpp"]
    for s in config.load_setups():
        assert s.thinking == "medium"
        assert set(s.arms) <= {"noext", "ext"}


@pytest.mark.parametrize("name", SETUPS)
def test_dry_run_command_names_every_file(name):
    setup = config.load_setup(name)
    argv, _ = config.server_command(setup, require_files=False)
    joined = " ".join(argv)
    assert "{" not in joined.replace('{"reasoning_effort":"medium"}', "")
    assert str(setup.port) in argv


def test_qwen4_llamacpp_matches_the_runs_preset():
    argv, _ = config.server_command(config.load_setup("qwen4-llamacpp"), require_files=False)
    for flag, value in (("-c", "0"), ("--parallel", "1"), ("--spec-type", "draft-mtp"), ("--spec-draft-n-max", "1")):
        assert argv[argv.index(flag) + 1] == value


def test_ds4_runs_from_its_checkout():
    argv, cwd = config.server_command(config.load_setup("qwen4-ds4"), require_files=False)
    assert cwd == config.ENGINES_DIR / "ds4"
    assert "--mtp" in argv


def test_models_json_groups_providers_and_turns_blank_into_null():
    data = pihome.models_json(config.load_setups())
    local = data["providers"]["local-llama"]
    assert local["baseUrl"] == "http://127.0.0.1:9931/v1"
    assert [m["id"] for m in local["models"]] == ["mellum2.1-12b-a2.5b-thinking-q8", "qwen4-35b-a3b-ud-q8-k-xl"]
    qwen = local["models"][1]
    assert qwen["thinkingLevelMap"]["high"] is None
    assert qwen["maxTokens"] == 16384 and qwen["samplingParams"] == {"min_p": 0.0}
    assert qwen["contextWindow"] == 1048576
    bonsai = data["providers"]["bonsai"]["models"][0]
    assert bonsai["compat"]["chatTemplateKwargs"]["enable_thinking"] == {"$var": "thinking.enabled"}


def test_run_settings_pin_the_model_and_merge_setup_overrides():
    s = pihome.run_settings(config.load_setup("bonsai-prism"), "noext")
    assert s["defaultProvider"] == "bonsai" and s["enabledModels"] == ["bonsai/bonsai25-27b"]
    assert s["modelThinkingLevels"] == {"bonsai/bonsai25-27b": "medium"}
    assert s["compaction"] == {
        "keepRecentTokens": 8000,
        "modelOverrides": {"bonsai/bonsai25-27b": {"reserveTokens": 40960, "keepRecentTokens": 32768}},
    }
    assert s["extensions"] == ["-builtin:mcp", "-builtin:codemode", "-builtin:tool-search"]
    ext = pihome.run_settings(config.load_setup("mellum-q8-llamacpp"), "ext")
    assert len([e for e in ext["extensions"] if e.startswith("../pi-extensions/")]) == 11


def test_run_project_sets_the_expected_model():
    p = pihome.run_project(config.load_setup("qwen4-ds4-ssd"))
    assert p["model"] == {"contextWindow": 81920, "thinkingLevel": "medium"}


def _matches(pattern, text):
    """matchPrompt from starter/pi-extensions/project-config.ts."""
    text = re.sub(r"^/skill:[\w:-]+\s+", "", text.strip())
    for each in pattern if isinstance(pattern, list) else [pattern]:
        first = each.replace("{n}", r"(?P<n>\d+)", 1).replace("{n}", r"(?P=n)")
        m = re.search(first, text, re.I)
        if m:
            return int(m["n"]) if "n" in m.groupdict() else True
    return None


@pytest.mark.parametrize("phase", [2, 3, 4])
def test_skill_prompts_match_the_extension_patterns(phase):
    patterns = json.loads((config.STARTER / ".pi" / "project.json").read_text())["prompts"]
    p = prompts.for_phase(prompts.load("skill"), phase)
    for stage, key in (("design", "design"), ("plan", "plan"), ("execute", "approve"), ("finish", "finish")):
        assert _matches(patterns[key], p[stage]) in (phase, True), stage


def test_plain_finish_prompt_does_not_match_the_finish_pattern():
    """Known gap: the plain forms only run without extensions, so nothing listens for them (docs/decisions.md)."""
    patterns = json.loads((config.STARTER / ".pi" / "project.json").read_text())["prompts"]
    assert _matches(patterns["finish"], prompts.for_phase(prompts.load("plain"), 2)["finish"]) is None


def test_prompt_files_have_every_section():
    for form in ("plain", "skill"):
        p = prompts.load(form)
        assert p["continue"] == "Continue."
        assert "{n}" in p["design"]


def test_planned_tests_reads_run_lines_and_git_add():
    plan = """
- Create: `tests/test_complaints.py`
Run: `uv run --frozen python -m pytest tests/test_models.py::test_creation -v`
git add models.py tests/test_models.py
Edit app.py and ./tests/test_home.py
"""
    pattern = r"^tests/(?:[\w.-]+/)*test_[\w.-]*\.py$"
    assert planned_tests(plan, pattern) == ["tests/test_complaints.py", "tests/test_home.py", "tests/test_models.py"]


def test_roadmap_done_reads_the_phase_heading(tmp_path):
    (tmp_path / "specs").mkdir()
    (tmp_path / "specs" / "roadmap.md").write_text("## Phase 1 — Home Page (Done)\n\n## Phase 2 — Complaints Board\n")
    assert roadmap_done(tmp_path, 1)
    assert not roadmap_done(tmp_path, 2)


def test_pi_and_work_commands_do_not_inherit_this_repos_virtualenv(monkeypatch):
    from agentclinic.pihome import pi_env

    monkeypatch.setenv("VIRTUAL_ENV", "/somewhere/agentclinic/.venv")
    env = pi_env()
    assert "VIRTUAL_ENV" not in env
    assert env["PI_CODING_AGENT_DIR"].endswith(".pi-home")


@pytest.mark.parametrize(("memory", "lock"), [("128", "90GB"), ("64", "26GB"), ("38", None), ("16", None)])
def test_ssd_lock_leaves_the_same_memory_free_on_every_mac(monkeypatch, memory, lock):
    monkeypatch.setenv("AGENTCLINIC_MEMORY_GIB", memory)
    argv, _ = config.server_command(config.load_setup("qwen4-ds4-ssd"), require_files=False)
    if lock is None:
        assert "--simulate-used-memory" not in argv
    else:
        assert argv[argv.index("--simulate-used-memory") + 1] == lock
