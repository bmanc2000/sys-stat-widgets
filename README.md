# winfo

A slim strip of desktop gadgets for Windows 11: CPU, memory, GPU, drives, network, a round clock and a month calendar.
It docks to any side of any display, or floats.

What it does is in [docs/spec.md](docs/spec.md), how it works in [docs/architecture.md](docs/architecture.md).

## Working on it

Needs [Task](https://taskfile.dev) and [uv](https://docs.astral.sh/uv/) **0.9 or newer**. With an older uv the tasks stop
and say so; run `uv self update`, or use a newer one just for this: `task test UV="uv tool run uv@latest"`.

| Command | What it does |
|---|---|
| `task run` | Start winfo from this folder |
| `task test` | Run the tests |
| `task tidy` | Format and fix lint |
| `task build` | Lint, test and build the wheel |

Settings and the log are in `%LOCALAPPDATA%\winfo`.
