# plugin-ipc spike (throwaway)

Tests two risks before the constitution is written:

1. Can plugins run as separate worker processes (driver, experiment) behind a small protocol, while the
   author writes plain Python and never sees the protocol?
2. Can a QML window stay live (generated form, live plot, instrument monitor) while that happens?

Nothing here is production code. Nothing in `src/` depends on it.

## Layout

| Path | What | Depends on |
|---|---|---|
| `sdk/nanoapp_sdk/` | What a plugin author imports, plus the worker runtime | stdlib only |
| `host/nanoapp_host/` | Supervisor and run orchestration (`Session`) | stdlib only, no Qt |
| `app/` | PySide6 + QML window on top of `Session` | PySide6 |
| `plugins/sim-smu/` | Driver plugin: simulated two-channel source meter | sdk |
| `plugins/transfer-curve/` | Experiment plugin: gate sweep | sdk |
| `bench.toml` | Instruments, safety limits, role bindings | |
| `tests/` | `unittest` suites, no hardware, no GUI | |

## Protocol (version 1)

One JSON object per line, UTF-8. Host to worker on the worker's stdin, worker to host on its stdout.
The worker's stderr is free text and becomes log lines; a plugin's `print()` goes there.

- Request: `{"id": 7, "method": "call", "params": {...}}`
- Response: `{"id": 7, "result": ...}` or `{"id": 7, "error": {"type", "message", "traceback"}}`
- Notification (no reply): `{"method": "run.points", "params": {...}}`

Either side may send requests. The worker's first line is the notification
`hello {"protocol": 1, "kind": "driver" | "experiment", "pid": <the worker's own process id>}`.

| Direction | Method | Params | Result / meaning |
|---|---|---|---|
| host → any | `describe` | | manifest (see below) |
| host → any | `shutdown` | | worker exits |
| host → driver | `connect` | `address`, `limits` | opens the instrument |
| host → driver | `call` | `channel`, `method`, `args` | return value of the role method |
| host → driver | `state` | | `{"channels": {"a": {"voltage", "current"}, ...}}` |
| host → driver | `make_safe` | | ramps every channel to 0 V |
| host → experiment | `start` | `params` | returns at once; the run continues in the worker |
| host → experiment | `abort` (notification) | | run stops at its next checkpoint |
| experiment → host | `role.call` | `role`, `method`, `args` | host forwards to the bound driver channel |
| experiment → host | `run.state` (notification) | `state`, `error` | `running`, `done`, `aborted`, `failed` |
| experiment → host | `run.points` (notification) | `points` | batched, at most every 50 ms |
| experiment → host | `run.progress` (notification) | `done`, `total` | |

Experiment manifest:

```json
{"name": "Transfer curve", "kind": "experiment",
 "params": [{"name": "vds", "type": "float", "unit": "V", "default": 0.1, "min": -1, "max": 1}],
 "roles": [{"name": "gate", "role": "SourceMeter"}],
 "plots": [["vg", "ids"]]}
```

Driver manifest: `{"name": "Simulated SMU", "kind": "driver", "role": "SourceMeter", "channels": ["a", "b"]}`.

## Run

```bash
uv run python -m unittest discover -s spikes/plugin-ipc/tests -t spikes/plugin-ipc -v
```

```bash
uv run python spikes/plugin-ipc/app/main.py
```

Add `--no-isolation` to the second command to run workers in the app's own environment instead of one
`uv` environment per plugin.

## Findings (2026-11-27, Linux only)

### Held up

- The two plugin files are the whole author-facing surface: 31 and 21 lines, no threads, files, sockets or Qt.
- The same experiment runs unchanged in one process (`nanoapp_sdk.testing.run_inprocess`) and across
  three processes (host, driver worker, experiment worker).
- Each worker runs from its own plugin's `.venv` when launched with `uv run --project`; opening the session
  took about 0.03 s with the environments already built.
- 801 points in 1.84 s (about 435 points/s) with two brokered instrument calls per point, of which 2 ms per
  point is the simulated bus. That puts one brokered call near 0.15 ms. Shared and per-plugin environments
  measured the same.
- Stop leaves the app and both workers alive, and the next run starts normally.
- Killing the experiment worker mid-run still ends with every channel ramped to 0 V, because the driver
  worker survives.
- Safety limits and ramp steps are enforced by the SDK around the author's `set_voltage`, in the driver worker.
- A failure names the author's file and line in the traceback.
- The monitor keeps updating during a run.
- The window works: Giulio ran it on KDE Plasma (Wayland) on 2026-11-27 and confirmed it. That covers the
  generated form, the QtGraphs live plot, the monitor panel and the Python to QML conversions, by eye.
- Killing the app process left no worker behind: both exited when their stdin closed.

### Not proven

- On Windows, a worker launched through `uv run` when its host is killed. `uv run` starts Python as a
  child there, so killing the host may leave the worker; the worker exits on stdin EOF to cover that. The
  first CI run could not answer this (see below); CI has tested it on every run since.
- A cold install: the build backend was already in uv's cache, so first-run network time was not measured.
- Real hardware, large payloads (images, arrays), several experiments at once.

### Windows and macOS (CI, 2026-11-28)

The suite ran on GitHub's Windows and macOS runners for the first time in milestone M0.

- macOS passed everything on the first run.
- Windows passed everything on the first run except one test: the protocol, a run across three processes,
  Stop, a killed experiment worker, and "no worker outlives a killed host" with workers in the app's
  environment. The pipes, the threads and the UTF-8 handling needed no change.
- The one failure was not about Windows. With workers in their own plugin environments, the driver worker
  exited before its first message. The runner had built that environment on an older Python than the
  app's, and `nanoapp_sdk/worker.py` held syntax that only Python 3.14 accepts: `except OSError, ValueError:`
  without parentheses, which `ruff format` writes when it targets 3.14. Linux and macOS had built the same
  environment on 3.14, so they never saw it.
- The host first reported only "exited before hello". It now adds the worker's exit code and the last
  lines of its stderr, which is how the cause was found.

What this adds to the real design:

- Code that runs in a plugin environment (the SDK, every plugin) is linted for, and tested on, the oldest
  Python a plugin may use, not the app's. The root `pyproject.toml` sets this per folder, CI builds the
  plugin environments on 3.12 on every system, and the SDK package is tested alone on 3.11 to 3.13.
- A worker that dies at start-up must say why: exit code and stderr, in the error the operator sees.
- The app and a plugin running on different Python versions is a normal case and needs its own tests.

### What the spike says to change in the real design

- Events need a run id. Without one the UI had to drain stale events before each start.
- The form needs a running worker to learn its parameters. A static manifest would let the app list
  experiments and draw forms without starting anything.
- Parameter validation exists twice (host from the manifest, SDK from the code) because the host must not
  import plugin code. That is acceptable but should be one shared rule set.
- Role proxies are hard-coded per role class. Plugin-defined roles need a generic mechanism.
- A driver worker that dies is not restarted. That needs a policy: it is the process that holds the hardware.
- The host serves an experiment's instrument calls one at a time. Parallel calls were not explored.
- `Aborted` derives from `BaseException` so an author's `except Exception` cannot swallow a Stop.

### Size

About 840 lines of SDK, 650 of host core, 690 of UI (220 Python, 470 QML). About 330 lines of tests were written first, plus 190 for the UI backend.
