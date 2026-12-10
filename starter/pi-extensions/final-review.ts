// The final review of an approved plan: which step comes next, what each step line says, and what the
// save_review tool stores and returns. Pure rules; plan-approval.ts supplies the facts and keeps the record.
//
// 2026-11-28: in 25 full runs the review took a quarter of execution time and 6 of 23 reviews compacted and
// started over. The hand-off pointed at a template written for a reviewer subagent, and nothing defined the end.
// An exact next command at the end of a result was followed 111 of 114 times, so each step names the next.

export const SAVE_REVIEW = "save_review";
export const VERDICTS = ["ready", "ready with fixes", "not ready"] as const;
export type Verdict = (typeof VERDICTS)[number];

/** `head` is the commit the review covers; absent where the project has no commits to name. */
export interface SavedReview { verdict: Verdict; summary: string; findings: string[]; head?: string }
/** `through` is the last line read without a gap; `calls` are the reads that got there. `sent` is set once a
 * model request has carried those reads: Pi runs a whole batch of tool calls before the model sees any result.
 * `tooLong` is a line Pi's read cannot return. */
export interface ReadProgress { through: number; done: boolean; calls: string[]; sent?: boolean; tooLong?: number }
/** `dropped` counts compactions that dropped the diff's read; `tooBig` marks a diff that will not stay in the
 * request. Both start again with a new package. */
export interface ReviewRecord { diff?: string; head?: string; read?: ReadProgress; saved?: SavedReview;
  reported?: boolean; prompted?: boolean; dropped?: number; tooBig?: boolean }
/** `command` is the review-package call; undefined when no approval commit or skill path is known. `base` is the
 * approval commit, `head` the current one. */
export interface ReviewFacts { uncommitted: string[]; head?: string; base?: string; diffExists: boolean; command?: string }
export type ReviewStep =
  | { kind: "commit"; files: string[] } | { kind: "package" } | { kind: "read"; diff: string; from: number }
  | { kind: "save" } | { kind: "blocked"; why: string } | { kind: "report"; review: SavedReview; prompted: boolean }
  | { kind: "done"; review: SavedReview };

export const REPORT = "Report this review to the user as it stands and stop for human verification. Do not fix the " +
  "findings. The user's finish prompt runs the checks and marks the phase done.";
export const UNREPORTED = "This review has not reached the user. Include it in your reply, then carry on with the " +
  "user's latest request.";
export const SAVE_LINE = "Next: call `save_review`. Check the diff against the plan: is anything a task asked for " +
  "missing or different, does a test exercise each new behaviour, and is there a bug you can point to by file and " +
  "line? Do not change any files.";

const TELL = "Tell the user and stop for human verification.";

/** What still stands between Pi and an accepted verdict; "save" when nothing does. Where no verdict can be
 * given at all the step is "blocked": it says why and what to do, so no state is a dead end and none lets a
 * verdict through without a diff. */
export function gateStep(record: ReviewRecord, facts: ReviewFacts): ReviewStep {
  if (facts.uncommitted.length) return { kind: "commit", files: facts.uncommitted };
  if (!facts.command) {
    // No approval commit: the project has no history to package, and the verdict covers the work as it stands.
    if (!facts.base) return { kind: "save" };
    return { kind: "blocked", why: `No review package can be built: the executing-plans skill's scripts were not found. ${TELL}` };
  }
  if (facts.head === facts.base) {
    // review-package rejects an empty range.
    return { kind: "blocked", why: "Nothing has been committed since the plan was approved, so there is no diff to " +
      `review. If the plan's changes are not committed yet, commit them and then run \`${facts.command}\`. If there ` +
      `are none, ${TELL[0].toLowerCase()}${TELL.slice(1)}` };
  }
  if (!record.diff || record.head !== facts.head || !facts.diffExists) return { kind: "package" };
  if (record.tooBig) {
    // 2026-11-28: a 70KB diff went round between read and compaction until the session was stopped.
    return { kind: "blocked", why: `\`${record.diff}\` is too large to stay in the request, so it cannot be reviewed ` +
      `here and no verdict can be saved. ${TELL}` };
  }
  if (record.read?.tooLong) {
    return { kind: "blocked", why: `Line ${record.read.tooLong} of \`${record.diff}\` is too long for \`read\`, so the ` +
      `diff cannot be read whole and no verdict can be saved. ${TELL}` };
  }
  if (!record.read?.done) return { kind: "read", diff: record.diff, from: (record.read?.through ?? 0) + 1 };
  return { kind: "save" };
}

/** The step to name: a saved review is reported once and is then done, whatever has changed since. */
export function reviewStep(record: ReviewRecord, facts: ReviewFacts): ReviewStep {
  if (!record.saved) return gateStep(record, facts);
  return record.reported ? { kind: "done", review: record.saved }
    : { kind: "report", review: record.saved, prompted: !!record.prompted };
}

const oneLine = (text: string) => text.replace(/\s+/g, " ").trim();
const at = (review: SavedReview) => (review.head ? ` at ${review.head.slice(0, 7)}` : "");

/** `fallback` is the hand-off used where no review package can be built. */
export function stepLine(step: ReviewStep, facts: ReviewFacts, fallback: string): string {
  switch (step.kind) {
    case "commit":
      return `Not committed yet: ${step.files.join(", ")}. The review reads commits, and the finish step will not ` +
        "mark the phase done while they are uncommitted.\n" +
        `Next: commit them with \`git add ${step.files.join(" ")}\` and then \`git commit\`.`;
    case "package":
      return `Next: the final review. Run \`${facts.command}\` from the project root.`;
    case "read":
      return step.from > 1 ? `Next: \`read\` \`${step.diff}\` with \`offset\` ${step.from} for the rest.`
        : `Next: \`read\` \`${step.diff}\`.`;
    case "blocked":
      return step.why;
    case "save":
      return facts.command ? SAVE_LINE : `${fallback} Record the review with \`${SAVE_REVIEW}\`.`;
    case "report":
      return `${reviewText(step.review)}\n${step.prompted ? UNREPORTED : REPORT}`;
    case "done":
      return `The final review is recorded (\`${step.review.verdict}\`${step.review.head
        ? ` at \`${step.review.head.slice(0, 7)}\`` : ""}). Carry on with the user's latest request.`;
  }
}

/** Mellum's JSON breaks more often than its wording: accept any case and spacing of the three values. */
export function normalVerdict(value: string): Verdict | undefined {
  const wanted = oneLine(value).toLowerCase();
  return VERDICTS.find((verdict) => verdict === wanted);
}

export function reviewText(review: SavedReview): string {
  const findings = review.findings.map(oneLine).filter(Boolean);
  return [`Final review: ${review.verdict}${at(review)}`, oneLine(review.summary),
    findings.length ? `Findings:\n${findings.map((finding) => `- ${finding}`).join("\n")}` : "Findings: none."].join("\n");
}

/** What the tool keeps: each text on one line, empty findings dropped, the commit the package was built at. */
export function savedReview(verdict: Verdict, summary: string, findings: string[], head?: string): SavedReview {
  return { verdict, summary: oneLine(summary), findings: findings.map(oneLine).filter(Boolean), ...(head ? { head } : {}) };
}

/** The skill's own ledger line for a self-review, then one line per finding. */
export function ledgerLines(review: SavedReview): string[] {
  return [`Final review: self-review (no subagent tool): ${review.verdict}${at(review)}`,
    ...review.findings.map(oneLine).filter(Boolean).map((finding) => `Final: finding (reported, not fixed): ${finding}`)];
}

// Pi's read ends a cut-off result with "[… Use offset=N to continue.]": at 2,000 lines, at 50KB, or at the
// call's own limit.
const CONTINUES = /Use offset=(\d+) to continue\.\]\s*$/;
// A line over 50KB comes back as this notice alone, with a shell command in place of the line.
const TOO_LONG = /^\[Line (\d+) is [^\]]*exceeds [^\]]*limit\./;

/** A read counts as far as it went, and only when it starts where the last one stopped (or before).
 * `offset` is the read call's 1-based start line; `text` is the read's result text. */
export function extendRead(read: ReadProgress | undefined, offset: number | undefined, text: string, callId: string): ReadProgress {
  const so = read ?? { through: 0, done: false, calls: [] };
  if ((offset ?? 1) > so.through + 1) return so;
  // What this read adds has not been in a model request yet.
  const { sent: _sent, ...seen } = so;
  const tooLong = text.trimStart().match(TOO_LONG)?.[1];
  if (tooLong) return { ...seen, done: false, tooLong: Number(tooLong) };
  const next = text.match(CONTINUES)?.[1];
  const calls = [...so.calls, callId];
  if (so.done || !next) return { ...seen, done: true, calls };
  return { ...seen, through: Math.max(so.through, Number(next) - 1), done: false, calls };
}

export interface BranchEntry { id: string; type: string; message?: { role?: string; toolCallId?: string } }

/** True when any of `calls` has its tool result before the first kept entry: a compaction drops those. */
export function readDropped(entries: BranchEntry[], firstKeptEntryId: string, calls: string[]): boolean {
  const kept = entries.findIndex((entry) => entry.id === firstKeptEntryId);
  if (kept < 0) return false;
  return entries.slice(0, kept).some((entry) => entry.type === "message" && entry.message?.role === "toolResult" &&
    !!entry.message.toolCallId && calls.includes(entry.message.toolCallId));
}

// The pinned executing-plans skill, as far as it describes the final review. It sends Pi to a reviewer template
// it cannot use and into a fix pass; the request gets this instead. Each part is replaced only when its text is
// found, so a changed skill is left as it is.
const FIX_BOX = "Re-grade, then: Critical/Important → ONE fix pass, each fix RED→GREEN + green suite; Minor → ledger";
const CLEAN_BOX = "Final review clean: delete this plan's workspace";
const SAVE_BOX = `${SAVE_REVIEW}: report the findings, fix nothing`;
const FINISH_BOX = "Use superpowers:finishing-a-development-branch";
const FIX_ROWS = ['| "The fix is obvious, no need for a failing test first"', '| "I\'ll fix the minors too while I\'m in there"'];

/** `reportAndStop` is the sentence that ends the skill's work in this project. */
export function adaptFinalReview(text: string, reportAndStop: string): string {
  let out = text;
  // The Final Review and Finish sections: the reviewer template, the fix pass, the lists of rulings and deferred
  // minors, and deleting the workspace that holds the ledger.
  const from = out.search(/^## Final Review$/m);
  const to = out.search(/^## Common Rationalizations$/m);
  if (from >= 0 && to > from) {
    out = `${out.slice(0, from)}## Final Review\n\nWhen every task is recorded, each tool result names the next step: ` +
      "commit what is left, run\n`review-package`, `read` the diff it prints, then call `" + SAVE_REVIEW +
      "` with a verdict, a short summary and\none line per finding. Findings are reported, not fixed. " +
      `${reportAndStop}.\n\n${out.slice(to)}`;
  }
  // The process diagram: the fix-pass box becomes the save, and the workspace box goes.
  if (out.includes(`"${FIX_BOX}"`) && out.includes(`"${CLEAN_BOX}"`)) {
    const lines = out.replaceAll(FIX_BOX, SAVE_BOX).split("\n");
    const last = lines.findLastIndex((line) => line.includes(CLEAN_BOX));
    lines[last] = `${lines[last].match(/^\s*/)?.[0] ?? ""}"${SAVE_BOX}" -> "${FINISH_BOX}";`;
    out = lines.filter((line) => !line.includes(CLEAN_BOX)).join("\n");
  }
  // The rationalizations about fixing review findings.
  if (FIX_ROWS.every((row) => out.includes(`\n${row}`))) {
    out = out.split("\n").filter((line) => !FIX_ROWS.some((row) => line.startsWith(row))).join("\n");
  }
  return out;
}

/** Whether a reply states this verdict. "ready" is inside the other two verdicts and inside "already", so it
 * counts only as a word that is not part of "not ready" or "ready with fixes". */
export function replyGives(reply: string, verdict: Verdict): boolean {
  const text = oneLine(reply).toLowerCase();
  const pattern = verdict === "ready" ? /(?<![a-z])(?<!not )ready(?! with fixes)(?![a-z])/
    : new RegExp(`(?<![a-z])${verdict}(?![a-z])`);
  return pattern.test(text);
}
