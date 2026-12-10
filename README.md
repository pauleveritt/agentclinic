# AgentClinic shootout

How well do local models drive a coding agent? This repo:

- Runs the same task: Phase 2 of the AgentClinic workshop app (a FastAPI "Complaints Board").
- Uses the [Pi](https://github.com/earendil-works/pi) coding agent and the
  [Superpowers](https://github.com/obra/superpowers) skills.
- Runs on local models served from your own Mac.
- Turns what happened into a results table.

Everything a result depends on is pinned in this repo: the starter app, the Pi version and its settings, the
Superpowers commit, each server's binary and arguments, the model files and their Hugging Face revisions, and the
prompts. Nothing outside the repo is read or changed: Pi runs with its own home in `.pi-home/`, servers run from
`.cache/engines/`, and model files go to the shared Hugging Face cache.

## Setups

| Setup                | Model                                                   | Server                                     | Downloads   | Arm           |
|----------------------|---------------------------------------------------------|--------------------------------------------|-------------|---------------|
| `qwen4-llamacpp`     | Qwen4 35B-A3B, UD-Q8_K_XL                               | llama.cpp b12977, 1-token MTP drafting     | 58 GB       | no extensions |
| `mellum-q8-llamacpp` | Mellum 2.1 12B-A2.5B Thinking, Q8_0                     | llama.cpp b12977, 1-token MTP drafting     | 15 GB       | extensions    |
| `qwen4-ds4`          | Qwen4 35B-A3B, ds4's Q4_K routed experts                | [ds4](https://github.com/antirez/ds4), MTP | 66 GB       | no extensions |
| `qwen4-ds4-ssd`      | the same, streaming experts from SSD (~11 GiB resident) | ds4                                        | (same file) | no extensions |
| `bonsai-prism`       | Ternary Bonsai 2.5 27B, PQ2_0 + MTP head                | PrismML llama.cpp fork                     | 8 GB        | no extensions |

Each setup is one TOML file in [`setups/`](setups/); [docs/setup.md](docs/setup.md) explains every field.
The two arms are Pi with no workshop extensions (`noext`, plain prompts) and Pi with the workshop's 11
extensions (`ext`, `/skill:` prompts); [docs/decisions.md](docs/decisions.md) says why each setup runs the arm
it does.

### Streaming from the SSD

`qwen4-ds4-ssd` asks what Qwen4 is like on a Mac with far less memory. ds4 keeps about 11 GiB resident: the
weights outside the experts (5.4 GiB), the KV cache for an 80K context (2.2 GiB), working buffers, and a small
cache of 350 experts. The other experts, about 17 GiB, are read from the SSD as tokens need them.

It uses the same model file as `qwen4-ds4`, so setting up either sets up both:

```bash
uv run ac setup qwen4-ds4-ssd
# or, if you already have ds4's Qwen4 file:
uv run ac setup qwen4-ds4-ssd --use-file model=~/ds4/gguf/Qwen4-35B-A3B-Q4_K-Routed-BF16.gguf
```

**Memory locking is automatic.** On a large Mac, macOS would keep the whole model file in its file cache and
nothing would come from the SSD. So the server is started with ds4's `--simulate-used-memory`, which locks memory
before the model loads. `ac` works out how much from your Mac's RAM, leaving 38 GiB for macOS, Pi, ds4 and the
file cache on every machine: 90 GB on a 128 GB Mac, 26 GB on a 64 GB Mac, and no lock at all on a Mac with 38 GB
or less, which is already the small machine being simulated. `uv run ac server start qwen4-ds4-ssd --dry-run`
shows the value. The lock ends when the server stops.

Expect a bit over a third of the resident speed: in the six-run baseline on an M5 Max, 34 tokens/s against 88
for the same model resident, and 8.6 to 13 minutes for Phase 2 (median 10:55, against 4:25). A real 16 GB Mac,
with even less file cache, would be slower still. Close other memory-hungry apps before a run:
with 90 GB locked, the rest of the Mac has 38 GiB.

## Quick Start - Agent

Coding agents can do this for you. Open this repo in your coding agent and use these prompts, one at a time.

Set up your Mac, download the model, and run a smoke test with `agentclinic-setup`:

```text
Use the agentclinic-setup skill to set up mellum-q8-llamacpp on this Mac, including a smoke test.
```

Start a run in the background and track its progress with `agentclinic-run`:

```text
Use the agentclinic-run skill to run Phase 2 with mellum-q8-llamacpp. Start it detached and track it with ac status.
```

Analyze the last run and show the results table:

```text
Analyze the last run and show me the results table.
```

These three skills in [`.agents/skills/`](.agents/skills/) use the [Agent Skills](https://agentskills.io) format.
Codex and Pi read `.agents/skills/`; `.claude/skills/` and
`.junie/skills/` hold symlinks for Claude Code and Junie. Any agent also gets [AGENTS.md](AGENTS.md), and one
without skill support can be pointed at the `SKILL.md` files.

## Quick Start - Manual

Perhaps you'd like to run things manually. To run Phase 2: design, plan, execute and finish, one prompt each, in one Pi
session, against a fresh copy of [`starter/`](starter/) with Phase 1 done:

```shell
$ ac run SETUP
```

To carry on through Phases 3 and 4 in the same session; each phase is checked before the next starts, and
the run stops at a phase that is not done:

```shell
$ ac run SETUP --phases 2-4
```

To run a plan of setups for several rounds, in a balanced order, with a cool-down between runs:

```shell
$ ac batch plans/overnight.toml
```

Each run is saved under `results/SETUP/ARM/MODE/RUN-ID/`: the Pi session, the server log, the driver's output per
stage, metrics, the phase checks, and a git bundle of the work. [docs/running.md](docs/running.md) has the
details, [docs/metrics.md](docs/metrics.md) defines every number in the table, and
[docs/analysis.md](docs/analysis.md) shows how to dig into a slow or failed run.

## Analyze the last run

No run path or telemetry files needed: ask your coding agent, “Analyze the last run.” The `agentclinic-analyze`
skill finds the newest run across setups, arms and modes, then uses its reports and available stage output, Pi
session and server log to explain what happened. It treats an interrupted run as partial rather than quietly
choosing an older success, and leaves saved results unchanged.

For a manual walkthrough of those files and how to connect them, see [Analyzing runs](docs/analysis.md).

## Results so far

[docs/results.md](docs/results.md) has the shootout's findings from before this harness existed (December 2026):
Qwen4 and Mellum finish Phase 2 in about 3 to 7 minutes, Bonsai in 18 to 25; the extensions change how the models
work more than how fast.

## License

MIT, for everything in the repo, including the AgentClinic starter app and the Pi extensions in `starter/`, which
come from the JetBrains Academy AI development workshop. See [LICENSE](LICENSE).
