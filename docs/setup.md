# Setting up

`ac setup SETUP...` does everything a setup needs, and does nothing twice:

1. **Checks disk space.** It adds up the model files not yet in the Hugging Face cache and refuses if they would
   leave less than 10 GB free.
2. **Installs the engine** into `.cache/engines/NAME/`, pinned in [`setups/engines.toml`](../setups/engines.toml):
   - `llama-cpp`: the upstream ggml-org release tarball b12977, the same build (commit `1579b0254`) as Homebrew
     llama.cpp 1.1.1, which the earlier runs used. After unpacking, `ac setup` checks `llama-server --version`
     names that commit.
   - `prism`: PrismML's llama.cpp fork, release `prism-b12335-2a9effa`. Bonsai's PQ2_0 weights only load here.
   - `ds4`: a clone of [antirez/ds4](https://github.com/antirez/ds4) at `68112aa`, built with `make`.
3. **Downloads the model files** at the pinned revision with `huggingface_hub` into the shared Hugging Face cache
   (`~/.cache/huggingface/hub`, or `HF_HOME`), so files you already have are reused. ds4's file comes from ds4's
   own `./download_model.sh`, which checks its SHA-256. If you already have that 66 GB file, link it instead:
   `ac setup qwen4-ds4 --use-file model=~/ds4/gguf/Qwen4-35B-A3B-Q4_K-Routed-BF16.gguf`.
4. **Clones Superpowers** at the pinned commit into `.cache/superpowers/`; each run gets a copy, so Pi doesn't
   clone it per run.
5. **Writes the Pi home** `.pi-home/`: `models.json` with a provider for every setup, and `settings.json`. Every
   Pi call sets `PI_CODING_AGENT_DIR` to this folder, so your own `~/.pi` is never read or written.
6. **Installs Pi** with `npm ci` if `node_modules/.bin/pi` is missing. Pi is pinned to 1.8.0 in `package.json`.

`ac doctor` shows what is installed, what is left to download, and whether your Mac has the memory a setup needs.

## A setup file

Each file in [`setups/`](../setups/) is the single source of truth for one setup. The fields:

| Field | Meaning |
|---|---|
| `title` | One line for humans |
| `arms` | Which arms this setup runs; the first is the default for `ac run`. See [decisions.md](decisions.md#arms) |
| `memory_gb` | Roughly what the server needs, weights plus KV cache at the configured context |
| `[server] engine` | A key in `engines.toml` |
| `[server] port` | Where the server listens; also Pi's base URL (`http://127.0.0.1:PORT/v1`) |
| `[server] args` | The server's arguments. `{port}`, `{model_id}`, `{file:KEY}` (a path from `[files.KEY]`) and `{engine_dir}` are filled in, and `{lock_gb:N}` becomes this Mac's memory minus N GiB (the flag before it is dropped when that is zero or less) |
| `[server] cwd` | Where to start the server, if it matters (ds4 resolves `gguf/` paths from its checkout) |
| `[files.KEY]` | A model file: `repo`, `revision` and `path` on Hugging Face, or `ds4_target` for ds4's downloader; `size_gb` for the disk check |
| `[pi]` | Pi's `provider` name, `model_id`, default `thinking` level and `context_window` |
| `[pi.model]` | The rest of Pi's model entry: `maxTokens`, `reasoning`, `input`, `samplingParams`, `thinkingLevelMap` and `compat`. In `thinkingLevelMap`, `""` stands for null (TOML has none): Pi hides that level |
| `[pi.settings...]` | Merged into the run's `.pi/settings.json`, for settings one model needs, such as Bonsai's compaction |

To see the exact server command without starting anything:

```bash
uv run ac server start bonsai-prism --dry-run
```

## Adding a setup

Copy the closest file in `setups/`, change the model files and arguments, and pick a provider name. Setups that
share a provider must share a port (they share one `models.json` entry). Then `ac setup NEW` and a short run.
If the server is a new engine, add it to `engines.toml`; `kind = "release"` takes a tarball URL, `kind = "git"`
a repo, commit and build command.

## Memory

The setups were run on a 128 GB M5 Max. Rough needs: Mellum Q8 about 24 GB, Bonsai about 24 GB at its full 262K
context, Qwen4 on llama.cpp about 64 GB, Qwen4 on ds4 about 72 GB in memory or about 11 GiB with SSD streaming
(slower, see [results.md](results.md#qwen4-on-ds4-with-ssd-streaming)). To fit a smaller Mac, lower the context
(`-c` or `--ctx`) and Pi's `context_window` together.
