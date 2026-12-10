---
name: agentclinic-run
description: Use when running AgentClinic shootout evals - single runs, several runs of a setup, Phases 2-4 chains, or an overnight batch - and checking on them while they run.
---

# Running AgentClinic evals

Runs take minutes to hours, longer than most agents' shell commands may last. Start them detached, then check on
them with `ac status`. The setups must be installed first (the `agentclinic-setup` skill, or `uv run ac doctor`).

## 1. Agree on what to run

Confirm with the user, unless they already said:

- **which setups** (`uv run ac doctor` lists them and says which are ready);
- **Phase 2 only** (default) or **Phases 2-4** in one session (`--phases 2-4`);
- **how many runs**. One run per setup shows whether it works; ranking setups needs at least three each, in a
  batch so the order is balanced; a multiple of the number of setups balances fully.

Rough times on an M5 Max, Phase 2: Mellum about 5 min, Qwen4 about 6 to 8, Qwen4 on ds4 with SSD streaming 11 to
21, Bonsai 18 to 25. Add the five-minute gap between runs.

Don't start a run while another is in progress (`uv run ac status`), and stop any server you started by hand
first (`uv run ac server stop`).

## 2. Start it detached

One setup:

```bash
nohup uv run ac run SETUP -n 3 > .cache/logs/run.log 2>&1 &
```

Several setups: write a plan file next to `plans/overnight.toml` (rounds, gap, one `[[runs]]` entry per setup),
check the order, then start it awake:

```bash
uv run ac batch plans/NAME.toml --dry-run
nohup caffeinate -i uv run ac batch plans/NAME.toml > .cache/logs/batch.log 2>&1 &
```

Make `.cache/logs/` first if it doesn't exist. Tell the user where the log is and roughly when it will finish.

## 3. Check on it

```bash
uv run ac status
tail -20 .cache/logs/run.log
```

`ac status` shows the server, each stage of the run in progress (done, or its latest tool call), and the last
finished runs. Check every few minutes, not continuously. Things to report at once:

- `TIMED OUT` in a stage, or a stage whose latest tool call hasn't changed for 15 minutes: usually the model
  started the app's server in the foreground. The run stops the stage itself after 45 minutes.
- `ac:` errors in the log: a server that didn't start, or Pi picking the wrong model. Show the error; don't retry
  blindly.

## 4. When it finishes

```bash
uv run ac table            # or --mode p2-4 for chained runs
```

Report the stage times, "Phase done" and "Finish retried" for the new runs, then use the `agentclinic-analyze`
skill if anything needs explaining.

## Don't

- Edit `setups/`, `prompts/`, `pi/arms/` or `starter/` to make a run pass. They are the experiment; a change is
  recorded in `docs/decisions.md` and starts a new set of results.
- Delete `results/` folders without asking. Runs that went wrong are results too.
- Kill processes you didn't start. `ac server stop` stops the server `ac` started.
