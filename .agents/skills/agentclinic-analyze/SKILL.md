---
name: agentclinic-analyze
description: Use when reading AgentClinic shootout results - building the results table, explaining why one run or setup was slower than another, or checking whether a run's work is sound.
---

# Analyzing AgentClinic results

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

```bash
git clone -q -b agentclinic-run results/SETUP/ARM/MODE/RUN/work.bundle "$SCRATCH/run" && cd "$SCRATCH/run"
uv sync -q && uv run pytest -q && git log --oneline dev..HEAD
```

Read the models and tests the run wrote. Passing tests are not enough: earlier runs passed with dataclasses that
override their own `__init__` and with fields from later phases.

## Don't

- Edit files under `results/`. Recompute with `ac metrics RUN` or `ac check RUN`.
- Compare runs made with different setup files, arm templates or prompts in one table without saying so
  (`meta.json` has the setup file's hash).
