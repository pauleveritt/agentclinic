---
name: agentclinic-setup
description: Use when setting up this repo to run the AgentClinic shootout - checking the Mac, choosing setups, downloading servers and model files, and smoke-testing a setup before real runs.
---

# Setting up the AgentClinic shootout

Get one or more setups ready to run, and prove each works, without touching anything outside the repo.

## 1. Check the machine

```bash
just install          # if node_modules/.bin/pi or .venv is missing
uv run ac doctor
```

Tell the user, briefly: chip and memory, free disk, any warning (Low Power Mode), and for each setup whether it is
ready, what is left to download, and whether it fits in memory.

## 2. Choose setups

If the user hasn't said which, ask once, showing each setup's download size and memory need from `doctor`.
Recommend `mellum-q8-llamacpp` first: smallest download, fastest run. Warn before any download that would leave
less than 20 GB free. If they already have ds4's model file, use `--use-file model=PATH` instead of downloading it.

## 3. Install

```bash
uv run ac setup SETUP [SETUP...]
```

Downloads can take a long time, longer than most shell commands may last. Run it detached and watch the log:

```bash
mkdir -p .cache/logs && nohup uv run ac setup SETUP > .cache/logs/setup.log 2>&1 &
tail -5 .cache/logs/setup.log
```

It is safe to run again: finished parts are skipped.

## 4. Smoke test each setup

For each setup, start the server, confirm Pi picks the right model, and send one small request:

```bash
uv run ac server start SETUP
curl -s http://127.0.0.1:PORT/v1/models
uv run ac server stop
```

Then a real run is the best test (a few minutes for Mellum, up to 30 for Bonsai). Start it as the
`agentclinic-run` skill says, detached, and check on it with `uv run ac status`.

Read `results/SETUP/ARM/p2/RUN/stages/2-design.txt`: its first line is `MODEL: PROVIDER MODEL_ID LEVEL` and must
name the setup's model. Report the run's stage times and whether `check.json` says the phase is done.

## Stop if

- `ac setup` reports a version-check failure: the downloaded server is not the pinned build. Don't work around it.
- The server exits during start: show the last 30 lines of its log (`.cache/logs/SETUP.log`).
- The port is taken by something `ac` didn't start: tell the user what is listening (`lsof -nP -iTCP:PORT`), don't
  kill it.
