import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { appendFileSync, lstatSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, realpathSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { dirname, isAbsolute, join, relative, resolve, sep } from "node:path";
import type { ContextEvent, ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";
import { REPORT, SAVE_LINE, SAVE_REVIEW, UNREPORTED, VERDICTS, adaptFinalReview, extendRead, gateStep, ledgerLines,
  normalVerdict, readDropped, replyGives, reviewStep, reviewText, savedReview, stepLine, type BranchEntry, type ReviewFacts, type ReviewRecord } from "./final-review.ts";
import { FIX_FIRST, planWarnings, taskHeadings } from "./frozen-pytest-plans.ts";
import { matchPrompt, projectConfig, uncommittedImplementation } from "./project-config.ts";

const PLANS = "docs/superpowers/plans";
const ENTRY = "plan-approval";
const TOOLS_BEFORE_DRAFTING = "tools-before-design";
const SAVE_DESIGN = "save_design";
const SAVE_PLAN = "save_plan";
const READ_TOOLS = new Set(["read", "ls", "find", "grep"]);
// Mellum never revised a plan after rereading it (0 of 11 forced rereads, 7-23 s each), so a saved plan ends the turn.
const STOP_FOR_APPROVAL = "Give the plan path and a short summary, then stop for approval.";
// The phase comes from the prompt that started the stage, through the patterns in .pi/project.json.
const label = (phase: number | undefined) => (phase === undefined ? "Plan" : `Phase ${phase}`);
const locked = (phase: number | undefined) => `${label(phase)} approval guard: code edits and commands stay locked ` +
  "until the user approves the plan. Only the user's approval unlocks them; editing design or plan files does not.";
const designOnly = (phase: number | undefined) => locked(phase) +
  " Use `save_design` to save the draft under docs/superpowers/specs/, reply with a short summary, and end your turn for approval.";
const planOnly = (phase: number | undefined, skill: string | undefined) => locked(phase) +
  " This turn only writes the plan. Read the writing-plans skill" + (skill ? ` at ${skill}` : "") +
  ", then use `save_plan` to save it under docs/superpowers/plans/. " + STOP_FOR_APPROVAL;
const planSaved = (phase: number | undefined, path: string) => locked(phase) +
  ` Your plan is saved at ${path}. Use \`save_plan\` for revisions. ` + STOP_FOR_APPROVAL;

// Mellum read a bare refusal as "an odd message from a previous interaction" and ignored it,
// so every refusal opens by naming the call it answers.
export function blockedCall(toolName: string, input: Record<string, unknown>): string {
  const opening = `Blocked just now: your \`${toolName}\` call`;
  if (typeof input.command === "string") {
    const line = input.command.replace(/\s+/g, " ").trim();
    return `${opening} \`${line.length > 120 ? line.slice(0, 119) + "…" : line}\`.`;
  }
  return typeof input.path === "string" ? `${opening} on \`${input.path}\`.` : `${opening}.`;
}

// Superpowers names files YYYY-MM-DD-<name>.md, but Pi's prompt has no date, so Mellum guessed:
// `phase-4-design.md` and `2026-11-10-phase-4-design.md` on 2026-11-25.
export function today(now = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

// Each stage hears only its own folder: naming plans/ while brainstorming led Pi to write a plan
// then too (4 of 4 runs, 2026-11-25), and that early plan kept approval locked.
const dateNote = (date: string, stage: "design" | "planning") => stage === "design"
  ? `Today is ${date}. Use \`save_design\` to write docs/superpowers/specs/${date}-<topic>-design.md before asking for approval.`
  : `Today is ${date}. Use \`save_plan\` to write docs/superpowers/plans/${date}-<feature-name>.md.`;

export interface PlanTask { number: number; title: string }
export interface PlanProgress { started: Record<number, { brief: string; base: string }>; recorded: number[] }
/** The phase the plan belongs to and the test command task-done runs, from .pi/project.json. */
export interface NoteContext { phase?: number; test?: string }

// The whole call for one started task. On 2026-11-27, 14 of 36 task-done calls in 5 full runs were malformed:
// the note's `N BASE … TEST_FILES` run as written, or the base left out. The short base is what the ledger shows.
export function taskDoneCommand(scripts: string, plan: string, task: number, base: string, test: string): string {
  return `${scripts}/task-done ${plan} ${task} ${base.slice(0, 7)} -- ${test}`;
}

// Any heading level, outside fenced code, as Superpowers' task-brief reads them; 2 of 61 Mellum plans used `##`.
export function planTasks(markdown: string): PlanTask[] {
  let fence = "";
  return markdown.split("\n").flatMap((line) => {
    const marker = line.match(/^\s*(`{3,}|~{3,})/);
    if (marker) fence = fence ? (marker[1].startsWith(fence) ? "" : fence) : marker[1];
    const task = fence || marker ? null : line.match(/^#{1,6}[ \t]+Task[ \t]+(\d+)\b[:.)\-—\s]*(.*?)\s*$/);
    return task ? [{ number: Number(task[1]), title: task[2] }] : [];
  });
}

// Where Pi goes next: start the task, or continue and finish it when its task-start already ran. The note and
// each recorded task's result both carry it, so the next command is always the last thing Pi was told.
function nextTaskLine(plan: string, task: PlanTask, started: { brief: string; base: string } | undefined,
  scripts: string, context: NoteContext): string {
  return started
    ? `Next: Continue Task ${task.number} from its brief ${started.brief} with base ${started.base}; ` +
      "do not run task-start again for it." + (context.test ? " Finish it with " +
        `\`${taskDoneCommand(scripts, plan, task.number, started.base, context.test)}\`.` : "")
    : `Next: Task ${task.number}. Start it with \`${scripts}/task-start ${plan} ${task.number}\`.`;
}

// Files in the Superpowers package that a search named. Pi's find and grep skip git-ignored folders, and the
// project's package is installed in one (.pi/git): on 2026-11-27, 26 searches for the task scripts or the
// reviewer file in 3 of 7 runs came back empty, and the model went on to search the disk at 30 s a try.
export function packageFiles(skills: string, pattern: string): string[] {
  const wanted = pattern.replace(/^(?:\*\*\/|\.\/)+/, "");
  if ((wanted.split("/").at(-1) ?? "").length < 3 || /[*?[\]{}]/.test(wanted)) return [];
  try {
    // A bare name such as `scripts` is in several skills; the one being executed comes first.
    const mine = (entry: string) => (entry.startsWith("executing-plans/") ? 0 : 1);
    return (readdirSync(skills, { recursive: true }) as string[])
      .filter((entry) => entry === wanted || entry.endsWith(`/${wanted}`))
      .sort((a, b) => mine(a) - mine(b) || a.localeCompare(b))
      .slice(0, 3).map((entry) => join(skills, entry));
  } catch {
    return [];
  }
}

// The audience should see Superpowers' executing-plans run the plan; this note only tells Pi where it is.
// In the 2026-11-25 runs Pi either never opened the plan or lost its place after a compaction.
export function planNote(plan: string, tasks: PlanTask[], progress: PlanProgress, scripts: string,
  commits: string[] = [], context: NoteContext = {}): string | undefined {
  const recorded = new Set(progress.recorded);
  const next = tasks.find((task) => !recorded.has(task.number));
  if (tasks.length && !next) return;
  const started = next && progress.started[next.number];
  const done = tasks.filter((task) => recorded.has(task.number)).map((task) => `Task ${task.number}`);
  const title = (task: PlanTask) => `Task ${task.number}${task.title ? `: ${task.title}` : ""}`;
  return [
    `${label(context.phase)}${context.phase === undefined ? "" : " plan"}: ${plan}. ` +
      "Execute it with the executing-plans skill, one task at a time.",
    tasks.length ? `Tasks: ${tasks.map(title).join("; ")}.` : "Tasks: as the plan's task headings list them.",
    `Recorded: ${done.length ? done.join(", ") : "none yet"}.`,
    !next
      ? `Next: the first task the plan lists. Start it with \`${scripts}/task-start ${plan} N\`, N being its number.`
      : nextTaskLine(plan, next, started, scripts, context),
    // "Record it rather than redoing it" let runs record tasks they never worked; the brief check keeps
    // the shortcut for real finished work without inviting that.
    ...(commits.length ? [`Commits since approval: ${commits.join("; ")}. If a task's work is already committed, ` +
      "run task-start for it, check its brief's steps against that commit, do any step that is missing, " +
      "then run task-done."] : []),
    context.test
      ? "Finish each task with the task-done command its task-start result gives."
      : `Finish each task with \`${scripts}/task-done ${plan} N BASE -- TEST_COMMAND\`; ` +
        "the test command goes as separate words after --, not one quoted string.",
    // Run from the Superpowers folder, task-start's workspace script loops forever on a sandboxed mkdir.
    "Run the scripts from the project folder exactly as written, without cd: they are installed outside the " +
      "project on purpose.",
    "Work the tasks in order, commit as each task's steps say, and do not move to the next task until task-done " +
      "records the current one.",
  ].join("\n");
}

type PlanState = { phase?: number } & (
  | { status: "design" }
  | { status: "planning"; previousPlans: Record<string, string>; repairNudged?: boolean }
  // `review` is set once the last task is recorded with a passing suite: the final review is open.
  | { status: "approved"; plan?: string; progress?: PlanProgress; head?: string; staleLedger?: number[];
      approvedAt?: number; review?: ReviewRecord }
  | { status: "finished" });
type ApprovedState = Extract<PlanState, { status: "approved" }>;

const unlocked = (state: PlanState) => state.status === "approved" || state.status === "finished";

function stateEntry(ctx: ExtensionContext) {
  const entry = ctx.sessionManager.getBranch().findLast(
    (entry) => entry.type === "custom" && entry.customType === ENTRY,
  );
  if (entry?.type === "custom") return entry;
}

function stateFor(ctx: ExtensionContext): PlanState | undefined {
  return stateEntry(ctx)?.data as PlanState | undefined;
}

// The plan saved during this planning stage: the newest new or changed plan, preferring one with tasks.
function freshPlan(cwd: string, state: PlanState | undefined): string | undefined {
  if (state?.status !== "planning") return;
  const fresh = Object.entries(savedPlans(cwd)).filter(([path, hash]) => hash !== state.previousPlans[path]).map(([path]) => path);
  if (!fresh.length) return;
  const withTasks = fresh.filter((path) => planTasks(readFileSync(join(cwd, path), "utf8")).length);
  return (withTasks.length ? withTasks : fresh).reduce((a, b) =>
    (lstatSync(join(cwd, b)).mtimeMs > lstatSync(join(cwd, a)).mtimeMs ? b : a));
}

const PLAN_CHECK = "plan-check";

function planFindings(cwd: string, plan: string): string | undefined {
  const warnings = planWarnings(cwd, projectConfig(cwd), plan, readFileSync(join(cwd, plan), "utf8"));
  return warnings.length ? [`Plan check for ${plan}. ${FIX_FIRST}`, ...warnings].join("\n") : undefined;
}

function statIfPresent(path: string) {
  try {
    return lstatSync(path);
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== "ENOENT") throw error;
  }
}

function artifactPath(cwd: string, input: unknown, kind?: "specs" | "plans"): string | undefined {
  if (typeof input !== "string" || input.split("/").includes("..")) return;
  const parts = relative(cwd, resolve(cwd, input)).split("/");
  if (parts[0] !== "docs" || parts[1] !== "superpowers" || !["plans", "specs"].includes(parts[2])) return;
  if (kind && parts[2] !== kind) return;
  const filename = parts.at(-1);
  if (parts.length < 4 || !filename?.endsWith(".md")) return;

  // Match plain paths and reject aliases that could point at implementation files.
  let target = realpathSync(cwd);
  for (const [index, part] of parts.entries()) {
    if (!/^[a-z0-9][a-z0-9_.-]*$/i.test(part)) return;
    target = join(target, part);
    const stat = statIfPresent(target);
    if (!stat) continue;
    if (index < parts.length - 1 ? !stat.isDirectory() : !stat.isFile() || stat.nlink !== 1) return;
  }
  return target;
}

function savedPlans(cwd: string): Record<string, string> {
  const probe = artifactPath(cwd, join(PLANS, "approval-probe.md"));
  if (!probe) return {};
  const workspace = realpathSync(cwd);
  const directory = join(workspace, PLANS);
  if (!statIfPresent(directory)) return {};
  return Object.fromEntries(readdirSync(directory, { withFileTypes: true, recursive: true }).flatMap((entry) => {
    if (!entry.isFile() || !entry.name.endsWith(".md")) return [];
    const target = artifactPath(workspace, join(entry.parentPath, entry.name));
    if (!target) return [];
    const content = readFileSync(target, "utf8");
    return content.trim() ? [[relative(workspace, target), createHash("sha256").update(content).digest("hex")]] : [];
  }));
}

// Tasks executing-plans' task-done recorded in this plan's ledger. The workspace directory name can be
// disambiguated, so match the ledger by the plan named on its first line.
export function readLedger(cwd: string, plan: string): number[] {
  const root = join(cwd, ".superpowers/sdd");
  if (!statIfPresent(root)) return [];
  const wanted = resolve(cwd, plan);
  return readdirSync(root, { withFileTypes: true }).flatMap((entry) => {
    const file = join(root, entry.name, "progress.md");
    if (!entry.isDirectory() || !statIfPresent(file)) return [];
    const [first, ...lines] = readFileSync(file, "utf8").split("\n");
    const named = first.match(/^# SDD ledger — plan: (.+)$/)?.[1];
    if (!named || resolve(cwd, named.trim()) !== wanted) return [];
    return lines.flatMap((line) => line.match(/^Task (\d+): complete\b/)?.[1] ?? []).map(Number);
  }).sort((a, b) => a - b);
}

/**
 * The approved plan and its tasks that no task-done has recorded, read from the plan-approval entries on the
 * session branch; undefined when the latest state is not an approved (or finished) plan. For keep-branch's
 * finish check: on 2026-12-08 Mellum's execution stopped at Task 1, only Phase 1's test existed and passed,
 * and Phase 2 was marked done.
 */
export function unrecordedTasks(cwd: string, branch: readonly { type: string; customType?: string; data?: unknown }[]):
  { plan: string; left: number[] } | undefined {
  const states = branch.filter((entry) => entry.type === "custom" && entry.customType === ENTRY)
    .map((entry) => entry.data as PlanState);
  const latest = states.at(-1);
  if (latest?.status !== "approved" && latest?.status !== "finished") return;
  const state = states.findLast((item): item is ApprovedState => item.status === "approved");
  if (!state?.plan) return;
  const file = join(cwd, state.plan);
  if (!statIfPresent(file)) return { plan: state.plan, left: [] };
  const stale = state.staleLedger ?? [];
  const recorded = new Set([
    ...(state.progress?.recorded ?? []), ...readLedger(cwd, state.plan).filter((n) => !stale.includes(n)),
  ]);
  const left = planTasks(readFileSync(file, "utf8")).map((task) => task.number).filter((n) => !recorded.has(n));
  return { plan: state.plan, left };
}

/** The plan's ledger file, where the final review is recorded beside the tasks. */
export function ledgerFile(cwd: string, plan: string): string | undefined {
  const root = join(cwd, ".superpowers/sdd");
  if (!statIfPresent(root)) return;
  const wanted = resolve(cwd, plan);
  return readdirSync(root, { withFileTypes: true }).filter((entry) => entry.isDirectory())
    .map((entry) => join(root, entry.name, "progress.md")).find((file) => {
      if (!statIfPresent(file)) return false;
      const named = readFileSync(file, "utf8").split("\n", 1)[0].match(/^# SDD ledger — plan: (.+)$/)?.[1];
      return !!named && resolve(cwd, named.trim()) === wanted;
    });
}

function gitOutput(cwd: string, ...args: string[]): string | undefined {
  try {
    return execFileSync("git", args, { cwd, encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] }).trim();
  } catch {
    return undefined;
  }
}

const PLAN_NOTE = "plan-note";
const REVIEW_NOTE = "review-note";

const REPORT_AND_STOP = "Report the final review and stop for human verification";
const FINAL_REVIEW_HANDOFF = "Complete the executing-plans final review. " + REPORT_AND_STOP +
  ". The user's finish prompt runs the checks and marks the phase done.";
const ALL_DONE = "Every task in the plan is recorded and the full test suite passes.";

function repoRelativePath(cwd: string, file: string): string | undefined {
  const target = resolve(cwd, file);
  // Superpowers can print the physical path when Pi's cwd uses an alias such as /var.
  return [cwd, realpathSync(cwd)].map((root) => relative(root, target))
    .find((path) => path && !isAbsolute(path) && path.split(sep)[0] !== "..");
}

// The review package holds every change in the range. A commit can carry files that are no part of the work: on
// 2026-11-28 one swept in the staged deletion of two documents, 1,017 lines, and the package came to 70KB where
// 5KB is usual. Beside the package this writes the same range for the project's implementation files only, in
// the package's own layout, and the review reads that. None when nothing in those files changed.
function implementationDiff(cwd: string, diff: string, pathspecs: string[] | undefined): string | undefined {
  if (!pathspecs?.length) return;
  const range = readFileSync(join(cwd, diff), "utf8").split("\n", 1)[0].match(/^# Review package: (\S+?)\.\.(\S+)$/);
  if (!range) return;
  const span = `${range[1]}..${range[2]}`;
  const stat = gitOutput(cwd, "diff", "--stat", span, "--", ...pathspecs);
  const body = stat && gitOutput(cwd, "diff", "-U10", span, "--", ...pathspecs);
  if (!stat || !body) return;
  const scoped = diff.replace(/\.diff$/, "") + ".implementation.diff";
  writeFileSync(join(cwd, scoped), [`# Review package: ${span}`, "",
    `Implementation files only (${pathspecs.join(", ")}).`, "",
    "## Commits", gitOutput(cwd, "log", "--oneline", span) ?? "", "", "## Files changed", stat, "", "## Diff", body, ""].join("\n"));
  return scoped;
}

/** The review-package call for the plan's whole range; none without an approval commit or the skill's path. */
function reviewCommand(plan: string, base: string | undefined, skill: string | undefined): string | undefined {
  if (!base || !skill) return;
  const script = join(dirname(dirname(skill)), "subagent-driven-development", "scripts", "review-package");
  const quote = (arg: string) => "'" + arg.replaceAll("'", "'\"'\"'") + "'";
  return `${quote(script)} ${quote(plan)} ${base} HEAD`;
}

export function compactionSummary(plan: string, note: string | undefined, status: string,
  fileOps: { read: Set<string>; written: Set<string>; edited: Set<string> }, phase?: number,
  review = FINAL_REVIEW_HANDOFF): string {
  const changed = [...new Set([...fileOps.edited, ...fileOps.written])].sort();
  return [
    `Summary written by the ${phase === undefined ? "" : `Phase ${phase} `}plan guard from its own records (no model summary).`,
    `The user approved the plan ${plan}; you are executing it with the executing-plans skill, one task at a time.`,
    note ?? `Every task in the plan is recorded. ${review}`,
    `Uncommitted changes: ${status.trim() ? status.trim().split("\n").join("; ") : "none"}.`,
    `Files read: ${fileOps.read.size ? [...fileOps.read].sort().join(", ") : "none"}.`,
    `Files changed: ${changed.length ? changed.join(", ") : "none"}.`,
    "The latest exchanges follow.",
  ].join("\n");
}

type ContextMessage = ContextEvent["messages"][number];

function adaptBrainstorming(text: string): string {
  // Keep the upstream design checklist and use the workshop's draft-first sequence.
  // Mellum outlines the draft from this list, so the acceptance item goes in it (a separate sentence was skipped in 3 of 4 runs).
  const checklist = text.split(/^## The Written Design$/m)[1]?.split("\n**Where it goes:**")[0].trim()
    .replace(/^- constraints$/m, "- constraints\n- the acceptance criteria, copied verbatim from the input");
  return [
    "# Brainstorming the design draft",
    "Read the roadmap or request as design input, and inspect only the source files needed to understand it.",
    "Compare viable approaches, recommend one, and record any assumptions or open decisions as proposals in the draft.",
    "Use `save_design` to write the Markdown draft under `docs/superpowers/specs/` before asking for approval. " +
      "After the save succeeds, give its path, summarize the recommendation, and stop for the user's approval.",
    "This stage is for design. Planning and implementation start in later turns after their respective approvals.",
    checklist ? `## The Written Design\n\n${checklist}` : undefined,
  ].filter(Boolean).join("\n\n");
}

function adaptExecutingPlans(text: string): string {
  // The pinned skill names the branch-finishing step in the process diagram and in the Finish section, and its
  // final review is a reviewer template and a fix pass; here the review ends at save_review.
  return adaptFinalReview(text, REPORT_AND_STOP).replaceAll("Use superpowers:finishing-a-development-branch", REPORT_AND_STOP);
}

function adaptWritingPlans(text: string): string {
  const [guidance] = text.split("\n## Execution Handoff");
  return [
    guidance.trimEnd(),
    "## Execution Handoff",
    "Use `save_plan` to save the plan, and again for any correction. " + STOP_FOR_APPROVAL,
  ].join("\n\n");
}

function projectSkill(messages: ContextMessage[], name: string, path: string,
  adapt: (text: string) => string): ContextMessage[] | undefined {
  const opening = `<skill name="${name}" location="${path}">\n`;
  let changed = false;
  const project = (text: string) => {
    if (!text.startsWith(opening)) return text;
    const end = text.indexOf("\n</skill>");
    if (end < 0) return text;
    const body = text.slice(opening.length, end);
    const adapted = adapt(body);
    changed ||= adapted !== body;
    return opening + adapted + text.slice(end);
  };
  const out = messages.map((message) => message.role !== "user" ? message : {
    ...message,
    content: typeof message.content === "string" ? project(message.content) : message.content.map((part) =>
      part.type === "text" ? { ...part, text: project(part.text) } : part),
  });
  return changed ? out : undefined;
}

// What the earlier stages left in the request, replaced by stubs once the plan is approved: long tool results,
// the text of the skills those stages loaded, and the drafts passed to save_design and save_plan (the files hold
// them). Each message keeps its place and the user's own words stay. `keepSkill` is the skill being executed.
// `keepCall` names the tool whose last call stays whole: the approved design, which says what to build where a
// task brief leaves a detail out.
export function stubPlanningResults(messages: ContextMessage[], approvedAt: number, keepSkill?: string,
  keepCall?: string): ContextMessage[] | undefined {
  let changed = false;
  const early = (message: ContextMessage) => typeof message.timestamp === "number" && message.timestamp < approvedAt;
  // The last call of this name before approval keeps its arguments: the design the plan was written from.
  const kept = keepCall === undefined ? undefined : messages.findLast((message) => early(message) &&
    message.role === "assistant" && message.content.some((part) => part.type === "toolCall" && part.name === keepCall));
  const skillStub = (text: string) => {
    const opening = text.match(/^<skill name="([^"]+)" location="[^"]*">\n/);
    const end = text.indexOf("\n</skill>");
    if (!opening || end < 0 || opening[1] === keepSkill || end - opening[0].length < 200) return text;
    changed = true;
    return `${opening[0]}[skill text omitted after the plan was approved]${text.slice(end)}`;
  };
  const out = messages.map((message): ContextMessage => {
    if (!early(message) || message === kept) return message;
    if (message.role === "toolResult") {
      const text = message.content.map((part) => (part.type === "text" ? part.text : "")).join("");
      if (text.length < 200) return message;
      changed = true;
      return { ...message, content: [{ type: "text", text: "[planning-stage result omitted after the plan was approved]" }] };
    }
    if (message.role === "user") {
      return { ...message, content: typeof message.content === "string" ? skillStub(message.content)
        : message.content.map((part) => (part.type === "text" ? { ...part, text: skillStub(part.text) } : part)) };
    }
    if (message.role === "assistant") {
      return { ...message, content: message.content.map((part) => {
        if (part.type !== "toolCall") return part;
        const long = Object.entries(part.arguments ?? {}).filter(([, value]) => typeof value === "string" && value.length >= 200);
        if (!long.length) return part;
        changed = true;
        return { ...part, arguments: { ...part.arguments,
          ...Object.fromEntries(long.map(([key]) => [key, "[omitted after the plan was approved]"])) } };
      }) };
    }
    return message;
  });
  return changed ? out : undefined;
}

// What task-done runs for a task: the whole suite, so the command has no part left for the model to fill in.
function taskTest(cwd: string): string | undefined {
  const config = projectConfig(cwd);
  return config.testSuite ?? config.pytest;
}

function suitePasses(cwd: string): boolean {
  const suite = projectConfig(cwd).testSuite;
  if (!suite) return false;
  const [program, ...args] = suite.split(" ");
  try {
    execFileSync(program, args, { cwd, stdio: "pipe", timeout: 60_000 });
    return true;
  } catch {
    return false;
  }
}


export default async function planApproval(pi: ExtensionAPI) {
  const { Type } = await import("typebox");
  const parameters = Type.Object({
    path: Type.String({ description: "Repo-relative Markdown path in the tool's artifact folder" }),
    content: Type.String({ description: "Complete Markdown draft" }),
  });
  const savers = [
    { name: SAVE_DESIGN, stage: "design", kind: "specs", label: "Save design draft" },
    { name: SAVE_PLAN, stage: "planning", kind: "plans", label: "Save implementation plan" },
  ] as const;
  for (const { name, stage, kind, label: toolLabel } of savers) {
    const folder = "docs/superpowers/" + kind + "/";
    pi.registerTool({
      name,
      label: toolLabel,
      description: toolLabel + " as Markdown under " + folder + ". Pass the complete draft for each revision.",
      defaultActive: false,
      exposure: "model-only",
      parameters,
      async execute(_id, { path, content }, signal, _onUpdate, ctx) {
        if (stateFor(ctx)?.status !== stage) throw new Error(name + " is available only in the " + stage + " stage.");
        const target = artifactPath(ctx.cwd, path, kind);
        if (!target) throw new Error("Choose a Markdown file under " + folder + " without path aliases.");
        if (!content.trim()) throw new Error("Provide a nonempty Markdown draft.");
        // executing-plans' task-start and task-brief find tasks by their headings: on 2026-12-08 Mellum saved a
        // plan with only Goals / Tasks / Acceptance sections, and every task script call failed in execution.
        // Numbered headings (`### 1. Route`) pass: frozen-pytest-plans renames them to `### Task 1:` after saving.
        if (stage === "planning" && !planTasks(taskHeadings(content).markdown).length) {
          throw new Error("Not saved: the plan has no task headings. Write each task as `### Task 1: <name>`, " +
            "`### Task 2: <name>`, and so on, then call " + SAVE_PLAN + " again.");
        }
        signal?.throwIfAborted();
        const directory = dirname(target);
        mkdirSync(directory, { recursive: true });
        // Replace the complete draft in one step so a partial write cannot replace the previous draft.
        const temporary = mkdtempSync(join(directory, ".save-draft-"));
        try {
          const draft = join(temporary, "draft.md");
          writeFileSync(draft, content, "utf8");
          renameSync(draft, target);
        } finally {
          rmSync(temporary, { recursive: true, force: true });
        }
        const saved = relative(realpathSync(ctx.cwd), target);
        const text = stage === "design" ? "Saved design draft to " + saved + ". Summarize it and stop for approval."
          : "Saved plan to " + saved + ". " + STOP_FOR_APPROVAL;
        return { content: [{ type: "text", text }], details: undefined };
      },
    });
  }

  // The end of the final review. It accepts a verdict only for the commit whose whole diff is in the request,
  // and its result is what tells Pi to report and stop. Each refusal names the one next step.
  pi.registerTool({
    name: SAVE_REVIEW,
    label: "Save final review",
    description: "Record the final review of the plan's changes and end the review. Give a verdict (ready, ready " +
      "with fixes, or not ready), a one- or two-sentence summary, and one line per finding: file:line, what is " +
      "wrong, why it matters. Findings are reported, not fixed.",
    defaultActive: false,
    exposure: "model-only",
    parameters: Type.Object({
      verdict: Type.String({ description: VERDICTS.join(", ") }),
      summary: Type.String({ description: "One or two sentences" }),
      findings: Type.Array(Type.String(), { description: "One line each; empty when there are none" }),
    }),
    async execute(_id, { verdict, summary, findings }, _signal, _onUpdate, ctx) {
      const state = stateFor(ctx);
      if (state?.status !== "approved" || !state.plan) {
        throw new Error(SAVE_REVIEW + " is available only while a plan is being executed.");
      }
      const { left, missing } = taskLeft(ctx, state);
      // Without the plan its tasks cannot be checked, and review-package needs the file too.
      if (missing) throw new Error(`The approved plan ${state.plan} is missing. Restore it, then call \`${SAVE_REVIEW}\` again.`);
      if (left) {
        throw new Error("The plan still has a task to record. " + nextTaskLine(state.plan, left,
          state.progress?.started[left.number], scriptsDir(), { test: taskTest(ctx.cwd) }));
      }
      const accepted = normalVerdict(verdict);
      if (!accepted) throw new Error(`The verdict must be one of: ${VERDICTS.join(", ")}.`);
      const record = state.review ?? {};
      const facts = reviewFacts(ctx, state);
      const step = gateStep(record, facts);
      if (step.kind !== "save") throw new Error(stepLine(step, facts, FINAL_REVIEW_HANDOFF));
      // Pi runs every tool call of one assistant message before the model sees a result, so a read and this
      // call can arrive together. The verdict waits for a request that carried the read.
      if (record.read && !record.read.sent) {
        throw new Error(`The diff's read has not reached you yet. Look at its result first. ${SAVE_LINE}`);
      }
      const saved = savedReview(accepted, summary, findings, facts.command ? record.head : undefined);
      const file = ledgerFile(ctx.cwd, state.plan);
      if (file) {
        const ends = readFileSync(file, "utf8").endsWith("\n");
        appendFileSync(file, (ends ? "" : "\n") + ledgerLines(saved).join("\n") + "\n");
      }
      const { reported: _reported, prompted: _prompted, ...kept } = record;
      pi.appendEntry<PlanState>(ENTRY, { ...state, review: { ...kept, saved } });
      return { content: [{ type: "text", text: `${reviewText(saved)}\n${REPORT}` }], details: undefined };
    },
  });

  let brainstorming: string | undefined;
  let writingPlans: string | undefined;
  let datedStage: string | undefined;
  let executingPlans: string | undefined;
  let approvalNote = false;
  let setAside: string[] = [];
  const scriptsDir = () => (executingPlans ? join(dirname(executingPlans), "scripts") : "executing-plans/scripts");
  // Every skill read so far, adapted the same way in every later request: in planning the brainstorming skill
  // went back to its 15,530-character upstream text (2026-11-27), which also changed the cached prompt prefix.
  const knownSkills = () => [
    brainstorming && { name: "brainstorming", file: brainstorming, adapt: adaptBrainstorming },
    writingPlans && { name: "writing-plans", file: writingPlans, adapt: adaptWritingPlans },
    executingPlans && { name: "executing-plans", file: executingPlans, adapt: adaptExecutingPlans },
  ].filter((skill) => !!skill);
  const stageSkill = (state: PlanState | undefined) => {
    if (state?.status === "design" && brainstorming) return { name: "brainstorming", file: brainstorming, adapt: adaptBrainstorming };
    if (state?.status === "planning" && writingPlans) return { name: "writing-plans", file: writingPlans, adapt: adaptWritingPlans };
    if (state?.status === "approved" && executingPlans) return { name: "executing-plans", file: executingPlans, adapt: adaptExecutingPlans };
  };
  pi.on("before_agent_start", (event, ctx) => {
    brainstorming = event.systemPromptOptions.skills.find((skill) => skill.name === "brainstorming")?.filePath ?? brainstorming;
    writingPlans = event.systemPromptOptions.skills.find((skill) => skill.name === "writing-plans")?.filePath ?? writingPlans;
    executingPlans = event.systemPromptOptions.skills.find((skill) => skill.name === "executing-plans")?.filePath ?? executingPlans;
    const entry = stateEntry(ctx);
    const state = entry?.data as PlanState | undefined;
    if (state) {
      const active = pi.getActiveTools();
      const alreadyDrafting = active.includes(SAVE_DESIGN) || active.includes(SAVE_PLAN);
      if (state.status === "design" || state.status === "planning") {
        const saver = state.status === "design" ? SAVE_DESIGN : SAVE_PLAN;
        if (!alreadyDrafting) pi.appendEntry(TOOLS_BEFORE_DRAFTING, active);
        pi.setActiveTools([...active.filter((name) => READ_TOOLS.has(name)), saver]);
      } else if (alreadyDrafting) {
        // Pi also restores its last tool set when the session is reopened.
        const previous = ctx.sessionManager.getBranch().findLast(
          (item) => item.type === "custom" && item.customType === TOOLS_BEFORE_DRAFTING,
        );
        pi.setActiveTools(previous?.type === "custom" ? previous.data as string[]
          : active.filter((name) => name !== SAVE_DESIGN && name !== SAVE_PLAN));
      }
    }
    // save_review is in the tool list for the whole execution stage, so the list does not change part-way.
    // Execution offers only the project's tools. 2026-11-28: a PyCharm session carried two documentation-lookup
    // tools from a personal Pi package in every execution request; the headless runs that measured this setup
    // never had them. They are set aside for the stage and come back when it ends.
    const tools = pi.getActiveTools();
    if (state?.status === "approved") {
      const allowed = projectConfig(ctx.cwd).tools;
      const extra = allowed ? tools.filter((name) => name !== SAVE_REVIEW && !allowed.includes(name)) : [];
      setAside = [...new Set([...setAside, ...extra])];
      if (extra.length || !tools.includes(SAVE_REVIEW)) {
        pi.setActiveTools([...tools.filter((name) => name !== SAVE_REVIEW && !extra.includes(name)), SAVE_REVIEW]);
      }
    } else if (tools.includes(SAVE_REVIEW) || setAside.length) {
      pi.setActiveTools([...tools.filter((name) => name !== SAVE_REVIEW), ...setAside.filter((name) => !tools.includes(name))]);
      setAside = [];
    }
    // A saved review that no finished reply has carried (the turn was interrupted, or Pi replied with something
    // else) opens the next run, so it still reaches the user.
    if (state?.status === "approved" && state.review?.saved && !state.review.reported) {
      if (!state.review.prompted) pi.appendEntry<PlanState>(ENTRY, { ...state, review: { ...state.review, prompted: true } });
      return { message: { customType: REVIEW_NOTE, content: `${reviewText(state.review.saved)}\n${UNREPORTED}`, display: true } };
    }
    if (approvalNote) {
      approvalNote = false;
      if (state?.status !== "approved" || !state.plan) return;
      const note = planNote(state.plan, planTasks(readFileSync(join(ctx.cwd, state.plan), "utf8")),
        state.progress ?? { started: {}, recorded: [] }, scriptsDir(), [],
        { phase: state.phase, test: taskTest(ctx.cwd) });
      if (note) return { message: { customType: PLAN_NOTE, content: note, display: true } };
      return;
    }
    if (!entry || !state || unlocked(state) || entry.id === datedStage) return;
    datedStage = entry.id;
    // A repair prompt continues planning with a plan already saved. In both 2026-11-27 repair turns the re-attached
    // date and guidance note came last, and Mellum answered it ("update the plan to incorporate FastAPI testing
    // guidance") instead of the request, so a repair gets no note. Plan-check findings come once, at settle.
    if (freshPlan(ctx.cwd, state)) return;
    let content = dateNote(today(), state.status);
    const skill = state.status === "planning" ? projectConfig(ctx.cwd).planningSkill : undefined;
    if (skill) {
      try {
        const path = join(ctx.cwd, skill);
        if (!lstatSync(path).isFile()) throw new Error("Expected a regular file");
        content += `\n\nUse this project guidance while writing the plan (${skill}).\n\n${readFileSync(path, "utf8").trim()}`;
      } catch (error) {
        const reason = (error as NodeJS.ErrnoException).code === "ENOENT" ? "is missing" : "could not be read";
        content += `\n\nWarning: Planning skill \`${skill}\` ${reason}. Continue planning with the available instructions.`;
      }
    }
    return { message: { customType: "plan-date", content, display: true } };
  });

  // Track executing-plans' own scripts from their results: a printed brief and base start a task, a
  // printed ledger line records it. Kept in session entries, since the workspace can be deleted.
  // The plan's tasks and the first with no record yet, from this session's results or the plan's ledger.
  const taskLeft = (ctx: ExtensionContext, state: ApprovedState): { tasks: PlanTask[]; left?: PlanTask; missing?: boolean } => {
    if (!state.plan || !statIfPresent(join(ctx.cwd, state.plan))) return { tasks: [], missing: true };
    const recorded = state.progress?.recorded ?? [];
    const ledger = readLedger(ctx.cwd, state.plan).filter((n) => !(state.staleLedger ?? []).includes(n));
    const tasks = planTasks(readFileSync(join(ctx.cwd, state.plan), "utf8"));
    return { tasks, left: tasks.find((task) => !recorded.includes(task.number) && !ledger.includes(task.number)) };
  };
  // What the review step lines are built from. The package holds commits only, so uncommitted implementation
  // files come first; a package counts for the HEAD it was built at and while its diff is on disk.
  const reviewFacts = (ctx: ExtensionContext, state: ApprovedState): ReviewFacts => ({
    uncommitted: uncommittedImplementation(ctx.cwd, projectConfig(ctx.cwd).implementation),
    head: gitOutput(ctx.cwd, "rev-parse", "HEAD"),
    base: state.head,
    diffExists: !!state.review?.diff && !!statIfPresent(join(ctx.cwd, state.review.diff)),
    command: state.plan ? reviewCommand(state.plan, state.head, executingPlans) : undefined,
  });
  // The one review step that is next, as the compaction summary gives it.
  const finalReviewInstructions = (ctx: ExtensionContext, state: ApprovedState) => {
    const facts = reviewFacts(ctx, state);
    return stepLine(reviewStep(state.review ?? {}, facts), facts, FINAL_REVIEW_HANDOFF);
  };
  // After a step's own result: what still stands before a verdict, whether or not one was saved earlier.
  const nextReviewLine = (ctx: ExtensionContext, state: ApprovedState) => {
    const facts = reviewFacts(ctx, state);
    return stepLine(gateStep(state.review ?? {}, facts), facts, FINAL_REVIEW_HANDOFF);
  };

  pi.on("tool_result", (event, ctx) => {
    const state = stateFor(ctx);
    // A read of the review package's diff counts as far as it went. Mellum often rebuilds an absolute path, so
    // the path is compared repo-relative. A diff that is gone (the workspace was deleted) reopens the package step.
    if (state?.status === "approved" && state.review?.diff && event.toolName === "read" &&
      typeof event.input.path === "string" && repoRelativePath(ctx.cwd, event.input.path) === state.review.diff) {
      const { read: _read, ...kept } = state.review;
      let review: ReviewRecord;
      if (!event.isError) {
        const offset = (event.input as { offset?: unknown }).offset;
        const text = event.content.map((item) => (item.type === "text" ? item.text : "")).join("\n");
        review = { ...kept, read: extendRead(state.review.read, typeof offset === "number" ? offset : undefined,
          text, event.toolCallId) };
      } else if (!statIfPresent(join(ctx.cwd, state.review.diff))) {
        const { diff: _diff, head: _head, ...rest } = kept;
        review = rest;
      } else return;
      const next = { ...state, review };
      pi.appendEntry<PlanState>(ENTRY, next);
      if (review.saved) return;
      return { content: [...event.content, { type: "text", text: nextReviewLine(ctx, next) }] };
    }
    if (event.isError) return;
    if (event.toolName === "read" && typeof event.input.path === "string") {
      const file = resolve(ctx.cwd, event.input.path);
      const skill = stageSkill(state);
      if (skill?.file === file) return { content: event.content.map((part) => part.type === "text"
        ? { ...part, text: skill.adapt(part.text) } : part) };
    }
    if (state?.status === "approved" && event.toolName === "find" && executingPlans) {
      const pattern = (event.input as { pattern?: unknown }).pattern;
      const found = event.content.map((item) => (item.type === "text" ? item.text : "")).join("\n");
      if (typeof pattern !== "string" || !found.trimStart().startsWith("No files found")) return;
      const files = packageFiles(dirname(dirname(executingPlans)), pattern)
        .map((file) => `\`${repoRelativePath(ctx.cwd, file) ?? file}\``);
      if (!files.length) return;
      return { content: [...event.content, { type: "text", text: "`find` skips git-ignored folders, and the " +
        `Superpowers package is installed in one. It is at ${files.join(", ")}; use that path as written.` }] };
    }
    if (state?.status !== "approved" || !state.plan || event.toolName !== "bash") return;
    const command = (event.input as { command?: unknown }).command;
    if (typeof command !== "string") return;
    if (/(?:^|\/)review-package['"]?(?:\s|$)/.test(command)) {
      let next: ApprovedState | undefined;
      const content = event.content.map((part) => {
        if (part.type !== "text") return part;
        const text = part.text.replace(/^wrote (.+\.diff): (\d+ commit\(s\), \d+ bytes)$/m, (line, file, stats) => {
          const diff = repoRelativePath(ctx.cwd, file);
          if (!diff) return line;
          // The last task's result opens the review, but only when the guard saw it and the suite passed then.
          // Once every task is recorded the package opens it too; otherwise save_review would ask for a package
          // that is never recorded. Before that: give the path and track nothing.
          const tasks = state.review ? undefined : taskLeft(ctx, state);
          const open = state.review ?? (tasks?.left || tasks?.missing ? undefined : {});
          if (!open) return `wrote ${diff}: ${stats}\nUse \`read\` with the repo-relative path \`${diff}\`.`;
          // A new package starts the read again. It counts for the commit its range ends at, which the package
          // names on its first line; a package that ends behind HEAD leaves the newest changes unreviewed.
          const { read: _read, head: _head, dropped: _dropped, tooBig: _tooBig, ...kept } = open;
          const tip = readFileSync(join(ctx.cwd, diff), "utf8").split("\n", 1)[0].match(/^# Review package: \S+?\.\.(\S+)$/)?.[1];
          const head = tip && gitOutput(ctx.cwd, "rev-parse", "--verify", "--quiet", `${tip}^{commit}`);
          const scoped = implementationDiff(ctx.cwd, diff, projectConfig(ctx.cwd).implementation);
          next = { ...state, review: { ...kept, diff: scoped ?? diff, ...(head ? { head } : {}) } };
          // Only the file to read is named: with the package named first, 1 of 4 runs read that one instead.
          return `wrote ${scoped ?? diff}: ${stats}\n${nextReviewLine(ctx, next)}`;
        });
        return { ...part, text };
      });
      if (next) pi.appendEntry<PlanState>(ENTRY, next);
      return { content };
    }
    // 2026-11-28: one run of 25 saw the commit sentence, ran review-package instead, and the phase was not marked
    // done. The review command is given only once nothing is left to commit.
    if (!state.review?.saved && /\bgit\s+(?:-[cC]\s+\S+\s+)*commit\b/.test(command)) {
      const { tasks, left, missing } = state.review ? { tasks: [], left: undefined, missing: false } : taskLeft(ctx, state);
      if (state.review || (tasks.length && !left && !missing)) {
        return { content: [...event.content, { type: "text", text: nextReviewLine(ctx, state) }] };
      }
    }
    // The plan path may be quoted; the scripts take it either way.
    const script = command.match(/executing-plans\/scripts\/(task-start|task-done)\s+["']?([^\s"']+)["']?\s+(\d+)\b/);
    if (!script || resolve(ctx.cwd, script[2]) !== resolve(ctx.cwd, state.plan)) return;
    const text = event.content.map((item) => (item.type === "text" ? item.text : "")).join("\n");
    const n = Number(script[3]);
    const progress = structuredClone(state.progress ?? { started: {}, recorded: [] });
    let finish: string | undefined;
    if (script[1] === "task-start") {
      const brief = text.match(/^brief: (.+)$/m)?.[1];
      const base = text.match(/^base: (\S+)$/m)?.[1];
      if (!brief || !base) return;
      progress.started[n] = { brief: brief.trim(), base };
      const test = taskTest(ctx.cwd);
      if (test) finish = `Finish Task ${n} with \`${taskDoneCommand(scriptsDir(), state.plan, n, base, test)}\`.`;
    } else {
      if (!new RegExp(`^ledger: Task ${n}: complete\\b`, "m").test(text) || progress.recorded.includes(n)) return;
      progress.recorded.push(n);
    }
    pi.appendEntry<PlanState>(ENTRY, { ...state, progress });
    if (finish) return { content: [...event.content, { type: "text", text: finish }] };
    if (script[1] === "task-done") {
      const tasks = planTasks(readFileSync(join(ctx.cwd, state.plan), "utf8"));
      if (tasks.length && tasks.every((task) => progress.recorded.includes(task.number)) && suitePasses(ctx.cwd)) {
        // The review package holds commits only, and the finish step leaves the phase unmarked while
        // implementation files are uncommitted: on 2026-11-27 that happened in 3 of 6 runs. So the first
        // review step is the commit, when one is needed.
        const opened = { ...state, progress, review: state.review ?? {} };
        pi.appendEntry<PlanState>(ENTRY, opened);
        return { content: [...event.content, { type: "text", text: `${ALL_DONE}\n${finalReviewInstructions(ctx, opened)}` }] };
      }
      const next = tasks.find((task) => !progress.recorded.includes(task.number));
      if (next) {
        return { content: [...event.content, { type: "text", text: nextTaskLine(state.plan, next,
          progress.started[next.number], scriptsDir(), { test: taskTest(ctx.cwd) }) }] };
      }
    }
  });

  // A compaction can drop the execution prompt and the task workflow (2026-11-25 PyCharm run): restate where
  // Pi is. "steer" reaches the next model call of a running turn; when idle it waits for the next prompt.
  // Pi can compact after a run has ended; a steering message then would start a turn by itself.
  let runEnded = false;
  pi.on("agent_start", () => { runEnded = false; });
  pi.on("agent_end", (event, ctx) => {
    runEnded = true;
    // A review counts as reported when a run ends normally with the verdict in its last reply. A new prompt does
    // not mark it: the user can interrupt after save_review and before Pi has said anything.
    const state = stateFor(ctx);
    if (state?.status !== "approved" || !state.review?.saved || state.review.reported) return;
    const last = event.messages.findLast((message) => message.role === "assistant");
    if (last?.role !== "assistant" || last.stopReason !== "stop") return;
    const reply = last.content.map((part) => (part.type === "text" ? part.text : "")).join("\n");
    // The reply must state this verdict: "ready" is also inside "already" and inside the other two verdicts.
    if (!replyGives(reply, state.review.saved.verdict)) return;
    pi.appendEntry<PlanState>(ENTRY, { ...state, review: { ...state.review, reported: true } });
  });

  const currentNote = (ctx: ExtensionContext, state: PlanState) => {
    if (state.status !== "approved" || !state.plan || !statIfPresent(join(ctx.cwd, state.plan))) return;
    const progress = state.progress ?? { started: {}, recorded: [] };
    // A ledger from an earlier rehearsal of the same plan name is not this run's progress.
    const ledger = readLedger(ctx.cwd, state.plan).filter((n) => !(state.staleLedger ?? []).includes(n));
    const recorded = [...new Set([...progress.recorded, ...ledger])];
    const log = state.head ? gitOutput(ctx.cwd, "log", "--oneline", "--reverse", `${state.head}..HEAD`) : undefined;
    return planNote(state.plan, planTasks(readFileSync(join(ctx.cwd, state.plan), "utf8")),
      { ...progress, recorded }, scriptsDir(), log ? log.split("\n") : [],
      { phase: state.phase, test: taskTest(ctx.cwd) });
  };

  // During execution the guard writes the compaction summary from what it tracks, so a compaction
  // costs no model call. Mellum's summaries took a median 64 s (4,000 to 12,000 reasoning tokens for
  // a summary of about 1,200), two hit the output cap after 174 and 207 s, and one said Pi was still
  // waiting to choose an execution approach. The latest exchanges are kept as usual.
  pi.on("session_before_compact", (event, ctx) => {
    const before = stateFor(ctx);
    if (before?.status !== "approved" || !before.plan) return;
    const plan = before.plan;
    let state: ApprovedState = before;
    // A verdict is worth something only with the diff in the request. When this compaction drops the read of
    // it, the read no longer counts and save_review asks for it again, for a first review or a later one. Stored
    // now, before the summary names the step; a compaction that then fails costs one extra read.
    if (state.review?.read && readDropped(event.branchEntries as BranchEntry[],
      event.preparation.firstKeptEntryId, state.review.read.calls)) {
      // A diff that one read could not hold, or one already dropped once, will not fit: reading it again only
      // leads to the next compaction. That ends the review with no verdict.
      const { read, ...kept } = state.review;
      const dropped = (kept.dropped ?? 0) + 1;
      const tooBig = read.through > 0 || dropped > 1;
      state = { ...state, review: { ...kept, dropped, ...(tooBig ? { tooBig } : {}) } };
      pi.appendEntry<PlanState>(ENTRY, state);
    }
    const note = currentNote(ctx, state);
    // Until the last task's result has confirmed the suite, the summary still asks for it.
    const summary = compactionSummary(plan, note, gitOutput(ctx.cwd, "status", "--short") ?? "",
      event.preparation.fileOps, state.phase,
      (state.review ? "" : "Run the full test suite. ") + finalReviewInstructions(ctx, state));
    return { compaction: { summary, firstKeptEntryId: event.preparation.firstKeptEntryId,
      tokensBefore: event.preparation.tokensBefore } };
  });

  // Planning-stage tool results (skill text, file reads) are 10 to 14K tokens of a 60K window when
  // execution starts. After approval each is replaced by a stub in the request; the call and its
  // result keep their place, so the conversation stays well formed. On 2026-11-27 the earlier stages' skill
  // text and saved drafts were another 5,500 tokens or so, and the final review compacted in 5 of 11 full runs,
  // each time within a few thousand tokens of fitting; they get the same stubs.
  pi.on("context", (event, ctx) => {
    const state = stateFor(ctx);
    // This request carries whatever was read of the review diff; from here a verdict can rest on it.
    if (state?.status === "approved" && state.review?.read && !state.review.read.sent) {
      pi.appendEntry<PlanState>(ENTRY, { ...state, review: { ...state.review, read: { ...state.review.read, sent: true } } });
    }
    let messages: ContextMessage[] | undefined;
    for (const skill of knownSkills()) {
      messages = projectSkill(messages ?? event.messages, skill.name, skill.file, skill.adapt) ?? messages;
    }
    if (state?.status === "approved" && state.approvedAt) {
      messages = stubPlanningResults(messages ?? event.messages, state.approvedAt, "executing-plans", SAVE_DESIGN) ?? messages;
    }
    return messages ? { messages } : undefined;
  });

  pi.on("session_compact", (event, ctx) => {
    const state = stateFor(ctx);
    if (!state) return;
    const note = currentNote(ctx, state);
    if (!note) return;
    const deliverAs = runEnded && !event.willRetry ? "nextTurn" : "steer";
    pi.sendMessage({ customType: PLAN_NOTE, content: note, display: true }, { deliverAs });
  });

  pi.on("input", (event, ctx) => {
    if (event.source !== "interactive" && event.source !== "rpc") return;
    const prompts = projectConfig(ctx.cwd).prompts;
    if (!prompts) return;
    const design = matchPrompt(prompts.design, event.text)?.phase;
    if (design !== undefined) {
      pi.appendEntry<PlanState>(ENTRY, { status: "design", phase: design });
      return;
    }
    const planning = matchPrompt(prompts.plan, event.text)?.phase;
    if (planning !== undefined) {
      // A repair prompt ("Reread the saved Phase 4 plan…") also matches. Keep the baseline from when planning
      // began, so a plan saved earlier in this stage stays approvable even if the repair saves nothing new.
      const current = stateFor(ctx);
      const continuing = current?.status === "planning" && current.phase === planning ? current : undefined;
      pi.appendEntry<PlanState>(ENTRY, {
        status: "planning", phase: planning, previousPlans: continuing?.previousPlans ?? savedPlans(ctx.cwd),
        ...(continuing?.repairNudged ? { repairNudged: true } : {}),
      });
      return;
    }
    if (matchPrompt(prompts.finish, event.text) && stateFor(ctx)?.status === "approved") {
      // With tasks left, keep-branch refuses to mark the phase done; stay approved so execution can resume.
      if (unrecordedTasks(ctx.cwd, ctx.sessionManager.getBranch())?.left.length) return;
      pi.appendEntry<PlanState>(ENTRY, { status: "finished", phase: stateFor(ctx)?.phase });
      return;
    }
    if (!matchPrompt(prompts.approve, event.text)) return;
    const state = stateFor(ctx);
    if (!state || unlocked(state)) return;
    const plan = freshPlan(ctx.cwd, state);
    if (!event.streamingBehavior && ctx.isIdle() && plan) {
      pi.appendEntry<PlanState>(ENTRY, {
        status: "approved", phase: state.phase, plan, progress: { started: {}, recorded: [] },
        head: gitOutput(ctx.cwd, "rev-parse", "HEAD"), staleLedger: readLedger(ctx.cwd, plan), approvedAt: Date.now(),
      });
      approvalNote = true;
      return;
    }
    ctx.ui.notify(`${label(state?.phase)} is still locked. Approve after Pi has saved its plan and stopped.`, "warning");
    return { action: "handled" };
  });

  // Planning ends with Mellum's reply. If the saved plan still has a mechanical finding, Pi makes one more request,
  // with the findings as its last message (Mellum answers the last message, not one inside a tool result: 0 of 7
  // rereads revised a plan). Once per planning stage; after that the presenter sees the findings instead.
  pi.on("agent_before_settle", (event, ctx) => {
    const state = stateFor(ctx);
    if (state?.status !== "planning" || event.outcome !== "completed") return;
    const plan = freshPlan(ctx.cwd, state);
    const findings = plan && planFindings(ctx.cwd, plan);
    if (!findings) return;
    if (state.repairNudged) {
      ctx.ui.notify(findings, "warning");
      return;
    }
    return {
      entries: [...event.entries,
        { type: "custom", customType: ENTRY, data: { ...state, repairNudged: true } },
        { type: "custom_message", customType: PLAN_CHECK, content: findings, display: true }],
      continue: true,
    };
  });

  pi.on("tool_call", (event, ctx) => {
    const state = stateFor(ctx);
    if (!state || unlocked(state) || READ_TOOLS.has(event.toolName)) return;
    const input = event.input as Record<string, unknown>;
    if (state.status === "design") {
      if (event.toolName === SAVE_DESIGN) return;
      return { block: true, reason: `${blockedCall(event.toolName, input)} ${designOnly(state.phase)}` };
    }
    if (event.toolName === SAVE_PLAN) return;
    const saved = Object.entries(savedPlans(ctx.cwd)).find(([path, hash]) => hash !== state.previousPlans[path]);
    const guidance = saved ? planSaved(state.phase, saved[0]) : planOnly(state.phase, writingPlans);
    return { block: true, reason: `${blockedCall(event.toolName, input)} ${guidance}` };
  });
}
