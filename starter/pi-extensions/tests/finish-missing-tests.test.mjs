// Run from pi-extensions/: PI_PACKAGE_DIR=node_modules/@earendil-works/pi-coding-agent node --test tests/
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import { missingPlanTests, plannedTests } from "../project-config.ts";

const repo = fileURLToPath(new URL("../../", import.meta.url));
const config = JSON.parse(await readFile(path.join(repo, ".pi/project.json"), "utf8"));

// The plan Mellum Q8 saved on 2026-12-09, cut to the lines that name files: execution wrote none of its tests.
const plan = `# Phase 2 - Complaints Board Implementation Plan

### Task 1: Create Complaint model and seeded data

**Files:**
- Create: \`models.py\`
- Create: \`tests/test_models.py\`

\`\`\`python
def test_complaint_model_creation():
    from models import Complaint
\`\`\`

Run: \`uv run --frozen python -m pytest tests/test_models.py::test_complaint_model_creation -v\`

\`\`\`bash
git add models.py tests/test_models.py
\`\`\`

### Task 2: Add GET /complaints route to app.py

- Modify: \`app.py\`
- Create: \`tests/test_complaints.py\`

Run: \`uv run --frozen python -m pytest tests/test_complaints.py::test_get_complaints_board -v\`

### Task 3: Create complaints.html template

- Create: \`templates/complaints.html\`
- Create: \`tests/test_templates.py\`
- Keep \`tests/conftest.py\` and \`tests/test_home.py\` passing.

\`\`\`bash
git add templates/complaints.html tests/test_templates.py
\`\`\`
`;

test("plannedTests lists the plan's test files once, without pytest node ids or non-test paths", () => {
  assert.deepEqual(plannedTests(plan, config.testFiles),
    ["tests/test_complaints.py", "tests/test_home.py", "tests/test_models.py", "tests/test_templates.py"]);
  assert.deepEqual(plannedTests(plan, undefined), [], "no testFiles pattern turns the check off");
  assert.deepEqual(plannedTests("Run `pytest ./tests/test_a.py` and `pytest tests/sub/test_b.py::test_x`.", config.testFiles),
    ["tests/sub/test_b.py", "tests/test_a.py"]);
  assert.deepEqual(plannedTests("Edit `src/tests/test_a.py`, `tests/helpers.py`, `test_top.py`, `docs/tests/test_x.md`.",
    config.testFiles), []);
});

test("missingPlanTests reports the planned test files that do not exist", async (context) => {
  const project = await mkdtemp(path.join(tmpdir(), "pi-plan-tests-"));
  context.after(() => rm(project, { recursive: true, force: true }));
  await mkdir(path.join(project, "tests"));
  await writeFile(path.join(project, "tests/test_home.py"), "");
  await writeFile(path.join(project, "plan.md"), plan);
  assert.deepEqual(missingPlanTests(project, "plan.md", config.testFiles),
    ["tests/test_complaints.py", "tests/test_models.py", "tests/test_templates.py"]);
  assert.deepEqual(missingPlanTests(project, "absent.md", config.testFiles), []);
});

if (!process.env.PI_PACKAGE_DIR) throw new Error("Set PI_PACKAGE_DIR to the pi-coding-agent package in node_modules.");
const sdk = await import(pathToFileURL(path.resolve(process.env.PI_PACKAGE_DIR, "dist/index.js")).href);
const pending = "## Phase 2 — Complaints Board";
const finishPrompt = "Use Superpowers to finish Phase 2. Keep the current branch as-is and mark Phase 2 done in specs/roadmap.md.";

test("the finish prompt holds the phase while the plan's test files are missing", async (context) => {
  const project = await mkdtemp(path.join(tmpdir(), "pi-finish-tests-"));
  context.after(() => rm(project, { recursive: true, force: true }));
  const git = (...args) => execFileSync("git", args, { cwd: project, stdio: "ignore" });
  git("init", "-q");
  for (const dir of [".pi", "specs", "tests", "docs/superpowers/plans"]) await mkdir(path.join(project, dir), { recursive: true });
  for (const file of [".pi/project.json", "pyproject.toml", "uv.lock"]) {
    await writeFile(path.join(project, file), await readFile(path.join(repo, file)));
  }
  await writeFile(path.join(project, "specs/roadmap.md"), pending + "\n");
  const planPath = "docs/superpowers/plans/2026-12-09-phase-2-complaints-board.md";
  await writeFile(path.join(project, planPath), plan);
  for (const file of ["tests/test_home.py", "tests/conftest.py"]) {
    await writeFile(path.join(project, file), file.endsWith("home.py") ? "def test_home():\n    assert True\n" : "");
  }
  git("add", "-A");
  git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "base");

  const loaded = await sdk.discoverAndLoadExtensions([path.join(repo, "pi-extensions/keep-branch.ts")], project, project);
  assert.deepEqual(loaded.errors, []);
  const sent = [];
  loaded.runtime.sendMessage = (message) => sent.push(message);
  const session = sdk.SessionManager.inMemory(project);
  // Every task recorded, as in the Mellum run: the task check passes, and only the missing files hold the phase.
  session.appendCustomEntry("plan-approval", { status: "approved", phase: 2, plan: planPath,
    progress: { started: {}, recorded: [1, 2, 3] } });
  const runner = new sdk.ExtensionRunner(loaded.extensions, loaded.runtime, project, session, undefined);
  const errors = [];
  runner.onError((error) => errors.push(error));

  await runner.emitInput(finishPrompt, undefined, "rpc");
  assert.equal(sent.length, 1);
  assert.equal(sent[0].details.markedDone, false, sent[0].content);
  assert.deepEqual(sent[0].details.missingTests, ["tests/test_complaints.py", "tests/test_models.py", "tests/test_templates.py"]);
  assert.match(sent[0].content, /not marked done because the plan's test files do not exist: tests\/test_complaints\.py, tests\/test_models\.py, tests\/test_templates\.py/);
  assert.match(sent[0].content, /Write them as the plan's tasks describe.*send the finish prompt again/s);
  assert.equal(await readFile(path.join(project, "specs/roadmap.md"), "utf8"), pending + "\n");

  for (const name of ["models", "complaints", "templates"]) {
    await writeFile(path.join(project, `tests/test_${name}.py`), `def test_${name}():\n    assert True\n`);
  }
  git("add", "-A");
  git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "tests");
  await runner.emitInput(finishPrompt, undefined, "rpc");
  assert.equal(sent.length, 2);
  assert.equal(sent[1].details.markedDone, true, sent[1].content);
  assert.deepEqual(sent[1].details.missingTests, []);
  assert.match(await readFile(path.join(project, "specs/roadmap.md"), "utf8"), /Complaints Board \(Done\)/);
  assert.deepEqual(errors, []);
});
