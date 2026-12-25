# nanoapp

PySide6 (Qt for Python) desktop app with a QML UI for lab work, being rewritten around plugins: instruments,
experiments and analyses run as worker processes in their own environments. The design is fixed in `specs/`
before any code: read `specs/constitution.html`, `tech_stack.html` and `roadmap.html` first, then the spec
and plan of the milestone in hand (`specs/m<N>_*.html`).

## Layout
- One uv workspace: the app at the root (`src/nanoapp/`: `app.py`, the Qt bridges in `bridges/`, the QML in
  `qml/NanoApp/`), `packages/nanoapp-core` (`nanoapp_core`) and `packages/nanoapp-sdk` (`nanoapp_sdk`).
- The SDK holds the plugin author's interface (`declare/`, `kinds`, `testing`) and the worker that runs
  inside a plugin's environment (`runtime/`, `transport/`); `tooling/` is the `sync | check | run` command.
- The core finds plugins, builds their environments, starts and watches the workers and runs experiments,
  queues and analyses: `plugins`, `environments`, `worker`, `live/` (the instruments), `runner`, `runcontrol`,
  `runqueue`, `runstate`, `actor`, `cli`.
- Plugins are NOT workspace members: each is a standalone project with its own lock file and environment.
  First-party, in `plugins/`: `fet-sweeps`, `fet-analyses`, `lock-in`, `pulses`; drivers `keithley`, `sr830`,
  `hp34401a`; simulated `sim-source-meter`, `sim-lock-in`, `sim-cryostat`.
  Test-only plugins live in `packages/nanoapp-core/tests/plugins/`.
- `tests/` holds tests that cross packages, by area: `bridges/`, `screens/`, `core/`, `packaging/`, `rules/`
  (guards) and `harness/` (screen handles). Each package has its own `tests/`; the core's shared test
  helpers are the package `core_support/`, imported normally (`pythonpath` in `pyproject.toml`).
- `tools/`: the fakes (`tools/fakes/`, shared by tests and pictures) and the picture tool `tools/shots.py`.
- `guide/`: the user and author guide, en and it; `specs/`: specs and plans.

## Toolchain
- Python 3.14 for the app and the core; the SDK must run on Python 3.11 and newer.
- `uv` with `uv.lock` committed. Runtime dep: `pyside6`. Dev group: `ruff`, `pytest`, `nanoapp-sdk`.
- CI, GitHub Actions:
  - `ci.yml`, on pull requests and pushes: `Lint` and `Tests (ubuntu-latest)` (`--quick`). These two are
    the checks `master` requires.
  - `full.yml`, nightly, on `v*` / `sdk-v*` tags and by hand: the full suite on Windows, Linux and macOS,
    the SDK alone on Python 3.11 to 3.13, the plugins in their own environments, the packages, and the
    release.

## Commands
- Install: `uv sync`.
- Test: `uv run pytest` (collects `tests/` and `packages/`). Locally: `uv run pytest --quick -n 8 --dist
  loadgroup` (never `-n auto`). Screen tests run offscreen: `QT_QPA_PLATFORM=offscreen
  QT_QUICK_BACKEND=software NANOAPP_REQUIRE_DRAW=1`.
- SDK on an older Python: `uv run --no-project --python 3.11 --with pytest --with-editable
  packages/nanoapp-sdk pytest packages/nanoapp-sdk/tests`.
- Plugin tests: `uv run pytest` inside `plugins/<name>/` (its own environment, not the workspace's). A test
  runs an experiment with `testing.start(...).wait()`.
- SDK command, inside a plugin folder: `uv run python -m nanoapp_sdk sync | check | run`.
- Core command: `uv run python -m nanoapp_core plugins | instruments <instruments.toml> | run <experiment> --instruments
  <instruments.toml>`. `instruments.example.toml` uses the simulated source meter.
- Lint / format: `uv run ruff check` and `uv run ruff format`. QML: `pyside6-qmllint --max-warnings 0`;
  translations: `uv run python scripts/translations.py --check`; guide: `uv run python scripts/guide.py
  check` (pictures: `guide.py pictures`, once per milestone).
- Run: `uv run nanoapp` (`nanoapp.app:main`). Do not launch the GUI headless.
- Release: a `vX.Y.Z` tag on `master` (app, now 0.4.0) or `sdk-vX.Y.Z` (SDK, now 0.13.0) runs `full.yml`,
  which publishes only when everything passes.

## Traps
- The SDK imports the standard library only; the core may also import `nanoapp_sdk`.
  `tests/rules/test_boundaries.py` fails the build otherwise. The core never imports Qt or plugin code.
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
- Windows and macOS are tested only by the nightly and tag run (`full.yml`), not on pull requests.

## Conventions
- Spec before code: a milestone gets a spec, then a plan, then failing tests, then code.
- One branch and one pull request per milestone (`m8-0-2-reimagine`, ...), merged into `master` when CI
  is green. Agents work on sub-branches that are reviewed and merged into the milestone branch locally;
  they never open pull requests.
- Commits: `type(scope): summary`, one concern each, authored by Giulio only, with no AI attribution.
- Match surrounding Python style; no drive-by refactors.

## Do not touch
- `old/` (the production Tkinter app) and `examples/` (feature list and example flow): gitignored reference
  material, read-only.
- `.venv/`, `.ruff_cache/`, `.lavish/`.
