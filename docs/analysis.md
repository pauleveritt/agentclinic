# Analyzing runs

`ac table` answers "which setup is faster and more reliable". This page is about the next question: why.

## Ask your agent to analyze the last run

Open this repository in a coding agent with the `agentclinic-analyze` skill and say:

> Analyze the last run.

The skill finds the newest timestamped run across setups, arms and modes, then checks its reports and the relevant
stage output, Pi session and server log. It explains the outcome and timings using recorded evidence, calls out
uncertainty, and treats an active or incomplete run as partial instead of falling back to an older success. It
doesn't change saved results. For a specific run, give the agent its path; for a manual investigation, use the
steps below.

## Start with the table and the checks

```bash
uv run ac table                    # Phase 2 runs
uv run ac table --mode p2-4        # chained runs, per phase
cat results/SETUP/ARM/p2/RUN/check.json
```

A column whose "Phase done" is below its run count has failed runs: read their `check.json` first. Missing test
files, a failing suite or an unmarked roadmap each point at a different stage.

## Inspect one run's telemetry

Replace the placeholders with a directory under `results/SETUP/ARM/`; `MODE` is `p2` or `p2-4`. These commands
read the saved reports and list the driver's per-stage output:

```bash
RUN=results/SETUP/ARM/MODE/RUN-ID
python3 -m json.tool "$RUN/meta.json"
python3 -m json.tool "$RUN/check.json"
python3 -m json.tool "$RUN/metrics.json"
printf '%s\n' "$RUN"/stages/*.txt
sed -n '1,240p' "$RUN/stages/2-execute.txt"
```

`meta.json` records each stage's start and end times, timeouts and model errors. `check.json` explains whether
the phase passed and why; `metrics.json` summarizes tokens, tool calls, errors, compactions and rates by stage and
phase. The `stages/*.txt` files contain the driver's output for each prompt and follow-up. Read the relevant one
first for a concise timeline of what the agent reported.

For the full conversation, inspect `session.jsonl`. It is JSON Lines, not one JSON document: each record has a
timestamp, and message records include assistant replies and tool results. The stage windows in `meta.json`
connect those records to the per-stage metrics; use the timestamps to narrow in on what happened, and look for
tool results marked `isError` when diagnosing a failed command. `server.log` records the backend's own prefill and
generation timings. Compare those with the session metrics: a slow server request suggests model/server time,
while a long gap around a tool result points to work done by the tool or the machine. Treat these as evidence for
a diagnosis, not proof of a cause by themselves.

If the run was interrupted before final reports were saved, inspect whichever `stages/*.txt`, `session.jsonl`,
`server.log` and `meta.json` files exist; don't assume `check.json` or `metrics.json` is present. To refresh metrics
when the session and metadata are available, `uv run ac metrics "$RUN"` recomputes and overwrites `metrics.json`.
`uv run ac check "$RUN"` re-grades the saved work bundle and prints the result; it reads the existing `check.json`
as its phase baseline but does not replace that file.

## Where did the time go?

A slow stage has one of three causes. Tell them apart before blaming the model or the server.

1. **More tokens.** Compare the stage's output tokens with other runs (`metrics.json`, `stages`). Thinking is
   counted in output; a model that thinks twice as long takes twice as long. Plan re-saves (the extensions
   rewrite a plan and the model sends it again) show up here too.
2. **Slower tokens.** Compare the stage's generation rate with the same setup's other runs. A rate that falls
   over a session while the context stays small is the machine heating up. A rate that falls as the context grows
   is the per-token cost of a long KV cache, which hits dense models (Bonsai) harder than mixture-of-experts
   models (Qwen4, Mellum).
3. **More reading.** Many replies with large new input mean the prompt cache was not reused: a stage change that
   rewrites the system prompt, a compaction, or a server without prompt caching. The server log's prompt eval
   lines show each re-read.

Tool time (tests, `uv sync`) is the gap between a tool call and its result; it is usually small, except when a
model starts a server in the foreground.

## The decomposition

This is how the earlier shootout explained why Bonsai took 18 to 25 minutes where Qwen4 took 7 (by Fable, from the
session file and the server log):

1. For each reply, take its output tokens, new input, cached input and seconds from the session.
2. Split its seconds into prefill (new input ÷ the server's prefill rate at that depth) and generation (the rest).
3. Group by stage and by context depth (0 to 10K, 10K to 30K, 30K and over).
4. Compare totals between runs: how much of the difference is more tokens at the same rate, and how much is the
   same tokens at a lower rate.

For Bonsai the answer was mostly slower tokens at depth plus more thinking, with heat on top; drafting made little
difference. A prompt for doing the same with an agent:

> Read `results/A/.../session.jsonl`, `server.log` and `metrics.json`, and the same files for run B. For each
> stage, split the time into prefill, generation and tool time, and generation into tokens and rate by context
> depth. Explain the difference in total time between A and B in at most five causes, largest first, with the
> seconds each accounts for.

The `agentclinic-analyze` skill in `.agents/skills/` does this.

## Looking at the code

```bash
git clone -q results/SETUP/ARM/p2/RUN/work.bundle /tmp/run && cd /tmp/run
git log --oneline START..HEAD   # START: start_commit in meta.json (dev moves when the finish merges)
uv sync && uv run pytest -q
```

The work tree itself stays in `work/` until you delete it.
