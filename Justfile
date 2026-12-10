# Thin wrappers around the `ac` CLI. `just` lists them.

default:
    @just --list

# Install Python and Node dependencies (Pi is pinned in package.json)
install:
    uv sync
    npm ci --no-audit --no-fund

# Check this machine and which setups are ready
doctor:
    uv run ac doctor

# Download engines and model files for one or more setups, and write the isolated Pi home
setup *setups:
    uv run ac setup {{ setups }}

# Start a setup's model server (stop it with `just stop`)
server setup:
    uv run ac server start {{ setup }}

stop:
    uv run ac server stop

# One run: just run mellum-q8-llamacpp --arm ext --phases 2-4
run setup *args:
    uv run ac run {{ setup }} {{ args }}

# An overnight plan, kept awake
batch plan:
    caffeinate -i uv run ac batch {{ plan }}

# The results table (pass --mode p2-4 for chained runs)
table *args:
    uv run ac table {{ args }}

# Everything that must pass before a commit
test:
    uv run ruff format --check src tests
    uv run ruff check src tests
    uv run ty check src
    uv run pytest -q
    npm run --silent test:extensions
