# Decisions and settings

Everything below can change a result. Each entry gives the value, why it was chosen, and the evidence. If you
change one, say so when you publish numbers.

## The task

| Decision | Value | Why |
|---|---|---|
| Subject | AgentClinic Phase 2 (Complaints Board), from the JetBrains Academy AI development workshop, copied into `starter/` with Phase 1 done | Small enough to finish in minutes, big enough to need a design, a plan, code and tests |
| Phases 3 and 4 | Optional (`--phases 2-4`), same session, gated by the phase check | Shows how a model handles a growing context and its own earlier code; a broken phase would make later timings meaningless |
| Stages | design, plan, execute, finish: one prompt each, as the workshop README does | Matches how a person runs the workshop |
| Timed total | Design + plan + execute; finish reported separately | Without extensions the finish step measured git habits (merging, asking which branch) and once ran 8 minutes |
| Acceptance | Every design and plan is approved as written; no review | The shootout measures the model, not a reviewer |
| Fresh start | Each run copies the starter and commits it; no branches of the workshop repo | Every run starts identically, and results don't depend on a local git history |
| Starter README | The same for both arms | Earlier runs started from different workshop commits whose README prompts differed; now the prompts live in `prompts/` |
| `tests/conftest.py` | The FastAPI testing skill mentions one; the starter has none | Kept as in the workshop. A model that looks for it finds nothing and moves on |

## Arms

| Decision | Value | Why |
|---|---|---|
| Arms per setup | Qwen4 (both servers) and Bonsai: no extensions. Mellum: extensions only | The with-extensions findings for Qwen4 and Bonsai are established ([results.md](results.md#the-extensions-set-the-behavior)): design saved early, a separate review, smaller conversations, and no speed difference at the median. Dropping that arm halves a batch. Mellum without extensions fails (below) |
| No extensions (`pi/arms/noext.json`) | Pi's built-in tools plus `find` and `grep`; MCP, code mode and tool search off; Superpowers pinned | The plainest agent that can still use Superpowers |
| Extensions (`pi/arms/ext.json`) | The workshop's 11 Pi extensions at workshop commit `29d225e`, which includes the finish check's missing-tests guard | The final state of the workshop's guardrails |
| Prompt form | `noext` plain ("Use Superpowers to…"), `ext` `/skill:` forms | The `/skill:` forms put the skill's text in the message, which Mellum needs to plan correctly. The extensions' finish check accepts only the skill-form finish prompt |
| Follow-ups | Skip-questions once at design; `Continue.` up to 3 times after an empty reply | What the workshop README tells a person to do; without them Mellum stalls on empty replies |
| Refused finish | With extensions: one `Continue.` so the model can act on the refusal, then the finish prompt once more | A refusal ends the prompt before the model gets a turn, so without a follow-up a fixable gap (Mellum Q8 skipping one planned test file) fails the phase. A person in the workshop would let the model fix it. "Phase done" therefore means "done after at most one nudge"; `finish_retried` in `meta.json` shows which runs needed it. The fix-up time counts in the finish step, which the timed total leaves out |
| Mellum without extensions | Not run | On 2026-12-09 Mellum Q8 without extensions skipped the design and plan documents, then started `uvicorn` in the foreground in the finish step and hung; when it was stopped, it started it again |

## Models and servers

| Setup | Decision | Why |
|---|---|---|
| All llama.cpp setups | Upstream release b12977 (commit `1579b0254`), `llama-server` started directly with `--alias` | One build for every model that runs on upstream, with comparable logs. The earlier runs used Homebrew's `llama serve` router at the same build; running the server directly removes the router's model cache, which once made Pi silently use Qwen4 for a Mellum run |
| Qwen4 on llama.cpp | unsloth UD-Q8_K_XL, revision `85a5118`; `-c 0` (the model's full 1M context); `--parallel 1` | The highest-quality quant that fits 128 GB with room to spare |
| Mellum | JetBrains' Q8_0 GGUF plus its BF16 MTP head, revision `4159d68`; 131K context; temperature 0.6, top-p 0.95, top-k 20, min-p 0 | Moved off LM Studio (6-bit MLX) for comparable logs; Q8_0 is the closest GGUF to the 6-bit MLX. Sampling as JetBrains recommends for the thinking model. Results from LM Studio are not directly comparable |
| Bonsai | PrismML fork `prism-b12335-2a9effa`, PQ2_0 with built-in MTP head, revision `28a7093`, plus the Q8_0 vision projector; 262K context | Upstream llama.cpp cannot load PQ2_0, and the Q2_0 file has no MTP head. In `llama-bench` the fork's PQ2_0 ran 813 t/s prefill and 53 t/s generation against 662 and 41 for upstream Q2_0 |
| Bonsai server flags | As Bonsai-demo's start script produced them: `-fa on`, temperature 1.0, top-p 0.95, top-k 20, `--reasoning-format deepseek`, `--reasoning-budget 16384`, `--chat-template-kwargs '{"reasoning_effort":"medium"}'` | The demo's tested settings. The budget stops runaway thinking; in the Bonsai 2.5 template "medium" is the silent baseline (no system line) |
| Qwen4 on ds4 | antirez/ds4 at `68112aa`, its own Q4_K-routed/BF16 file, `--ctx 131072`, `--mtp` | ds4 is a separate engine with its own quant; its result is the server and quant together |
| Qwen4 on ds4, SSD | `--ctx 81920 --ssd-streaming --prefill-chunk 1024 --ssd-streaming-cache-experts 350 --simulate-used-memory {lock_gb:38}` | Fits in about 11 GiB. The lock stops macOS's file cache from holding the experts, so reads really come from the SSD |
| SSD memory lock | All but 38 GiB, computed from the Mac's RAM (90 GB on 128 GB, as in the original runs; none at 38 GB or less) | A fixed 90 GB would fail on a 64 GB Mac and leave more file cache on a larger one; leaving the same 38 GiB free keeps runs comparable across Macs. A real 16 GB Mac has less file cache still, so it would read more from the SSD and run slower |
| Drafting | One token everywhere: `--spec-draft-n-max 1` on llama.cpp, `--mtp` (default one) on ds4, `--spec-draft-p-min 0.6` on Bonsai | Benchmarked outside Pi: one-token drafts gave +16 to +22% generation on Qwen4; three tokens gave −3%. For Bonsai p-min 0.4, 0.6 and 0.8 were all within a few percent of no drafting ([results.md](results.md#drafting-mtp-benchmark)) |
| Restart per run | Every run starts its server fresh | No run reuses another's prompt cache. macOS's file cache still holds the weights after the first load |

## Pi

| Decision | Value | Why |
|---|---|---|
| Pi version | 1.8.0, from `node_modules` | The version all runs used; pinned so a Pi update can't change results |
| Isolated home | `PI_CODING_AGENT_DIR=.pi-home` | A global `enabledModels` or a stale `models-store.json` once made Pi use the wrong model. The run's own settings are the only ones read |
| Providers | Explicit entries in `.pi-home/models.json` from each setup's `[pi]` tables, not Pi's built-in llama.cpp discovery | Discovery only lists models a router has loaded and caches them. The entries copy what discovery generated (Qwen4, Mellum), ds4's documented client settings, and Bonsai-demo's `bonsai.ts` |
| Model check | Before every prompt the driver asks Pi for its model and stops if it is not the setup's | The wrong-model run above |
| Skills | Only Superpowers' skills and the starter's `fastapi-testing` (`--no-skills` plus explicit `--skill` folders); the list is saved as `skills` in `meta.json` | Pi also reads `~/.agents/skills/`, which `PI_CODING_AGENT_DIR` does not isolate. A test run offered the model four unrelated skills from the author's machine. The pre-harness runs had the same exposure |
| Git identity | Each work folder sets `user.name agentclinic` and `user.email agentclinic@example.invalid` | Otherwise the model's commits carry the runner's global git identity, and bundles are published |
| Final snapshot | Files the model left uncommitted are committed on a separate branch, `agentclinic-final`, before bundling | The finish step marks the roadmap without committing it; `ac check` re-grades from the snapshot. `agentclinic-run` keeps only the model's own commits |
| Thinking level | `medium` for every setup | The middle setting each template supports. ds4 ignores `reasoning_effort` for Qwen4, so on ds4 Qwen4 thinks at its default |
| Thinking format | Qwen4 and Mellum on llama.cpp `qwen-chat-template`; Bonsai `chat-template` with `enable_thinking`, `reasoning_effort` and `preserve_thinking`; ds4 `deepseek` | What each server's template expects |
| Max tokens | 16,384 per reply (Bonsai 32,768) | Long enough for a plan; Bonsai's thinking needs more room |
| Compaction | Keep the last 8,000 tokens; Bonsai reserves 40,960 and keeps 32,768 | Bonsai's long thinking replies otherwise compact too soon |
| HTTP idle timeout | 900 s | Long prefills on slow setups exceeded Pi's default |
| Headless driving | RPC mode, one Pi process per prompt, `--approve` | `--approve` is needed for Pi to trust the project's settings; dialogs from extensions are cancelled, since no one is there |
| Stage timeout | 45 minutes | Stops a foreground server or a loop; the stage is recorded as timed out |

## Measurement

| Decision | Value | Why |
|---|---|---|
| Speeds | Prefill and generation from both the session and the server log, in every table | Elapsed times alone couldn't explain differences (heat, drafting); rates had to be reconstructed after the fact before |
| Session rate thresholds | See [metrics.md](metrics.md) | The same thresholds as every earlier table; on ds4 they matched the server log within a few t/s |
| Medians | Tables show medians and run counts | Two runs of one setup have differed by 1.7x |
| Order | A balanced Latin square (Williams design): over each cycle of rounds every setup runs once in every position and follows every other setup equally often | The first run of a session is up to 25% faster, and a run inherits heat from the one before. Full balance needs a multiple of the number of setups (4 rounds for 4 setups); the n=6 baseline repeats rounds 1 and 2 |
| Cool-down | 300 s between runs by default | Lets the machine shed some heat; does not fully reset it |
| Privacy | Session files, logs and stage output are saved with the home directory replaced by `~` and the login name by `user` | Results are meant to be published; `ls -l` output in a session shows the login name |

## Known gaps

- **The plain finish prompt** doesn't match what the extensions' finish check accepts. It only runs without
  extensions, where nothing checks it; a test in `tests/test_config.py` documents the gap.
- **Heat** is reduced, not removed. Nothing records chip temperature.
- **One machine.** Every result so far is from one 128 GB M5 Max.
