# AgentClinic shootout

How well do local models drive a coding agent? This repo runs the same task, Phase 2 of the AgentClinic
workshop app (a FastAPI "Complaints Board"), with the [Pi](https://github.com/earendil-works/pi) coding agent
and the [Superpowers](https://github.com/obra/superpowers) skills, on local models served from your own Mac, and
turns what happened into a results table.

Everything a result depends on is pinned in this repo: the starter app, the Pi version and its settings, the
Superpowers commit, each server's binary and arguments, the model files and their Hugging Face revisions, and the
prompts. Nothing outside the repo is read or changed: Pi runs with its own home in `.pi-home/`, servers run from
`.cache/engines/`, and model files go to the shared Hugging Face cache.

## Setups

| Setup | Model | Server | Downloads | Arm |
|---|---|---|---|---|
| `qwen4-llamacpp` | Qwen4 35B-A3B, UD-Q8_K_XL | llama.cpp b12977, 1-token MTP drafting | 58 GB | no extensions |
| `mellum-q8-llamacpp` | Mellum 2.1 12B-A2.5B Thinking, Q8_0 | llama.cpp b12977, 1-token MTP drafting | 15 GB | extensions |
| `qwen4-ds4` | Qwen4 35B-A3B, ds4's Q4_K routed experts | [ds4](https://github.com/antirez/ds4), MTP | 66 GB | no extensions |
| `qwen4-ds4-ssd` | the same, streaming experts from SSD (~11 GiB resident) | ds4 | (same file) | no extensions |
| `bonsai-prism` | Ternary Bonsai 2.5 27B, PQ2_0 + MTP head | PrismML llama.cpp fork | 8 GB | no extensions |

Each setup is one TOML file in [`setups/`](setups/); [docs/setup.md](docs/setup.md) explains every field.
The two arms are Pi with no workshop extensions (`noext`, plain prompts) and Pi with the workshop's 11
extensions (`ext`, `/skill:` prompts); [docs/decisions.md](docs/decisions.md) says why each setup runs the arm
it does.

## Quick start

You need an Apple Silicon Mac (64 GB or more for the Qwen4 setups; 32 GB is enough for Mellum and Bonsai),
[uv](https://docs.astral.sh/uv/), Node 22 or newer, and git. [just](https://just.systems) is optional.

```bash
git clone https://github.com/pauleveritt/agentclinic && cd agentclinic
just install                          # uv sync + npm ci (installs the pinned Pi)
uv run ac doctor                      # what this Mac has, which setups are ready
uv run ac setup mellum-q8-llamacpp    # download the server and model files, write .pi-home
uv run ac run mellum-q8-llamacpp      # one Phase 2 run, a few minutes on an M5 Max
uv run ac table                       # the results table
```

Coding agents can do this for you. Two skills in [`.agents/skills/`](.agents/skills/), in the
[Agent Skills](https://agentskills.io) format, are found by Claude Code (through `.claude/skills/`), Codex, Pi
and other agents that read `.agents/skills/`: `agentclinic-setup` walks through `doctor`, `setup` and a smoke
test, and `agentclinic-analyze` reads the results. An agent without skill support can be pointed at the
`SKILL.md` files directly.

## Runs

- `ac run SETUP` runs Phase 2: design, plan, execute and finish, one prompt each, in one Pi session, against a
  fresh copy of [`starter/`](starter/) with Phase 1 done.
- `ac run SETUP --phases 2-4` carries on through Phases 3 and 4 in the same session; each phase is checked
  before the next starts, and the run stops at a phase that is not done.
- `ac batch plans/overnight.toml` runs a plan of setups for several rounds, rotating their order, with a
  cool-down between runs.

Each run is saved under `results/SETUP/ARM/MODE/RUN-ID/`: the Pi session, the server log, the driver's output per
stage, metrics, the phase checks, and a git bundle of the work. [docs/running.md](docs/running.md) has the
details, [docs/metrics.md](docs/metrics.md) defines every number in the table, and
[docs/analysis.md](docs/analysis.md) shows how to dig into a slow or failed run.

## Results so far

[docs/results.md](docs/results.md) has the shootout's findings from before this harness existed (December 2026):
Qwen4 and Mellum finish Phase 2 in about 3 to 7 minutes, Bonsai in 18 to 25; the extensions change how the models
work more than how fast.

## License

MIT, for everything in the repo, including the AgentClinic starter app and the Pi extensions in `starter/`, which
come from the JetBrains Academy AI development workshop. See [LICENSE](LICENSE).
