# Results before the harness

These results come from the shootout as it ran on 2026-12-08 and 2026-12-09, before this repo existed: driven by
scripts, from branches of the workshop repository (the branch names and commits below refer to it), on one
128 GB M5 Max. The settings were close to, but not the same as, the setups in `setups/`; the differences are noted
in each section and in the Setups table. New runs go in `results/` and `ac table`.

On 2026-12-08, Phase 2 (Complaints Board) was run headless under Pi with three local models, with and without the
workshop extensions. On 2026-12-09 the two Qwen4 arms were repeated with Qwen4 served by antirez's ds4 instead of
llama.cpp, then three more times per arm on an updated ds4 build, three times with ds4 streaming the experts from
the SSD, and Mellum was moved to llama.cpp. Every run started from the Phase 1 state and sent the four Phase 2
prompts, accepting every result without review.

## Results

| | Mellum 2.1, extensions | Qwen4, extensions | Qwen4, none | Bonsai, extensions | Bonsai, none | Qwen4 on ds4, extensions | Qwen4 on ds4, none |
|---|---|---|---|---|---|---|---|
| Design | 42 s | 111 s | 57 s | 68 s | 92 s | 65 / 93 s | 31 / 52 s |
| Planning | 67 s | 156 s | 153 s | 384 s | 650 s | 303 / 184 s | 86 / 201 s |
| Execution | 304 s | 184 s | 216 s | 625 s | 725 s | 123 / 133 s | 142 / 181 s |
| **Total** | **413 s (6.9 min)** | **451 s (7.5 min)** | **426 s (7.1 min)** | **1,077 s (18 min)** | **1,467 s (24.5 min)** | **491 / 410 s (8.2 / 6.8 min)** | **259 / 434 s (4.3 / 7.2 min)** |
| Output tokens | 41.9K | 29.7K | 25.7K | 41.9K | 41.4K | 26.6K / 19.1K | 15.0K / 21.7K |
| Largest conversation | 31K | 48K | 71K | 61K | 88K | 40K / 33K | 50K / 65K |
| Compactions | 0 | 0 | 0 | 0 | 0 | 0 / 0 | 0 / 0 |
| Design saved at the design step | yes | yes | no | yes | no | yes / yes | no / no |
| Plan task headings | 4 | 3 | 2 | yes | yes | 2 / 3 | 2 / 3 |
| Phase 2 implemented | yes | yes | yes | yes | yes | yes / yes | yes / yes |
| Tests | 6 | 6 | 9 | 12 | 9 | 6 / 6 | 7 / 6 |
| Final review | 18 s, ready, no findings | 30 s, ready, 3 cosmetic | 61 s, self-review, ready | 108 s, ready with fixes | 336 s, self-review, ready | about 25 s each; ready with fixes / ready, 5 cosmetic | about 50 / 60 s, self-review, ready |
| Roadmap marked done | yes | no | yes | no | yes | no / no | no / no |
| Merged into `dev`, branch deleted | no | no | yes | no | yes | no / no | no / no |

Totals are design, planning and execution; they leave out the finish step.
The Mellum column is the last of four Mellum runs; the earlier three are
described below. Each ds4 column shows two runs of the same setup, as
"run 1 / run 2"; the other columns are single runs.

## What the table does not compare fairly

The runs were not set up identically, so read the columns with these in mind.

- **Prompts.** Mellum's run used the `/skill:` prompts, which put each
  skill's text into the message. The Qwen4 and Bonsai runs used the plain
  "Use Superpowers to…" prompts and had to read the skills themselves, which
  probably cost them time in design and planning.
- **Finish wording.** Only Mellum's finish prompt matched what
  `keep-branch.ts` accepts. "Roadmap marked done: no" for Qwen4 and Bonsai
  with extensions reflects the prompt, not the models.
- **Extension versions.** Mellum ran `phase-4-run`'s set, including
  `drop-old-thinking.ts`, plus four fixes made during its runs. Qwen4 and
  Bonsai had the tool-order and save-tool fixes but none of those four.
- **Best of four.** Mellum's column is its fourth attempt, after fixes aimed
  at its failures. The Qwen4 and Bonsai columns are single runs.
- **Model settings.** Mellum ran at high thinking with a 60K context; Qwen4
  and Bonsai at medium thinking with 1M and 262K contexts. "Largest
  conversation" and "Compactions" depend partly on those limits.
- **Tests.** The counts reflect how finely each plan split its tests, not
  how much they cover. Mellum's 6 tests pass alongside a dataclass with a
  hand-written `__init__` and Phase 3 fields.
- **Final review.** Every run with extensions took the same review path:
  build the review package, read its diff, and save a verdict with
  `save_review`. Findings are reported, not fixed, by design. The step is
  comparable; Mellum's was the thinnest, with no findings, and it missed the
  problems in its own model.

- **ds4 against llama.cpp.** The ds4 runs differ from the llama.cpp Qwen4
  runs in the weights (ds4's own Q4_K routed experts with BF16 elsewhere,
  against UD-Q8_K_XL), the context (131,072 against 1M; no Qwen4 run went
  past 71K) and thinking: ds4 ignores `reasoning_effort` for Qwen4 and always
  thinks at the model's default, so Pi's "medium" had no effect. The
  branches, extensions and prompts are the same.

A fair comparison would rerun Qwen4 and Bonsai with extensions on the
current extensions (`8b96a36`) and the `/skill:` prompts.

## Setups

| | Mellum 2.1 | Qwen4 | Qwen4 on ds4 | Bonsai |
|---|---|---|---|---|
| Model | Mellum2.1-12B-A2.5B-Thinking, 6-bit MLX | Qwen4-35B-A3B, UD-Q8_K_XL GGUF | Qwen4-35B-A3B, ds4's Q4_K-Routed-BF16 GGUF | Bonsai 2.5 27B, PQ2_0 with MTP |
| Server | LM Studio | Homebrew `llama serve` router, build 12977 | `ds4-server` at `807d81a` (runs 1–2) and `68112aa` (runs 3–5 and SSD) | PrismML llama.cpp fork, build 12335 |
| Drafting | none | MTP, **3 tokens** (`spec-draft-n-max = 3`) | none (`--mtp` not passed) | MTP, 1 token, p-min 0.6 |
| Context | 60K | 1,048,576 | 131,072 (81,920 with SSD streaming) | 262,144 |
| Pi thinking level | high | medium | medium (ignored by ds4) | medium, reasoning budget 16,384 |
| Branch (workshop repo) | `mellum-phase2-r4` | `qwen4-phase2-ext`, `qwen4-phase2-noext` | `qwen4-ds4-ext`, `qwen4-ds4-noext`, each with a `-r2` | `bonsai` |

The `setups/` files differ from these: every llama.cpp setup drafts one token, ds4 runs with `--mtp`, and Mellum
runs Q8_0 on llama.cpp. The drafting benchmark below is why.

- **With extensions, Qwen4 and Bonsai:** every workshop extension except
  `drop-old-thinking.ts`, plus three fixes: design and planning offer both
  save tools; each stage's tools are set in a fixed order; and the setup
  check is pinned to the run's model.
- **With extensions, Mellum:** `phase-4-run`'s extensions, including
  `drop-old-thinking.ts` and without those three fixes, plus fixes from the
  earlier Mellum runs: the Phase 2 README prompts use the `/skill:` forms; the
  finish check refuses code hidden by `.gitignore` and plans with unrecorded
  tasks; `save_plan` refuses a plan with no task headings; and `find`, `grep`
  and `ls` stay inside the project.
- **Qwen4 on ds4:** each branch starts from the commit its llama.cpp
  counterpart started from, plus one commit that points Pi at the `ds4`
  provider (and, with extensions, the setup check's model pin). Each run is
  in its own git worktree.
- **No extensions:** none of the workshop's extensions. Pi's built-in
  provider and the pinned Superpowers package still load.
- **Prompts:** the Qwen4 and Bonsai runs used the README's plain "Use
  Superpowers to…" prompts. The final Mellum run used the `/skill:` forms the
  Phase 4 section uses, with the finish wording `keep-branch.ts` accepts.

## The model sets the speed

Without the finish step, Qwen4 took about 7 minutes with or without
extensions; Bonsai took 18–25.
Qwen4 35B-A3B is a mixture-of-experts model, so it generates much faster.
It also wrote about 40% fewer output tokens. Removing the extensions changed
neither model's total time by much.

Mellum, the smallest model, matched Qwen4 once its setup was fixed: about 7
minutes, with no steering, though with the prompt advantage described above.
Its third run took 17 minutes with steering, almost all of it in execution,
and its second implemented Phase 2 in about 6 minutes but committed broken
code.

## ds4 against llama.cpp for Qwen4

Serving the same model through ds4 changed little.

- **Speed.** Totals ranged from 4.3 to 8.2 minutes across the four ds4 runs,
  against 7.1 and 7.5 on llama.cpp. The spread between two runs of one setup
  (259 against 434 s with no extensions) is larger than the difference
  between the servers, so these runs can't rank them.
- **Setup.** Pi worked with ds4 on the first try, using the provider settings
  from ds4's own `docs/CLIENTS.md`. Tool calls came back as native
  `tool_calls` and thinking as `reasoning_content`. No run needed steering,
  and none had an empty reply or a compaction.
- **Behavior.** The extension differences held: with extensions both runs
  saved the design at the design step and ran the review-package review;
  without them both wrote the design during planning and reviewed their own
  work. All four implementations are sound dataclasses with a
  `default_factory` timestamp and pass from the committed tree.
- **The finish step differed.** With extensions, as on llama.cpp, the guard
  refused the roadmap edit because the plain finish prompt isn't the exact
  one it expects. Without extensions, neither ds4 run merged into `dev`, unlike
  the llama.cpp run: both stopped at the finishing skill's menu. The second
  wrongly said the `keep-branch` extension was blocking the merge. It had
  read `pi-extensions/keep-branch.ts` from the repository, but no extension
  was loaded.

### Why the two ds4 runs varied

An analysis of the ds4 server log and Pi's session files (by Fable) found
that generation is 90–97% of every stage's time. Prompt processing and tool
calls are small, and the prompt cache was not a cause.

1. **The server slowed down during the first run.** Decode ran at about
   70 tokens/s at the start of the first no-extensions run and settled at
   about 50 within a few minutes; every later run stayed at about 50. It
   follows the clock, not the context size, which fits the machine warming
   up. That run's 259 s is mostly a cold-machine effect: at its speeds the
   second run would have been about 87 s faster.
2. **More thinking and a longer plan.** No-extensions planning generated
   9,779 tokens in run 2 against 5,346 in run 1, mostly thinking, with three
   tasks instead of two and four more round trips.
3. **Re-saves forced by the extensions.** `save_plan`'s post-processing
   rewrites part of the plan, and the model then sends the whole plan again
   (about 3,000 tokens, roughly 60 s). Extensions run 1 did this twice,
   once because the rewrite garbled a line mentioning `uvicorn`; run 2 did
   it once. In design, run 2 used a filename with a space and had to write
   the design out again (about 35 s).

Two runs per arm can't rank ds4 against llama.cpp: the ds4 totals fall on
both sides of the llama.cpp ones, and two runs of one setup differ by up to
1.7x. The steady-state rates are the only server-level figures: about 50
tokens/s decode and 750–1,000 tokens/s prefill. A fairer comparison would
warm the machine up first, alternate the arms, fix a seed or cap thinking,
run at least five per arm and report medians, or compare token rates at
matched context sizes.

### Rerun on the updated ds4

Later on 2026-12-09 ds4 was updated to `68112aa` and the model file to the
release with the built-in vision encoder (0.84 GiB, loaded at startup; these
runs are text-only). Each arm ran three more times, from the same base
commits, prompts and settings as before. Two things changed in the method:

- **No shared cache between runs.** `ds4-server` was restarted before every
  run, so no run reused another's prompt prefix. ds4's disk KV cache is off
  unless `--kv-disk-dir` is given. The macOS file cache was not cleared
  (that needs `sudo purge`), so the weights and the n-gram rows already read
  stayed in memory after the first load.
- **Alternating arms, no warm-up:** none, extensions, extensions, none,
  none, extensions.

| | Extensions r3 / r4 / r5 | Median | None r3 / r4 / r5 | Median |
|---|---|---|---|---|
| Design | 45 / 56 / 58 s | 56 s | 42 / 33 / 37 s | 37 s |
| Planning | 161 / 201 / 135 s | 161 s | 90 / 175 / 204 s | 175 s |
| Execution | 142 / 132 / 129 s | 132 s | 107 / 144 / 180 s | 144 s |
| **Total** | **348 / 389 / 322 s** | **348 s (5.8 min)** | **239 / 352 / 421 s** | **352 s (5.9 min)** |
| Output tokens | 19.3K / 21.1K / 18.3K | 19.3K | 17.6K / 18.2K / 23.0K | 18.2K |
| Largest conversation | 42K / 37K / 39K | 39K | 54K / 55K / 59K | 55K |
| Compactions | 0 / 0 / 0 | | 0 / 0 / 0 | |
| Design saved at the design step | yes / yes / yes | | yes / no / no | |
| Plan saves (first save plus re-saves) | 2 / 3 / 2 | | no `save_plan` tool | |
| Tests, all passing from the committed tree | 7 / 6 / 6 | | 9 / 6 / 6 | |
| Final review | review package, about 15 s each, all "ready" | | self-review | |
| Roadmap marked done | no / no / no | | yes / yes / yes | |
| Merged into `dev` | no / no / no | | no / no / no | |
| Decode rate, median | 57 / 57 / 57 t/s | | 63 / 56 / 56 t/s | |

- **Speed.** The medians are the same: 5.8 minutes with extensions, 5.9
  without. Both are faster than the first ds4 runs and the llama.cpp runs.
  Decode ran at about 57 tokens/s against about 50 before, so part of that
  is likely the newer build; these runs can't separate the build from
  run-to-run variation.
- **Cold start again.** The first run of the session (none, r3) started at
  69 tokens/s and fell to 59, and it was again the fastest run (239 s). The
  other five held at 56–57 throughout. A restarted server does not bring
  that speed back, so it is the machine, not ds4's cache.
- **Spread.** With extensions the three totals sit within 67 s of each
  other; without them they span 182 s, almost all in planning and execution.
  The extensions made the run more predictable, not faster.
- **The re-save cost is still there.** Every extensions run saved its plan
  more than once (two, three and two saves), each re-save resending the
  whole plan after the post-processing rewrote it.
- **The finish step.** Without extensions, all three runs marked the roadmap
  done on their branch and then stopped at the finishing skill's menu; none
  merged into `dev`. With extensions the plain finish prompt again didn't
  match `keep-branch.ts`, so the roadmap stayed unmarked and all three
  stopped at the same menu.

## Qwen4 on ds4 with SSD streaming

Also on 2026-12-09, Qwen4 ran on ds4 `68112aa` with SSD streaming, aimed at
a machine with about 11 GB for the model and an 80K context:

```
ds4-server -m gguf/Qwen4-35B-A3B-Q4_K-Routed-BF16.gguf --ctx 81920 \
  --ssd-streaming --prefill-chunk 1024 --ssd-streaming-cache-experts 350 \
  --simulate-used-memory 90GB
```

| Part | Size |
|---|---|
| Static weights (everything except the routed experts), locked | 5.41 GiB |
| KV cache for 81,920 tokens | 2.20 GiB |
| Buffers at a 1,024-token prefill chunk | 1.12 GiB |
| Prefill expert reserve | 0.84 GiB |
| Expert cache, 350 of 10,496 experts | 0.58 GiB |
| **ds4's planned total** | **10.15 GiB** |
| Vision encoder, loaded at startup | 0.84 GiB |
| **Process total** | **10.99 GiB** |

The 38.15 GiB n-gram table stays on disk, and the remaining experts (about
16.7 GiB) stream from the SSD as tokens need them.

- **The 90 GiB lock.** Without it, the macOS file cache held the experts
  and a test run showed almost no SSD reads at about 31 tokens/s. Locking
  90 GiB before loading forced real reads, about 3 GB/s in a test. It
  still leaves about 38 GiB for macOS, Pi and the file cache, so a real
  16 GB Mac would read more from the SSD and run slower than this.
- **The expert cache is too small.** ds4 warns that 350 experts is under
  twice the 328 a token uses (41 layers × 8) and expects heavy thrashing
  below 1.08 GiB. A 512-token prefill chunk would save 0.43 GiB of
  buffers, enough for most of that gap without going over 11 GiB.
- **Pi's context window** was set to 81,920 for these runs, and the
  extensions arm used a base commit (`c826298`) that pins the same value in
  `.pi/project.json`.
- **Three runs, not six:** none r1, then extensions r1 and r2, each on a
  freshly started server. The plan was three per arm; it was cut to three
  in all for time.

| | None r1 | Extensions r1 / r2 | Resident medians (none / extensions) |
|---|---|---|---|
| Design | 146 s | 225 / 269 s | 37 / 56 s |
| Planning | 169 s | 446 / 519 s | 175 / 161 s |
| Execution | 355 s | 342 / 480 s | 144 / 132 s |
| **Total** | **670 s (11.2 min)** | **1,013 / 1,268 s (16.9 / 21.1 min)** | **352 / 348 s** |
| Finish step | 490 s | 71 / 119 s | |
| Output tokens, all four steps | 22.9K | 19.2K / 25.4K | 18.2K / 19.3K |
| Largest conversation | 56K | 34K / 45K | 55K / 39K |
| Compactions | 0 | 0 / 0 | |
| Design saved at the design step | no (written during planning) | yes / yes | |
| Plan saves (first save plus re-saves) | no `save_plan` tool | 2 / 2 | |
| Tests, all passing | 6 | 6 / 6 | |
| Final review | self-review | review package, "ready" / "ready" | |
| Roadmap marked done | no | no / no | |
| Merged into `dev` | no | no / no | |
| Decode rate, median | 21.9 t/s | 20.3 / 20.9 t/s | 56 / 57 t/s |
| Prefill rate, prompts of 2K tokens or more | 423 t/s | 411 / 405 t/s | |

- **Speed follows output tokens.** Decode fell from about 57 tokens/s to
  about 21, and each run's time is close to its output tokens divided by
  that rate. Without extensions the run took 1.9 times the resident median;
  with them, 2.9 and 3.6 times, mostly because those runs wrote more:
  planning alone generated 8.7K and 10.2K tokens, against 3.8K without
  extensions.
- **The plan re-save again.** Both extensions runs saved the plan twice,
  and at 21 tokens/s each resend of the whole plan costs several minutes.
- **Prompt reuse held.** Each run fully prefilled its prompt only once or
  twice: once at the start, and with extensions once more at a stage change
  that rewrites the system prompt. Streaming slowed prefill to about
  410 tokens/s on long prompts, against 620–860 resident, but prefill was a
  small part of each run.
- **The finish step.** None of the runs marked the roadmap done or merged.
  The run without extensions spent 490 s and 35 replies working out which
  branch to merge into, then asked, offering to mark the roadmap afterwards.
  Both extensions runs stopped at the finishing skill's menu; the first left
  its design and plan uncommitted.
- **Same behavior as resident.** Design saved early, a separate review, and
  smaller conversations with extensions; no compactions in any run. With
  one run without extensions, these runs can't separate the arms on speed.

## Drafting (MTP) benchmark

The Qwen4 runs did not draft on equal terms. llama.cpp drafted three tokens
per step (`spec-draft-n-max = 3` in the preset), and ds4 did not draft at
all: `--mtp` is off by default, though its GGUF includes the draft layer. A
benchmark outside Pi measured each setting on the same machine.

- **Method.** Two prompts: 70 tokens (write and test an ISO 8601 duration
  parser) and 27,572 tokens (this repository's files, then "plan Phase 3 and
  write its first task"). Each got 800 tokens at seeds 1 and 2 with the
  model's thinking settings (temperature 1.0, top-k 20, top-p 0.95, min-p 0),
  on a fresh server per setting. Decode speed is measured from the first
  generated token to the last. The machine slowed as it heated up, so each
  round reversed the previous round's order and the table averages across
  rounds: three rounds for ds4 in memory, two for llama.cpp and two for
  streaming.
- **Settings otherwise as in the shootout.** ds4 `68112aa` with
  `--ctx 131072`, or the streaming command above. llama.cpp build 12977 with
  the Q8 file, `-ngl all --jinja -c 0 --parallel 1`; requests left
  `reasoning_effort` out, since this chat template accepts only `low`,
  `high` and `xhigh`.

| Setup | Drafting off | Drafting on | Change | First drafts accepted |
|---|---|---|---|---|
| ds4 in memory, `--mtp` | 62.2 t/s | 72.0 t/s | +16% | 64.7% |
| ds4 streaming in 11 GiB, `--mtp` | 22.3 t/s | 26.6 t/s | +19% | 74.3% |
| llama.cpp, draft 1 token | 57.0 t/s | 69.3 t/s | +22% | about 80% |
| llama.cpp, draft 3 tokens (the shootout's preset) | 57.0 t/s | 55.3 t/s | −3% | about 43% of drafted tokens |

- **Draft one token on both servers.** On llama.cpp three-token drafts were
  no faster than none, so the llama.cpp Qwen4 runs got no speed from
  drafting, and the ds4 runs had none to get.
- **ds4's gain matches its own figures.** DwarfStar's published M5 Max chart
  shows a +16.4% median generation gain from MTP with greedy decoding; this
  machine is also an M5 Max with 40 GPU cores. The first round matched the
  chart's absolute speeds too (71 against 72.6 t/s off, 90 against 91.1 on,
  short prompt); later rounds ran 10–20% slower as the machine heated up,
  which is closer to what a run of several minutes sees.
- **Streaming gains as well.** The predictor's own expert reads did not
  cancel the gain, despite ds4's warning that they can, and the memory plan
  stayed at 10.15 GiB with `--mtp`.
- **The shootout's comparisons still stand on equal terms within a server.**
  Both arms of each server ran the same settings, so the extensions
  comparisons are unaffected; only the times across servers would change.

## The extensions set the behavior

The same differences appeared with both Qwen4 and Bonsai:

- **With extensions**
  - both saved a design document at the design step;
  - both ran a separate review against a review package;
  - both kept their conversations smaller;
  - neither touched `dev`.
- **Without extensions**
  - both skipped the design document and wrote it during planning;
  - both reviewed their own work;
  - when told to "finish the development branch", both merged into `dev` and
    deleted their branch.
- **The finish step:** the plain README finish prompt doesn't match what
  `keep-branch.ts` accepts, so with extensions the roadmap was never marked
  done. With Bonsai that mismatch also cost minutes of thinking.
- **Cache reuse:** with the tool-order fix, every stage change except the
  start of execution reused the cached conversation. Execution start
  re-reads by design, because earlier planning messages are replaced with
  stubs.

## Mellum needs the skill text in the prompt

Mellum ran Phase 2 four times.

1. **Plain prompts:** about 15 minutes through execution, then 8 minutes
   in the finish step before it was stopped.
   - Mellum never read the writing-plans skill, so its plan had no
     `### Task N` headings and Superpowers' task scripts failed on every call.
   - The design wrongly said `models.py` already existed. Planning searched
     the whole disk for it, filled the 60K context and compacted seven times.
   - After one compaction, its own summary said to implement the route, so it
     tried to write code during planning.
2. **`/skill:` prompts:** about 6 minutes, and Phase 2 was implemented.
   - Long documents gave it trouble: `save_design` failed seven times on
     invalid JSON, and `save_plan` once.
   - In Task 1 it added `models.py` and `tests/test_models.py` to
     `.gitignore`, which neither the plan nor the design asked for. The
     committed `app.py` imported `models`, so a clean checkout failed.
   - Its review reported no findings, and the finish step marked the phase
     done. The branch was repaired by hand afterward.
3. **`/skill:` prompts and the finish checks:** about 17 minutes, and
   Phase 2 was implemented; a clean checkout passes 8 tests.
   - Design and plan saved on the first try, in about 1 minute together.
   - The design added an integer `id` and a status to `Complaint`; the
     integer id is a Phase 3 feature.
   - Execution ended with an empty reply three times: Mellum ended a reply
     that announced a tool call without making one. Each time the driver
     sent `Continue.`, as the README's Phase 4 steps say, and Mellum carried
     on.
   - It recorded Tasks 1–4, then reported Phase 2 complete without recording
     Task 5. The first finish prompt was refused for Task 5, a second after a
     `Continue.` too.
   - A repair prompt asked it to record Task 5. It did so in 69 seconds,
     using the copy of the task scripts in Pi's global Superpowers package.
     It then spent about 9 more minutes, and one compaction, trying to tick
     the plan's step checkboxes and rerunning the tests, until it was
     stopped. Its test changes were left uncommitted and were committed by
     hand.
   - Why it kept going: this run was resumed in a session whose first
     finish prompt, under the old finish check, had set the plan to
     finished. That turned off the extension's task tracking, so recording
     the last task did not produce its usual "Every task in the plan is
     recorded" message and the final-review steps. With the new finish
     check a refused finish keeps the plan approved, so a fresh run would
     get that message.
4. **Fresh run with every fix:** about 7 minutes, with no steering.
   - Design and plan saved on the first try; the plan had four
     `### Task N` headings. The new search guard blocked one search outside
     the project during the design.
   - Execution recorded all four tasks with `task-done`. The last one
     produced "Every task in the plan is recorded…", Mellum ran its final
     review (a self-review, verdict "ready") and stopped. No empty replies,
     no compactions.
   - The first finish prompt passed and marked Phase 2 done. A clean
     checkout passes 6 tests.
   - The code is rough. `Complaint` is a dataclass with its own `__init__`,
     which throws away the dataclass's generated constructor, and it again
     carries a Phase 3 integer `id` and a status. Mellum also left a stray
     `complaints_response.html` (a saved page) untracked in the project
     root. The plan and design were left uncommitted.
   - Its own `git add .` swept an unrelated uncommitted file into its
     implementation commit; it was taken out by hand.
   - The third finish prompt passed, and Phase 2 was marked done.

The `/skill:` prompts fixed planning, and the finish-check fixes let
execution end cleanly. What remains is Mellum itself: invalid JSON in long
tool arguments and replies that end where a tool call should be (seen in
runs 2 and 3, not in run 4), and code that passes its tests but needs
review.

## Gaps in the finish check

The finish check runs the test suite and refuses uncommitted implementation
files before it marks a phase done. The Mellum runs found two ways around it.

- **Code hidden by `.gitignore`** (fixed in `566ae72`). Git doesn't list
  ignored files, so the suite passed on the working tree while no commit held
  the code. The check now lists ignored implementation files and refuses.
- **A phase with no work** (fixed in `8b96a36`). If execution stopped
  early, only earlier phases' tests existed, they passed, and nothing was
  uncommitted, so the phase was marked done. The check now refuses while the
  approved plan has tasks `task-done` has not recorded, and the plan stays
  approved so execution can resume. In the final Mellum run it refused twice
  for Task 5.

## Mellum Q8 on llama.cpp

Late on 2026-12-09 Mellum moved from LM Studio (6-bit MLX) to upstream llama.cpp b12977 with JetBrains' Q8_0
GGUF and its MTP head (one-token drafts, 131K context, medium thinking), the setup now in
`setups/mellum-q8-llamacpp.toml`. One run per arm:

| | Extensions | None |
|---|---|---|
| Design | 24 s | 36 s |
| Planning | 44 s | 16 s |
| Execution | 83 s | 27 s |
| **Total** | **151 s (2.5 min)** | **79 s, then hung in the finish step** |
| Turns / tool calls / failed calls | 54 / 51 / 3 | 92 / 88 / 20 |
| Output tokens | 14K | 23K |
| Generation, from the session | 113 t/s | 108 t/s |
| Prefill, from the session | 2,050 t/s | 1,396 t/s |
| Drafts accepted (server log) | 86% | |

- **Without extensions it failed.** It wrote neither the design nor the plan document, and in the finish step
  started `uvicorn` in the foreground and waited on it for over 30 minutes. When the server was stopped, it
  started it again. That is why Mellum runs with extensions only.
- **With extensions it was fast but skipped tests.** Phase 2 took 2.5 minutes, but execution did not write all the
  test files its own plan named, and the finish check did not notice. The workshop's finish check now refuses a
  plan whose named test files are missing (workshop commit `29d225e`, the extensions in `starter/`).
- **About twice the speed of the 6-bit MLX runs** in total time, though the extensions also changed between them.

## Bonsai drafting

Bonsai's MTP drafting was benchmarked like Qwen4's: the same two prompts, 800 tokens at seeds 1 and 2, two rounds
in alternating order, on the fork with the setup's flags.

| Setting | Short prompt | 27K-token prompt |
|---|---|---|
| No drafting | 44.8 t/s | 31.6 t/s |
| p-min 0.4 | 38.7 t/s | 31.4 t/s |
| p-min 0.6 (the setup) | 42.2 t/s | 33.1 t/s |
| p-min 0.8 | 37.9 t/s | 32.5 t/s |

At p-min 0.6 drafting is about neutral: 6% slower on an empty conversation, 5% faster at 27K, with about 92% of
drafts accepted. The first round ran up to 26% faster than later ones as the machine heated, which is larger than
any difference between settings. The setup keeps p-min 0.6, Bonsai-demo's default.

Bonsai's slowness against Qwen4 comes from elsewhere: it is a dense 27B model, so each token costs more as the
context grows (55 t/s empty, 35 t/s at 32K in `llama-bench`), and it thinks more.

## Recommendations

- **Use the `/skill:` prompt forms for every phase.** They are what made
  Mellum plan correctly; they have not yet been tried with Qwen4 or Bonsai.
- **Use the exact finish wording `keep-branch.ts` accepts** in every phase's
  README section, so the roadmap gets marked done.
- **Keep the extensions for workshop runs.** Without them both larger models
  merged into `dev` and deleted their branch on llama.cpp. On ds4 Qwen4
  stopped to ask instead, so the merge is a risk, not a certainty.
- **ds4 is a workable Qwen4 server for Pi.** It needs no extra setup beyond
  the provider entry. On the updated build, three runs per arm gave a median
  of about 6 minutes either way.
- **Draft one token for Qwen4.** Set `spec-draft-n-max = 1` in the
  llama.cpp preset and pass `--mtp` to ds4, in memory and with SSD
  streaming: 16–22% faster generation, against nothing from three-token
  drafts.
- **For Qwen4, tune the extensions rather than drop them.** They cost no
  time at the median and kept runs predictable and conversations about 30%
  smaller. Fix the plan re-saves, accept the plain finish prompt (or change
  the README), and turn design filenames into slugs.
- **For Mellum, be ready to steer.** Its fourth run needed none, but the
  third needed `Continue.` three times after empty replies. Check the
  committed tree from a clean checkout, not only the test result.
- **Check what Mellum writes.** Its code passed its tests but was rough:
  see its fourth run above. Its review did not catch the problems.
