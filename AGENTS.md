# Guide for coding agents

This repo runs a local-model coding-agent shootout. Read [README.md](README.md) first, then
[docs/decisions.md](docs/decisions.md) before changing anything that affects results.

## Layout

- `src/agentclinic/`: the `ac` CLI. `config.py` loads `setups/*.toml`; `pihome.py` writes Pi's isolated home and
  each run's settings; `server.py` starts and stops servers; `driver.py` drives Pi in RPC mode; `run.py` runs a
  shootout; `check.py` grades a phase; `metrics.py` and `table.py` turn telemetry into the table.
- `setups/`: one TOML per setup plus `engines.toml`. The single source of truth for server and Pi settings.
- `prompts/`: the stage prompts and follow-ups, `{n}` for the phase.
- `pi/arms/`: `.pi/settings.json` templates for the two arms.
- `starter/`: the AgentClinic app at its Phase 2 start, with the workshop's Pi extensions and skill. Treat it as
  the subject of the experiment: changing it changes every result.
- `results/`: saved runs. Never edit a run's files by hand; recompute with `ac metrics` or `ac check`.
- `.agents/skills/`: the `agentclinic-setup`, `agentclinic-run` and `agentclinic-analyze` skills (Agent Skills
  format), for setting up, running evals and reading results. `.claude/skills/` and `.junie/skills/` hold
  symlinks to them for Claude Code and Junie; edit the originals.
- `.cache/`, `.pi-home/`, `work/`: generated, gitignored.

## Rules

- Never touch `~/.pi` or `~/.config`. Pi always runs with `PI_CODING_AGENT_DIR=.pi-home` (see `pihome.pi_env`).
- A change to a setup file, an arm template, a prompt or the starter is a change to the experiment: record it in
  `docs/decisions.md`, and don't mix runs from before and after in one table.
- Keep results publishable: session files and logs are scrubbed of the home directory by `run.scrub`. Don't add
  anything to `results/` that hasn't gone through it.
- Runs and downloads outlast most agents' shell timeouts. Start `ac setup`, `ac run` and `ac batch` detached
  (`nohup ... > .cache/logs/NAME.log 2>&1 &`) and check on them with `uv run ac status`.
- Model servers use a lot of memory. Only one runs at a time; `ac server stop` before starting anything else.

## Checks

```bash
just test     # ruff format and check, ty, pytest, the extensions' node tests
```

Tests run without a model: metrics against a real scrubbed session in `tests/fixtures/`, the run loop against a
fake Pi.
