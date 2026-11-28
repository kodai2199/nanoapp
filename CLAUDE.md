# nanoapp

PySide6 (Qt for Python) desktop app with a QML UI for lab work, being rewritten around plugins: instruments,
experiments and analyses run as worker processes in their own environments. The design is fixed in `specs/`
before any code: read `specs/constitution.html`, `tech_stack.html` and `roadmap.html` first, then the spec
and plan of the milestone in hand (`specs/m<N>_*.html`).

## Layout
- One uv workspace: the app at the root (`src/nanoapp/`, today's stub), `packages/nanoapp-core`
  (`nanoapp_core`) and `packages/nanoapp-sdk` (`nanoapp_sdk`).
- The SDK holds the plugin author's interface (M1) and, as private modules (`_protocol`, `_worker`), the
  protocol and the worker that runs inside a plugin's environment.
- The core (M2) finds plugins, builds their environments, starts and watches the workers and runs an
  experiment: `plugins`, `environments`, `worker`, `bench`, `instruments`, `runstate`, `session`, `cli`.
- Plugins are NOT workspace members: each is a standalone project with its own lock file and environment.
  First-party: `plugins/transfer-curve/` and `plugins/sim-source-meter/`. Test-only plugins live in
  `packages/nanoapp-core/tests/plugins/`.
- `tests/` holds tests that cross packages; each package has its own `tests/`.

## Toolchain
- Python 3.14 for the app and the core; the SDK must run on Python 3.11 and newer.
- `uv` with `uv.lock` committed. Runtime dep: `pyside6`. Dev group: `ruff`, `pytest`, `nanoapp-sdk`.
- CI: GitHub Actions, `.github/workflows/ci.yml`: tests on Windows, Linux and macOS, the SDK alone on
  Python 3.11 to 3.13, the plugins in their own environments on the three systems on Python 3.11 and 3.14,
  lint on Linux.

## Commands
- Install: `uv sync`.
- Test: `uv run pytest` (collects `tests/` and `packages/`).
- SDK on an older Python: `uv run --no-project --python 3.11 --with pytest --with-editable
  packages/nanoapp-sdk pytest packages/nanoapp-sdk/tests`.
- Plugin tests: `uv run pytest` inside `plugins/<name>/` (its own environment, not the workspace's).
- SDK command, inside a plugin folder: `uv run python -m nanoapp_sdk sync | check | run`.
- Core command: `uv run python -m nanoapp_core plugins | bench <bench.toml> | run <experiment> --bench
  <bench.toml>`. `bench.example.toml` uses the simulated source meter.
- Lint / format: `uv run ruff check` and `uv run ruff format`. `src/nanoapp` and `tests/test_keithley.py`
  are excluded until M4 rebuilds the stub.
- Run: entry point is not confirmed (`src/nanoapp/main.py`); check `[tool.pyside6-project]` in
  `pyproject.toml` before guessing. Do not launch the GUI headless.
- Release: none defined (version `0.1.0`).

## Traps
- The SDK imports the standard library only; the core may also import `nanoapp_sdk`.
  `tests/test_boundaries.py` fails the build otherwise. The core never imports Qt or plugin code.
- Core tests start real worker processes on fake instruments: wait on events, not fixed sleeps, and leave
  no `nanoapp_sdk worker` process behind.
- A plugin's manifest is generated: after changing an `@experiment` or `@driver` declaration, run
  `python -m nanoapp_sdk sync` in the plugin folder.
- Code that runs in a plugin environment (the SDK, plugins) must parse on the oldest plugin Python. ruff
  targets it per folder (`[tool.ruff.per-file-target-version]`); without that, `ruff format` writes
  3.14-only syntax such as an unparenthesised `except A, B:`.
- `.python-version` is listed in `.gitignore` although it exists and pins 3.14; do not rely on it being
  tracked, and do not "fix" the ignore rule unasked.
- Instrument code addresses real lab hardware over VISA/GPIB-style links. Tests must use fakes; never open
  a real instrument session from an agent run.
- QML and Python are coupled by context-property and signal names. A rename on one side silently breaks the
  other, so grep both `src/` trees before renaming.
- The user/experiment data location is not defined in the repo; treat any path under a user's home as live
  data and never write to it from tests.
- Windows and macOS can only be tested through CI.

## Conventions
- Spec before code: a milestone gets a spec, then a plan, then failing tests, then code.
- One branch and one pull request per milestone (`m0-foundations`, ...), merged into `master` when CI is
  green.
- Commits: `type(scope): summary`, one concern each, authored by Giulio only, with no AI attribution.
- Match surrounding Python style; no drive-by refactors.

## Do not touch
- `old/` (the production Tkinter app) and `examples/` (feature list and example flow): gitignored reference
  material, read-only.
- `.venv/`, `.ruff_cache/`, `.lavish/`.
