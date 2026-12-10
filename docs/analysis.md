# Analyzing runs

`ac table` answers "which setup is faster and more reliable". This page is about the next question: why.

## Start with the table and the checks

```bash
uv run ac table                    # Phase 2 runs
uv run ac table --mode p2-4        # chained runs, per phase
cat results/SETUP/ARM/p2/RUN/check.json
```

A column whose "Phase done" is below its run count has failed runs: read their `check.json` first. Missing test
files, a failing suite or an unmarked roadmap each point at a different stage.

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

The `agentclinic-analyze` skill in `.claude/skills/` does this.

## Looking at the code

```bash
git clone -q -b agentclinic-run results/SETUP/ARM/p2/RUN/work.bundle /tmp/run && cd /tmp/run
git log --oneline dev..HEAD
uv sync && uv run pytest -q
```

The work tree itself stays in `work/` until you delete it.
