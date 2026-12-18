# Working on NanoApp

!!! abstract "At a glance"
    One repository holds the app, the core, the SDK and the first-party plugins. `uv sync --python 3.14` sets it up,
    `uv run pytest` tests it, `uv run ruff check` lints it. Work goes spec, plan, failing tests, code; one branch and
    one pull request per milestone. Tests never touch a real instrument.

## What lives where {#layout}

The app and the two packages it builds on form one uv workspace, with one lock file. Plugins do not: each is a standalone project with its
own lock file and its own environment, as it will be on a lab PC.

```mermaid
flowchart TB
  subgraph REPO["Repository"]
    subgraph UV["One uv workspace, one lock file"]
      APP["App · src/nanoapp"]
      CORE["Core · packages/nanoapp-core"]
      SDK["SDK · packages/nanoapp-sdk"]
    end
    subgraph PL["plugins/ · each its own project and environment"]
      P1["fet-sweeps"]:::plugin
      P2["sim-source-meter"]:::plugin
      P3["keithley and others"]:::plugin
    end
    UV ~~~ PL
  end
  classDef plugin fill:#8b3fd926,stroke:#8b3fd9
```

| Folder | What it holds |
|---|---|
| `src/nanoapp/` | The window: QML, the bridges that connect it to the core, the translations (`i18n/`). |
| `packages/nanoapp-core/` | Finds plugins, builds their environments, runs and watches the workers, keeps the data. |
| `packages/nanoapp-sdk/` | What a plugin author imports, and the worker that runs inside a plugin's environment. |
| `plugins/` | The first-party plugins, among them `fet-sweeps`, `keithley` and `sim-source-meter`. |
| `tests/` | Tests that cross packages and the window's tests. Each package also has its own `tests/`. |
| `specs/` | The design, in HTML: open the files in a browser. |
| `guide/` | This guide. See [Writing the guide](guide.md). |

Test-only plugins live in `packages/nanoapp-core/tests/plugins/`.

## Set up and run the tests {#setup}

[uv](https://docs.astral.sh/uv/) is the only prerequisite; it downloads Python by itself.

```sh
uv sync --python 3.14
uv run pytest
```

Pass `--python 3.14` explicitly: the pin in `.python-version` is not tracked, and a bare `uv sync` in a fresh
worktree can pick a newer interpreter.

`uv run pytest` collects `tests/` and `packages/`. Qt runs offscreen (the test set-up sets `QT_QPA_PLATFORM`), so
no display is needed.

- `--quick` leaves out the tests that took more than a second in CI. Use it for the local loop; CI runs them all.
- `-n 8 --dist loadgroup` runs the tests on eight processes (pytest-xdist), keeping the tests that share a build on
  one worker. Keep the number modest: Qt tests are heavy, and one worker per core (`-n auto`) can exhaust the memory
  of a desktop.
- `NANOAPP_REQUIRE_DRAW=1` turns a screen test that could not draw its window from a skip into a failure. CI sets it;
  set it too before trusting a green screen test.
- `NANOAPP_REQUIRE_PYARROW=1` does the same for the pulses screen test, which needs pyarrow from uv's offline cache. The
  nightly run warms that cache and sets it.

??? note "Details: tests with real worker processes"
    Core tests start real worker processes on fake instruments. They wait on events, never on fixed sleeps, and leave
    no `nanoapp_sdk worker` process behind. A few files that drive real plugin processes through the window run
    alone in CI, because under load their timing is not what the test is about.

    The test set-up (`conftest.py`) points `HOME` and the per-user folders at a temporary folder and refuses any
    write under the real home. Anything under a user's home is live data: a test never writes there.

??? note "Details: plugins, and the SDK on its oldest Python"
    A plugin is tested in its own environment, from its own folder:

    ```sh
    cd plugins/fet-sweeps
    uv run pytest
    uv run python -m nanoapp_sdk check
    ```

    The SDK must run on Python 3.11 and newer. Run its tests on the oldest:

    ```sh
    uv run --no-project --python 3.11 --with pytest --with-editable packages/nanoapp-sdk pytest packages/nanoapp-sdk/tests
    ```

    A plugin's manifest is generated. After changing an `@experiment` or `@driver` declaration, run
    `uv run python -m nanoapp_sdk sync` in the plugin folder.

## Keep the lint clean {#lint}

```sh
uv run ruff check
uv run ruff format
```

Code that runs in a plugin environment (the SDK, the plugins) must parse on the oldest plugin Python. Ruff targets it
per folder, so `ruff format` does not write 3.14-only syntax into it. Match the style around the lines being changed;
a diff carries no drive-by refactors.

CI runs more checks than these two. Run them when the change touches what they cover:

- QML: `git ls-files 'src/nanoapp/qml/**/*.qml' | xargs uv run pyside6-qmllint --max-warnings 0 -I src/nanoapp/qml`.
  It catches a misspelt bridge property or method; it does not check the number of arguments of a call.
- `uv run python scripts/translations.py --check` and `uv run python scripts/bridge_types.py --check` fail when a
  generated file is out of date (see [Translate the app](#translate)).
- `uv run python scripts/guide.py check` for the guide.

QML and Python are coupled by context-property and signal names. A rename on one side silently breaks the other:
grep both trees before renaming.

## Respect the boundaries {#boundaries}

```mermaid
flowchart LR
  APP["App"] -->|imports| CORE["Core"]
  CORE -->|imports| SDK["SDK"]
  PLUGIN["Plugin"]:::plugin -->|imports| SDK
  classDef plugin fill:#8b3fd926,stroke:#8b3fd9
```

- The SDK imports the standard library only. A plugin author needs Python and the SDK, nothing else.
- The core may also import the SDK. It never imports Qt or plugin code: plugins run in worker processes.
- The app imports the core and Qt, never the SDK or a plugin.
- A plugin imports whatever its own environment holds, and of NanoApp only the SDK.

`tests/rules/test_boundaries.py` reads the `import` statements and fails the build on a breach.

## How a change flows {#flow}

```mermaid
flowchart LR
  S["Spec"] --> P["Plan"] --> T["Failing tests"] --> C["Code"] --> PR["Pull request"] --> CI["CI green"]
```

1. Spec before code: a milestone gets a spec, then a plan, then failing tests, then the code. Read
   `specs/constitution.html`, `tech_stack.html` and `roadmap.html` first, then the spec and plan of the milestone in
   hand (`specs/m<N>_*.html`).
2. One branch and one pull request per milestone (`m0-foundations`, and so on). The pull request is merged into
   `master` when CI is green. For a small fix, a branch of its own is enough.
3. Commit messages read `type(scope): summary`, in the imperative, at most 72 characters; the body says why. One concern
   per commit.

??? note "Details: what CI runs"
    - A pull request, and a push to master, runs lint and `pytest --quick` on Linux: a few minutes.
    - The nightly run, a tag run and a manual run (workflow "Full CI and release") run everything: the full
      test suite on Windows, Linux and macOS, the SDK on Python 3.11 to 3.14 and the plugins on 3.11 and 3.14,
      each in its own environment, and the packages (wheels, zip, installers, package-manager checks). A tag
      publishes its release only after all of them pass. Windows and macOS can be tested only through this run.
    - Lint covers ruff, qmllint, the generated translations and bridge types, and the guide check.

    Re-run only the current head of a branch: re-running an older run cancels the run in progress.

## Never touch a real instrument {#instruments}

Instrument code addresses real lab hardware over VISA or GPIB-style links. Tests use fakes: every kind has a
simulated driver, and `sim-source-meter` is the one to reach for. A test never opens a real instrument
session.

## Translate the app {#translate}

The app speaks English and Italian. Every visible text in QML is wrapped in `qsTr`; the translations live in
`src/nanoapp/i18n/app_en.ts` and `app_it.ts`, compiled to `.qm` files.

1. Change or add the text in the QML.
2. Run `uv run python scripts/translations.py`. It runs `pyside6-lupdate` over the QML and `pyside6-lrelease`, so the
   `.ts` files keep their translations and a new text arrives unfinished.
3. Fill the translation in `app_it.ts` (Qt Linguist, or a text editor) and run the script again to compile it.
4. Commit the `.ts` and `.qm` files with the QML change. `--check` changes nothing and exits 1 when they are out of
   date; CI runs it.

The guide quotes the app's texts: a label marked `**Name**{.ui}` has to exist in these files, so a rewording ripples
into the guide ([Writing the guide](guide.md#ui-names)). Labels that a plugin supplies are translated in the plugin
itself ([Labels in several languages](../write/languages.md)).
