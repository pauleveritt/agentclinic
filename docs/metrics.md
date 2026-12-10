# Metrics

Every number in `ac table` comes from two sources: Pi's session file (what the agent did) and the server's log
(how fast the model ran). The code is [`src/agentclinic/metrics.py`](../src/agentclinic/metrics.py).

## From the run

| Row | Definition |
|---|---|
| Design, Plan, Execute | Wall-clock seconds from sending the stage's first prompt until Pi settles after its last follow-up |
| Total (finish left out) | Design + plan + execute. The finish step is reported on its own: it mostly measures how a model handles git and the roadmap, and without extensions it can run very long |
| Phase done | Runs whose phase check passed, out of all runs (see [running.md](running.md#the-phase-check)) |
| Finish retried | Runs whose finish the extensions refused once, so the driver let the model fix it and finish again |

## From the Pi session

| Row | Definition |
|---|---|
| Turns | Assistant messages |
| Tool calls | `toolCall` parts in assistant messages |
| Failed tool calls | Tool results with `isError` |
| Output tokens | Sum of each reply's `usage.output`, thinking included |
| Compactions | Compaction records |
| Largest context | The largest new input + cached input + output of any one reply |
| Generation (t/s) | Σ output ÷ Σ seconds, over replies with at least 300 output tokens and under 1,500 new input tokens |
| Prefill (t/s) | Σ new input ÷ Σ seconds, over replies with at least 4,000 new input tokens and under 200 output tokens |

A reply's **seconds** are the time since the previous timestamped record in the session: the user message or
tool result it answers. **New input** is `usage.input + usage.cacheWrite`, the part of the prompt the server had
to read rather than take from its cache.

The thresholds pick replies dominated by one kind of work. A reply with lots of output and little to read
measures generation; one with lots to read and little output measures prefill. Each is a weighted mean, so long
replies count for more. Both include Pi's own overhead and network time, so they run a little under the server's
figures.

Some servers report no cache split (every reply shows its whole prompt as new input). The module notices when no
reply in a session has `cacheRead` and then drops the new-input limit for generation and reports no prefill. The
earlier shootout made that exception by model name for Mellum on LM Studio; applied to llama.cpp sessions it
lowered Mellum Q8's generation figure from 113 to 106 t/s.

## From the server log

| Row | Definition |
|---|---|
| Server prefill (t/s) | llama.cpp: Σ tokens ÷ Σ time of the `prompt eval time` lines. ds4: the `prefill chunk N/N (100.0%)` lines |
| Server generation (t/s) | llama.cpp: the `eval time` lines. ds4: the last `decoding` line before each `finish=` |
| Drafts accepted | llama.cpp's `draft acceptance` lines: accepted ÷ drafted tokens |

The server figures are the cleanest measure of raw speed. The session figures are closer to what the agent
experiences.

## Per stage and per phase

`metrics.json` has the session metrics for every stage, for every phase, and for the whole run. A stage's window
is the time between its first prompt and the end of its last follow-up, so the stages add up to the run.
