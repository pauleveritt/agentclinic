import { readFileSync, statSync } from "node:fs";
import { resolve } from "node:path";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

// Pi's edit needs the old text to match the file exactly, and its error does not show what the file has, so the
// model retries from the same wrong memory. In 61 full runs (2026-11-27/28), 49 of 191 failed edits differed from
// the file only in whitespace, in 10 runs; one run sent the same such edit 28 times (190 seconds), and a PyCharm
// session sent one 16 times, with one blank line where the file had two. Counted by replaying each run's files.
// Such an edit gets the file's own text before it runs. Backslash differences (67 of the 191, 66 in one run) are
// left alone: a backslash carries meaning that a blank line does not.

const escape = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** The file's own text where `oldText` matches it in exactly one place once runs of whitespace are treated as
 * equal. Undefined when the old text is already in the file, is nowhere in it, or fits more than one place.
 * Whitespace at the ends of the old text must be in the file as sent: the new text was written to follow the
 * same ends, so guessing them would add or drop a line. */
export function fileText(file: string, oldText: string): string | undefined {
  if (file.includes(oldText)) return;
  const words = oldText.trim().split(/\s+/).filter(Boolean);
  if (!words.length) return;
  const matches = [...file.matchAll(new RegExp(words.map(escape).join("\\s+"), "g"))];
  if (matches.length !== 1) return;
  const start = matches[0].index, end = start + matches[0][0].length;
  const lead = oldText.match(/^\s*/)?.[0] ?? "", trail = oldText.match(/\s*$/)?.[0] ?? "";
  if (file.slice(Math.max(0, start - lead.length), start) !== lead || file.slice(end, end + trail.length) !== trail) return;
  return lead + matches[0][0] + trail;
}

const LARGEST = 1_000_000;

export default function editWhitespace(pi: ExtensionAPI) {
  const repaired = new Map<string, { path: string; edits: number }>();

  pi.on("tool_call", (event, ctx) => {
    if (event.toolName !== "edit") return;
    const input = event.input as { path?: unknown; edits?: unknown };
    if (typeof input.path !== "string" || !Array.isArray(input.edits)) return;
    let file: string;
    try {
      const target = resolve(ctx.cwd, input.path);
      const stat = statSync(target);
      if (!stat.isFile() || stat.size > LARGEST) return;
      file = readFileSync(target, "utf8");
    } catch {
      return;
    }
    let edits = 0;
    for (const edit of input.edits as unknown[]) {
      if (!edit || typeof edit !== "object") continue;
      const piece = edit as { oldText?: unknown };
      if (typeof piece.oldText !== "string") continue;
      const own = fileText(file, piece.oldText);
      if (own === undefined) continue;
      piece.oldText = own;
      edits += 1;
    }
    if (edits) repaired.set(event.toolCallId, { path: input.path, edits });
  });

  // Say what was done, once: the model's picture of the file's whitespace was wrong and stays wrong otherwise.
  pi.on("tool_result", (event) => {
    const done = repaired.get(event.toolCallId);
    if (!done) return;
    repaired.delete(event.toolCallId);
    if (event.isError) return;
    return { content: [...event.content, { type: "text" as const, text: `The old text of ${done.edits} ` +
      `edit${done.edits === 1 ? "" : "s"} differed from ${done.path} only in whitespace; the file's own text was used.` }] };
  });
}
