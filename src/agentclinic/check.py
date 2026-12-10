"""Grade what a run left behind, phase by phase: the documents, the plan's tests, the suite and the roadmap."""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .config import work_env

SPECS = "docs/superpowers/specs"
PLANS = "docs/superpowers/plans"

# Same pattern as plannedTests in starter/pi-extensions/project-config.ts, so this check and the finish extension
# agree on which test files a plan names.
_PY_PATH = re.compile(r"(?<![\w./-])(?:\./)?([\w./-]+?\.py)(?:::[\w:\[\]-]*)?(?![\w./-])")


def planned_tests(markdown: str, pattern: str) -> list[str]:
    test_file = re.compile(pattern)
    return sorted({m[1] for m in _PY_PATH.finditer(markdown) if test_file.search(m[1])})


def doc_files(work: Path) -> set[str]:
    return {str(p.relative_to(work)) for d in (SPECS, PLANS) for p in (work / d).glob("*.md")}


def roadmap_done(work: Path, phase: int) -> bool:
    roadmap = work / "specs" / "roadmap.md"
    if not roadmap.exists():
        return False
    heading = re.search(rf"^## Phase {phase}\b.*$", roadmap.read_text(), re.M)
    return bool(heading and re.search(r"\bdone\b", heading[0], re.I))


@dataclass
class PhaseCheck:
    phase: int
    design: list[str] = field(default_factory=list)
    plan: list[str] = field(default_factory=list)
    planned_tests: list[str] = field(default_factory=list)
    missing_tests: list[str] = field(default_factory=list)
    pytest_passed: bool = False
    pytest_summary: str = ""
    roadmap_done: bool = False
    uncommitted: list[str] = field(default_factory=list)
    commits: int = 0

    @property
    def done(self) -> bool:
        """Marked done with a passing suite, and every test file the plan names exists."""
        return self.roadmap_done and self.pytest_passed and not self.missing_tests

    def to_dict(self) -> dict:
        return {**asdict(self), "done": self.done}


def _git(work: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=work, capture_output=True, text=True).stdout


def run_pytest(work: Path, timeout: int = 180) -> tuple[bool, str]:
    try:
        r = subprocess.run(
            # --exact removes packages the model installed by hand (`uv pip install`) without declaring them,
            # so the tests run as they would from a clean checkout.
            ["uv", "run", "--frozen", "--exact", "python", "-m", "pytest", "tests", "-q"],
            cwd=work,
            env=work_env(),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return False, f"timed out after {timeout}s"
    # pytest's summary is the last line of stdout; stderr only matters when pytest never ran.
    lines = [line for line in r.stdout.splitlines() if line.strip()] or [
        line for line in r.stderr.splitlines() if line.strip()
    ]
    return r.returncode == 0, lines[-1] if lines else ""


def check_phase(work: Path, phase: int, new_docs: list[str], start_commit: str | None = None) -> PhaseCheck:
    """Grade one phase. new_docs are the design and plan files that appeared while the phase ran."""
    project = json.loads((work / ".pi" / "project.json").read_text())
    c = PhaseCheck(phase=phase)
    c.design = sorted(d for d in new_docs if d.startswith(SPECS))
    c.plan = sorted(d for d in new_docs if d.startswith(PLANS))
    for plan in c.plan:
        c.planned_tests += planned_tests((work / plan).read_text(), project.get("testFiles", r"^tests/.*test_.*\.py$"))
    c.planned_tests = sorted(set(c.planned_tests))
    c.missing_tests = [t for t in c.planned_tests if not (work / t).exists()]
    c.pytest_passed, c.pytest_summary = run_pytest(work)
    c.roadmap_done = roadmap_done(work, phase)
    c.uncommitted = [line[3:] for line in _git(work, "status", "--porcelain").splitlines()]
    if start_commit:
        c.commits = len(_git(work, "rev-list", f"{start_commit}..HEAD").split())
    return c


def clone_work(bundle: Path, dest: Path) -> None:
    """Check out the work as the run left it.

    The bundle's HEAD is the branch the work tree was on at the end: agentclinic-final when the model left files
    uncommitted, otherwise whichever branch it finished on. That is not always agentclinic-run: a finish step that
    merges locally switches to dev and deletes the run branch.
    """
    subprocess.run(["git", "clone", "-q", str(bundle), str(dest)], check=True)


def regrade(run_dir: Path) -> list[dict]:
    """Grade a saved run again from its work bundle, including what the model left uncommitted."""
    import tempfile

    meta = json.loads((run_dir / "meta.json").read_text())
    before = json.loads((run_dir / "check.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "work"
        clone_work(run_dir / "work.bundle", work)
        return [check_phase(work, c["phase"], c["design"] + c["plan"], meta["start_commit"]).to_dict() for c in before]
