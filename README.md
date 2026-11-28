# NanoApp

[![CI](https://github.com/kodai2199/nanoapp/actions/workflows/ci.yml/badge.svg)](https://github.com/kodai2199/nanoapp/actions/workflows/ci.yml)

A desktop app for physics-lab measurements: it drives instruments, runs experiments and keeps the data.
Instruments, experiments and analyses are plugins written in plain Python, each in its own environment.

NanoApp is being rewritten from an older Tkinter app and is not ready for the lab yet. The design is
written down before the code: see [`specs/`](specs/), starting with `constitution.html`, `tech_stack.html`
and `roadmap.html` (open them in a browser).

## Development

You need [uv](https://docs.astral.sh/uv/); it downloads Python by itself.

```bash
uv sync
uv run pytest
uv run ruff check
```

## Layout

| Path | What |
|---|---|
| `src/nanoapp/` | The app: window, QML, the Qt bridge |
| `packages/nanoapp-core/` | Run control, workers and data. Standard library only, no Qt |
| `packages/nanoapp-sdk/` | What a plugin author imports. Standard library only, Python 3.11 and newer |
| `tests/` | Tests that cross packages |
| `spikes/` | Throwaway experiments that informed the design |
| `specs/` | Constitution, tech stack, roadmap, and a spec and plan per milestone |
