"""The run orchestration without a model: a fake Pi, and phase checks stubbed in."""

import json
import subprocess
from pathlib import Path

import pytest

from agentclinic import batch, bench, check, prompts, run, table
from agentclinic.config import load_setup
from agentclinic.driver import StageResult


class FakePi:
    """Answers each prompt from a script of replies; '' leaves the reply empty (a Continue. case)."""

    def __init__(self, replies: list[str], refuse_finish: int = 0) -> None:
        self.replies = replies
        self.refuse_finish = refuse_finish  # how many finish prompts the extensions refuse
        self.sent: list[str] = []
        self.t = 1000.0

    def prompt(self, text: str, out, timeout=None) -> StageResult:
        self.sent.append(text)
        reply = self.replies.pop(0) if self.replies else "ok"
        self.t += 10
        if text.startswith("Use Superpowers to finish") and self.refuse_finish:
            self.refuse_finish -= 1
            return StageResult(prompt=text, start=self.t - 10, end=self.t, handled_by_extension=True)
        return StageResult(prompt=text, start=self.t - 10, end=self.t, turns=1, last_reply=reply)


@pytest.fixture
def stub_checks(monkeypatch):
    results: dict[int, bool] = {}

    def fake_check(work: Path, phase: int, new_docs, start_commit=None) -> check.PhaseCheck:
        ok = results.get(phase, True)
        return check.PhaseCheck(phase=phase, pytest_passed=ok, roadmap_done=ok)

    monkeypatch.setattr(check, "check_phase", fake_check)
    monkeypatch.setattr(run, "kill_leftovers", lambda work: [])
    return results


def _run(pi: FakePi, tmp_path: Path, phases: list[int], followups: bool = True):
    return run.run_phases(pi, tmp_path, prompts.load("skill"), phases, tmp_path, "abc", followups, 60)


def test_phase_2_mode_sends_the_four_stage_prompts(tmp_path, stub_checks):
    pi = FakePi(["Design saved.", "Plan saved.", "Done.", "Finished."])
    stages, checks = _run(pi, tmp_path, [2])
    assert [s["stage"] for s in stages] == list(prompts.STAGES)
    assert all("2" in p for p in pi.sent[:2])
    assert [c["phase"] for c in checks] == [2]


def test_phases_2_to_4_continue_in_one_session(tmp_path, stub_checks):
    pi = FakePi([])
    stages, checks = _run(pi, tmp_path, [2, 3, 4])
    assert [(s["phase"], s["stage"]) for s in stages][::4] == [(2, "design"), (3, "design"), (4, "design")]
    assert [c["done"] for c in checks] == [True, True, True]


def test_chain_stops_after_a_phase_that_is_not_done(tmp_path, stub_checks):
    stub_checks[3] = False
    pi = FakePi([])
    stages, checks = _run(pi, tmp_path, [2, 3, 4])
    assert {s["phase"] for s in stages} == {2, 3}
    assert [c["done"] for c in checks] == [True, False]


def test_empty_reply_gets_continue_up_to_three_times(tmp_path, stub_checks):
    pi = FakePi(["Design saved.", "", "", "", ""])
    stages, _ = _run(pi, tmp_path, [2])
    plan = stages[1]
    assert plan["prompts"][1:] == ["Continue."] * run.CONTINUES


def test_design_questions_get_the_skip_reply_once(tmp_path, stub_checks):
    pi = FakePi(["Which database should we use?", "Design saved."])
    stages, _ = _run(pi, tmp_path, [2])
    assert stages[0]["prompts"][1].startswith("Skip the questions; the Phase 2 acceptance")


def test_no_followups_mode(tmp_path, stub_checks):
    pi = FakePi(["Which database?", ""])
    stages, _ = _run(pi, tmp_path, [2], followups=False)
    assert [len(s["prompts"]) for s in stages] == [1, 1, 1, 1]


def test_parse_phases():
    assert run.parse_phases("2") == [2]
    assert run.parse_phases("2-4") == [2, 3, 4]


@pytest.mark.parametrize("n", [1, 2, 3, 4, 5])
def test_batch_order_is_balanced_over_a_cycle(n):
    cycle = n if n % 2 == 0 else 2 * n
    rounds = [batch.order(n, r) for r in range(cycle)]
    assert all(sorted(r) == list(range(n)) for r in rounds)
    # Every item in every position equally often...
    for pos in range(n):
        assert sorted(r[pos] for r in rounds) == sorted(list(range(n)) * (cycle // n))
    # ...and every ordered pair adjacent equally often.
    pairs = [(r[i], r[i + 1]) for r in rounds for i in range(n - 1)]
    assert len(set(pairs)) == n * (n - 1) or n == 1


def test_bench_variant_removes_and_adds_flags():
    s = load_setup("qwen4-llamacpp")
    off = bench.variant_setup(s, "!--spec-type !--spec-draft-n-max")
    assert "--spec-type" not in off.args and "--spec-draft-n-max" not in off.args
    assert "draft-mtp" not in off.args
    more = bench.variant_setup(s, "-ub 1024")
    assert more.args[-2:] == ("-ub", "1024")


def _fake_run(root: Path, setup: str, arm: str, run_id: str, design: float, done: bool, gen: float) -> None:
    d = root / setup / arm / "p2" / run_id
    d.mkdir(parents=True)
    (d / "meta.json").write_text(json.dumps({"setup": setup, "arm": arm, "mode": "p2", "phases": [2]}))
    stages = [{"phase": 2, "stage": st, "seconds": design if st == "design" else 60} for st in prompts.STAGES]
    (d / "metrics.json").write_text(
        json.dumps(
            {
                "stages": stages,
                "phases": {"2": {"timed_seconds": design + 120}},
                "total": {"generation_tps": gen, "turns": 10, "output_tokens": 5000},
            }
        )
    )
    (d / "check.json").write_text(json.dumps([{"phase": 2, "done": done}]))


def test_table_medians_per_setup_and_arm(tmp_path):
    _fake_run(tmp_path, "qwen4-llamacpp", "noext", "a", 100, True, 50)
    _fake_run(tmp_path, "qwen4-llamacpp", "noext", "b", 200, False, 70)
    _fake_run(tmp_path, "qwen4-llamacpp", "noext", "c", 300, True, 60)
    _fake_run(tmp_path, "mellum-q8-llamacpp", "ext", "a", 90, True, 110)
    text = table.table(results=tmp_path)
    rows = {
        line.split("|")[1].strip(): [c.strip() for c in line.split("|")[2:-1]]
        for line in text.splitlines()
        if line.startswith("| ") and not line.startswith("| |")
    }
    # Columns are sorted: mellum first, then qwen4.
    assert rows["Runs"] == ["1", "3"]
    assert rows["Design"] == ["1:30", "3:20"]
    assert rows["Phase done"] == ["1/1", "2/3"]
    assert rows["Finish retried"] == ["0/1", "0/3"]
    assert rows["Generation (t/s)"] == ["110", "60"]
    assert rows["Total (finish left out)"] == ["3:30", "5:20"]


def test_a_refused_finish_gets_one_continue_and_one_more_finish(tmp_path, stub_checks):
    pi = FakePi([], refuse_finish=2)
    stages, _ = _run(pi, tmp_path, [2])
    finish = stages[-1]
    assert finish["finish_retried"]
    assert finish["prompts"][1] == "Continue."
    assert finish["prompts"][0] == finish["prompts"][2]
    assert len(finish["prompts"]) == 3  # refused twice: no third finish


def test_an_accepted_finish_is_not_retried(tmp_path, stub_checks):
    (tmp_path / "specs").mkdir()
    (tmp_path / "specs" / "roadmap.md").write_text("## Phase 2: Complaints Board (done)\n")
    pi = FakePi([], refuse_finish=1)  # handled by the extension, and it marked the roadmap
    stages, _ = _run(pi, tmp_path, [2])
    assert not stages[-1]["finish_retried"]
    assert len(stages[-1]["prompts"]) == 1


def test_status_shows_the_run_in_progress_stage_by_stage(tmp_path, monkeypatch):
    from agentclinic import config, server, status

    monkeypatch.setattr(server, "running", lambda: None)
    monkeypatch.setattr(status, "ROOT", tmp_path)
    stages = tmp_path / "mellum-q8-llamacpp" / "ext" / "p2" / "20261209-120000" / "stages"
    stages.mkdir(parents=True)
    (stages / "2-design.txt").write_text("PROMPT: x\nDONE in 44s, 20 model replies, 4771 output tokens\n")
    (stages / "2-plan.txt").write_text("PROMPT: y\n[    12s] read 'specs/roadmap.md'\n")
    text = status.status(tmp_path)
    assert "In progress: mellum-q8-llamacpp/ext/p2/20261209-120000" in text
    assert "DONE in 44s" in text
    assert "running: [    12s] read 'specs/roadmap.md'" in text
    assert config.RESULTS  # the real results folder is untouched


def test_scrub_removes_home_and_login_name():
    import getpass

    me = getpass.getuser()
    text = f"{Path.home()}/x and drwxr-xr-x 3 {me}  staff  96 .pi"
    clean = run.scrub(text)
    assert str(Path.home()) not in clean and f" {me} " not in clean
    assert clean.startswith("~/x") and " user  staff" in clean


def test_snapshot_keeps_uncommitted_files_on_their_own_branch(tmp_path):
    import subprocess

    def git(*a):
        return subprocess.run(["git", *a], cwd=tmp_path, capture_output=True, text=True, check=True).stdout

    git("init", "-q", "-b", "agentclinic-run")
    git("config", "user.name", "t")
    git("config", "user.email", "t@example.invalid")
    (tmp_path / "a.txt").write_text("a")
    git("add", "-A")
    git("commit", "-q", "-m", "a")
    assert not run.snapshot(tmp_path)
    (tmp_path / "roadmap.md").write_text("done")
    assert run.snapshot(tmp_path)
    assert "roadmap.md" in git("show", "--stat", "agentclinic-final")
    assert "roadmap.md" not in git("ls-tree", "-r", "--name-only", "agentclinic-run")


def test_runs_load_only_superpowers_and_starter_skills(tmp_path):
    assert [p.relative_to(tmp_path).as_posix() for p in run.run_skills(tmp_path)] == [
        ".pi/git/github.com/obra/superpowers/skills",
        ".pi/skills",
    ]


def test_clone_work_follows_the_bundle_head_when_the_run_branch_was_merged_and_deleted(tmp_path):
    from agentclinic.check import clone_work

    repo = tmp_path / "w"
    repo.mkdir()

    def git(*a):
        return subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True, text=True).stdout

    git("init", "-q", "-b", "dev")
    git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "--allow-empty", "-m", "start")
    git("switch", "-q", "-c", "agentclinic-run")
    (repo / "models.py").write_text("x = 1\n")
    git("add", "models.py")
    git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "work")
    git("switch", "-q", "dev")
    git("merge", "-q", "--ff-only", "agentclinic-run")
    git("branch", "-q", "-d", "agentclinic-run")
    git("bundle", "create", "-q", str(tmp_path / "work.bundle"), "--all")
    clone_work(tmp_path / "work.bundle", tmp_path / "clone")
    assert (tmp_path / "clone" / "models.py").read_text() == "x = 1\n"


def test_pytest_check_ignores_packages_installed_without_declaring_them(tmp_path):
    work = tmp_path / "w"
    (work / "tests").mkdir(parents=True)
    (work / "pyproject.toml").write_text(
        '[project]\nname = "w"\nversion = "0"\nrequires-python = ">=3.12"\n'
        'dependencies = []\n[dependency-groups]\ndev = ["pytest"]\n'
    )
    (work / "tests" / "test_a.py").write_text("import six\n\ndef test_a():\n    assert six\n")
    subprocess.run(["uv", "lock", "-q"], cwd=work, check=True, env=check.work_env())
    subprocess.run(["uv", "sync", "-q"], cwd=work, check=True, env=check.work_env())
    subprocess.run(["uv", "pip", "install", "-q", "six"], cwd=work, check=True, env=check.work_env())
    passed, summary = check.run_pytest(work)
    assert not passed, summary
