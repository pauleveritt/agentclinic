import { isAbsolute, relative, resolve } from "node:path";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

// On 2026-12-08 Mellum's design claimed models.py already existed, so planning ran `find models.py` from `/`
// twice. Each result was about 51 KB of paths from other projects' temporary folders; the 60K context
// compacted seven times, and Mellum went on to read files in those folders. Searches stay inside the project.
// `read` is left alone: skills and Superpowers scripts are named by absolute path.

const SEARCHES = new Set(["find", "grep", "ls"]);

/** Whether a search path given to find, grep or ls points outside the project folder. */
export function outsideProject(cwd: string, path: unknown): boolean {
  if (typeof path !== "string" || !path.trim()) return false;
  const expanded = path.trim().replace(/^~(?=$|\/)/, process.env.HOME ?? "~");
  const target = relative(resolve(cwd), resolve(cwd, expanded));
  return target === ".." || target.startsWith("../") || isAbsolute(target);
}

export default function projectSearch(pi: ExtensionAPI) {
  pi.on("tool_call", (event, ctx) => {
    if (!SEARCHES.has(event.toolName) || !outsideProject(ctx.cwd, (event.input as { path?: unknown }).path)) return;
    return {
      block: true,
      reason: "Search inside the project only. A file that is not found here does not exist yet: " +
        "the plan creates it.",
    };
  });
}
