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
| `plugins/` | The plugins that ship with the repository: a simulated source meter and the transfer curve |
| `tests/` | Tests that cross packages |
| `specs/` | Constitution, tech stack, roadmap, and a spec and plan per milestone |

## Try it

The command line of the core lists the plugins, connects the instruments of a bench and runs an experiment.
Ctrl+C stops a run and brings the instruments to their safe state.

```bash
uv run python -m nanoapp_core plugins
```

```bash
uv run python -m nanoapp_core bench bench.example.toml
```

```bash
uv run python -m nanoapp_core run transfer-curve --bench bench.example.toml
```

With `--data`, the run is saved as a folder of its own (`run.json`, `points.parquet`, `log.jsonl`) under
`<data>/<user>/<group>/`, and a CSV and a PNG are written to its `exports/`:

```bash
uv run python -m nanoapp_core run transfer-curve --bench bench.example.toml --data runs --user Giulio --group FETs
```

```bash
uv run python -m nanoapp_core runs --data runs
```

`show <run folder>` prints a run's record, first points and log; `export <run folder> --to csv|feather|png`
writes its files again.

The run goes through separate worker processes on a simulated instrument; nothing real is touched.
