# Running the shootout

## One run

```bash
uv run ac run qwen4-llamacpp                              # Phase 2, the setup's first arm
uv run ac run mellum-q8-llamacpp --arm ext --phases 2-4   # Phases 2, 3 and 4 in one session
uv run ac run bonsai-prism -n 3 --gap 300                 # three runs, five minutes apart
```

A run:

1. Copies [`starter/`](../starter/) to `work/RUN/`: the AgentClinic app with Phase 1 done. It writes the run's
   `.pi/settings.json` from the arm's template in [`pi/arms/`](../pi/arms/) plus the setup's model, writes
   `.pi/project.json` with the setup's model block, copies in Superpowers, runs `uv sync`, and commits the
   starting point on `dev`, then switches to a branch `agentclinic-run`.
2. Starts the setup's server fresh (stopping any server `ac` started before) and waits until it lists the model.
   A server started per run means no run reuses another's prompt cache.
3. Sends the prompts through Pi in RPC mode, one Pi process per prompt, all in one Pi session. Before each prompt
   it asks Pi which model it will use and refuses to go on if that is not the setup's model.
4. After each phase, checks it (below). With `--phases 2-4`, a phase that is not done ends the run: later phases
   would build on broken code.
5. Stops the server and anything the model left running in the work folder, and saves the results.

### The prompts

[`prompts/plain.md`](../prompts/plain.md) ("Use Superpowers to brainstorm…") and
[`prompts/skill.md`](../prompts/skill.md) (`/skill:brainstorming …`) each hold four stage prompts, with `{n}` for
the phase, and two follow-ups the workshop README tells a person to send:

- **skip-questions**: sent once if the design stage ends with a question and no design saved.
- **continue** (`Continue.`): sent up to three times when a reply is empty or is a tool call printed as text.
- **after a refused finish**: with extensions, the finish check refuses a phase that isn't ready (unrecorded
  tasks, missing test files, uncommitted code) and tells the model what is missing. The model never gets a turn
  in that prompt, so the driver sends `Continue.` once to let it act on the message, then the finish prompt once
  more. A second refusal stands. The stage records `finish_retried`.

`--no-followups` sends only the four stage prompts. The workshop README also has a plan-repair prompt; it needs a
person's judgment, so it is never sent. The arm decides the prompt form (`noext` plain, `ext` skill) unless
`--prompts` says otherwise.

A stage that runs longer than 45 minutes is stopped (`--stage-timeout`). Without the extensions a model can start
the app's server in the foreground and wait on it forever.

### The phase check

`ac check` (and each run) grades a phase from the work tree, not from what the model said:

- the design and plan documents it saved under `docs/superpowers/`;
- the test files the plan names, and which of them are missing;
- `pytest` from the work tree;
- whether `specs/roadmap.md` marks the phase done;
- uncommitted files and commits made.

A phase is **done** when the roadmap marks it, the tests pass, and every test file the plan names exists.

## Results

`results/SETUP/ARM/MODE/RUN-ID/`, where MODE is `p2` or `p2-4`:

| File | Contents |
|---|---|
| `meta.json` | Setup file hash, pinned versions, machine (chip, memory, macOS, Low Power Mode), the server command, each stage's prompts, start and end |
| `session.jsonl` | Pi's session file, with home paths replaced by `~` |
| `server.log` | The server's log for this run |
| `stages/PHASE-STAGE.txt` | The driver's output: tools called, errors, the last reply; follow-ups get their own files |
| `metrics.json` | See [metrics.md](metrics.md) |
| `check.json` | The phase checks |
| `pi-check.txt` | The skills Pi offered the model, listed before the first prompt |
| `work.bundle` | The work tree's commits, all branches. Its HEAD is the final state: `agentclinic-final` when the model left files uncommitted (it adds them), otherwise the branch the model finished on, which is `dev` when the finish step merged locally and deleted `agentclinic-run`. `git clone work.bundle` checks that out |

`ac metrics RUN-DIR` recomputes `metrics.json`; `ac check RUN-DIR` grades the bundle again.

## Batches

A batch plan is TOML ([`plans/overnight.toml`](../plans/overnight.toml)):

```toml
rounds = 3
gap_seconds = 300
[[runs]]
setup = "qwen4-llamacpp"
arm = "noext"
phases = "2"
```

`ac batch PLAN --dry-run` prints the order; `just batch PLAN` runs it under `caffeinate -i` so the Mac stays
awake. The order is a balanced Latin square: over each cycle of rounds (as many rounds as setups, twice that
for an odd number) every setup runs once in every position and follows every other setup equally often, so no
setup always gets the cold first slot or inherits heat from the same neighbor. One failed run is logged and the
batch goes on.

## Fair comparisons

- **Heat.** An M5 Max decodes 10 to 25% faster in the first minutes of a session than after it warms up. Balance
  the order (batches do), leave a gap, and compare medians of several runs, not single runs.
- **Low Power Mode** throttles inference hard. `ac doctor` warns, and each run records it in `meta.json`.
- **Background load.** Other model servers (LM Studio, Ollama) hold memory even when idle. `ac server start`
  refuses a port it did not start; check `ac doctor` for the rest.
- **The table shows medians** and how many runs each column has. Two runs of one setup have differed by 1.7x.

## Switching setups

There is nothing to switch: each run starts the setup's own server and writes its own Pi settings. To work with
a server by hand, `ac server start SETUP` and `ac server stop`; only one runs at a time.
