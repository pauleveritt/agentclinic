---
name: agentclinic-analyze
description: Use when analyzing AgentClinic shootout results, especially when asked to analyze the last or latest run, explain a failed or slow run, build the results table, compare runs or setups, or assess a run's work.
---

# Analyzing AgentClinic results

## Analyze the last run

When asked to analyze the last or latest run without a path, find run directories under
`results/SETUP/ARM/MODE/RUN-ID` across setups, arms and modes. Run IDs begin with `YYYYMMDD-HHMMSS`; choose the
directory with the newest timestamp, not the newest successful run. Honor any setup, arm, mode or run path the
user specifies. If there are no runs, say so; if multiple candidates share the newest timestamp and context
doesn't disambiguate them, show the paths and ask which one.

If the newest run may still be active or its reports are incomplete, check `uv run ac status`. Analyze the latest
run's available files and say clearly if the run is still active or the diagnosis is partial; don't silently
substitute an older completed run. Start with `check.json`, `metrics.json` and `meta.json` when present, then use
the relevant `stages/*.txt`, `session.jsonl` and `server.log` to support the diagnosis. Report the outcome, key
timings, concrete evidence, what remains uncertain and a useful next step. Separate observations from hypotheses.

Keep this workflow read-only: don't start or rerun a shootout, start a model server, rewrite reports with
`ac metrics` or `ac check`, or execute code from `work.bundle` unless the user asks.

## The table

```bash
uv run ac table                  # Phase 2 runs
uv run ac table --mode p2-4      # chained runs
```

Report the table as it is. Point out columns with fewer than three runs (medians of one or two runs don't rank
setups) and any column whose "Phase done" is below its run count.

## Failed runs

For each run whose `check.json` has a phase not done, say which condition failed (roadmap, pytest, missing test
files) and find where in `stages/*.txt` it went wrong. A `TIMED OUT` stage or `leftover_processes` usually means
the model started a server in the foreground.

## Why was it slow?

Follow [docs/analysis.md](../../../docs/analysis.md). For each stage of the runs being compared, from
`metrics.json`, the session and the server log:

1. Split time into prefill, generation and tool time.
2. Split generation into tokens and rate, and the rate by context depth (0–10K, 10–30K, 30K+).
3. Check the rate over clock time: a fall with no change in depth is heat.
4. Count full re-reads in the server log (prompt eval lines with large token counts).

Give at most five causes, largest first, each with the seconds it accounts for. Say what the data can't separate
(for example, heat from build differences with one run each).

## Is the work sound?

Only inspect and run the saved work bundle when the user explicitly asks for a code-quality or test assessment;
otherwise diagnose from the saved telemetry above.

```bash
git clone -q results/SETUP/ARM/MODE/RUN/work.bundle "$SCRATCH/run" && cd "$SCRATCH/run"
uv sync -q && uv run pytest -q && git log --oneline START..HEAD   # START: start_commit in meta.json (dev moves when the finish merges)
```

Read the models and tests the run wrote. Passing tests are not enough: earlier runs passed with dataclasses that
override their own `__init__` and with fields from later phases.

## Don't

- Never edit saved run artifacts under `results/` by hand.
- Recompute metrics or re-grade with `ac metrics RUN` or `ac check RUN` only when asked.
- Compare runs made with different setup files, arm templates or prompts in one table without saying so
  (`meta.json` has the setup file's hash).
