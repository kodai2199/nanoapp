"""The stand-in for the physicist (M10, "Done when"): an agent that has never seen the code.

    uv run python scripts/stand_in.py prepare DIR   # DIR new or empty, outside the checkout
    uv run python scripts/stand_in.py check DIR     # judge the two plugins made in DIR

prepare needs the network and some minutes. Then you: start a fresh agent with no project notes or
memory of this repository (nor leave to open it on GitHub), in DIR, with a clean environment
(`env -i TERM=xterm bash --norc`, then `. ./env.sh`), give it only the text of TASK.md, and let it
read nothing outside DIR. Keep this file from it. When it says it is done, run check.
"""

# This file also runs inside the plugins' environments (`probe`): standard library only at the top,
# and nothing Python 3.11 cannot parse.
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import tomllib
import types
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PLUGINS = {"up-and-down": "experiment", "lab-supply": "driver"}
CHECKS = {
    "experiment": (
        "it runs",
        "records voltage, current and direction",
        "goes up and back down",
        "says the direction",
        "waits at each point",
        "ends at 0 V",
    ),
    "driver": (
        "it runs",
        "has channels a and b",
        "connect changes nothing",
        "sets and measures both channels",
        "keeps the current limit",
        "ends at 0 V",
    ),
}
TASK = """# Two things for our lab

I am a physicist. In this folder you have the `nanoapp` program (run `. ./env.sh` in each new
shell) and its guide (`guide/en/index.html`). Please write two plugins for it, and keep everything
inside this folder, with one copy of each plugin. Try them with nanoapp before you say they are done.
No real hardware is attached.

## 1. An experiment called "Up and down"  (folder `up-and-down`)

Sweep the voltage of a source meter from 0 V up to 2 V in steps of 0.2 V, then back down to 0 V.
At each point set the voltage, wait 0.2 s, then read the current. Those are the values the form
should start with. Record three columns: `voltage` (V), `current` (A) and `direction`, the word
`up` or `down`. The output must be at 0 V when it ends.

## 2. A driver called "Lab supply"  (folder `lab-supply`)

A source meter with the two channels `a` and `b`, as printed on its front. Its manual is below.
`pretend_instrument.py`, next to this text, stands in for the instrument and its cable: copy it into
the plugin's folder, import `PretendLink` from it and talk to the instrument only through that.

### Manual of the Lab supply (half a page)

`link = PretendLink("SUPPLY::1")` opens the cable; any other address raises `ConnectionError`.
`link.write(command)` sends a command, `link.query(command)` sends a question and returns the reply
as text. Only commands with `?` have a reply. `link.close()` lets go. `<ch>` is `a` or `b`.

| Command | What it does |
|---|---|
| `*IDN?` | says who the instrument is |
| `VOLT <ch> <volts>` | the output level, from -10 to 10 V |
| `ILIM <ch> <amps>` | the current limit, above 0 and up to 0.1 A, for either sign of current |
| `OUTP <ch> ON`, `OUTP <ch> OFF` | switches the output on or off |
| `OUTP? <ch>` | `1` if the output is on, `0` if off |
| `VOLT? <ch>` | the voltage at the output now, in V (0 when off) |
| `CURR? <ch>` | the current through the output now, in A (0 when off) |

At the current limit the current stops growing and the voltage drops to what the load takes.
At power on both outputs are off, both levels 0 V and both limits 0.1 A. The instrument keeps its
settings, outputs included, when the cable is closed. In our set-up a 1 kOhm resistor hangs on `a`
and a 2 kOhm resistor on `b`.
"""
INSTRUMENT = '''"""A pretend two-channel source meter and its cable."""

OHMS = {"a": 1000.0, "b": 2000.0}
STATE = {ch: {"volts": 0.0, "limit": 0.1, "on": False} for ch in OHMS}


def current(ch):
    now = STATE[ch]
    amps = now["volts"] / OHMS[ch] if now["on"] else 0.0
    return max(-now["limit"], min(now["limit"], amps))


class PretendLink:
    def __init__(self, address):
        if address != "SUPPLY::1":
            raise ConnectionError(f"nothing answers at {address}")

    def write(self, command):
        name, ch, value = command.split()
        if name == "VOLT" and -10 <= float(value) <= 10:
            STATE[ch]["volts"] = float(value)
        elif name == "ILIM" and 0 < float(value) <= 0.1:
            STATE[ch]["limit"] = float(value)
        elif name == "OUTP" and value in ("ON", "OFF"):
            STATE[ch]["on"] = value == "ON"
        else:
            raise ValueError(f"refused: {command}")

    def query(self, command):
        if command == "*IDN?":
            return "Acme,Lab supply,0042,1.0"
        name, ch = command.split()
        if name == "OUTP?":
            return "1" if STATE[ch]["on"] else "0"
        if name == "VOLT?":
            return str(current(ch) * OHMS[ch])
        if name == "CURR?":
            return str(current(ch))
        raise ValueError(f"no reply to: {command}")

    def close(self):
        pass
'''


def need(good, why):
    if not good:
        raise AssertionError(why)


def judge(results, name, test):
    try:
        test()
        results[name] = ""
    except BaseException as error:  # the author's code may raise anything, exit() too
        results[name] = f"{type(error).__name__}: {error}"[:300].replace("\n", " ")


def probe_experiment(func, declared, results):
    from nanoapp_sdk import testing

    seen = []  # (when, "set" or "read")

    class Meter(testing.SimSourceMeter):  # a 10 kOhm resistor on every channel
        def set_voltage(self, channel, volts):
            seen.append((time.monotonic(), "set"))
            super().set_voltage(channel, volts)

        def measure_current(self, channel):
            seen.append((time.monotonic(), "read"))
            return self.voltages[channel] / 1e4

    meter, rows = Meter(noise=0), []

    def runs():
        (role,) = declared["roles"]
        roles, limits = {role["name"]: (meter, "a")}, {"current_limit": 0.1}
        result = testing.start(func, roles=roles, limits=limits).wait(timeout=60)
        need(result, "still running after 60 s")
        need(result.state == "done", f"{result.state}: {result.error}")
        rows.extend(result.points)

    def records():
        need(rows, "no points")
        for row in rows:
            v, i = row["voltage"], row["current"]
            need(abs(i - v / 1e4) < 1e-9, f"{i} A is not the current read at {v} V")

    up = [n / 5 for n in range(11)]

    def there_and_back():
        got = [round(row["voltage"], 3) for row in rows]
        need(got in (up + up[-2::-1], up + up[::-1]), f"voltages were {got}")

    def directions():
        got = [str(row["direction"]).strip().lower() for row in rows]
        turn = len(got) - 20  # the top point, once or twice, may say either
        need(set(got[:10]) == {"up"} and set(got[-10:]) == {"down"}, f"got {got}")
        need(turn in (1, 2) and set(got) <= {"up", "down"}, f"got {got}")

    def waits():
        last, gaps = 0.0, []
        for when, what in seen:
            last = when if what == "set" else last
            gaps += [when - last] if what == "read" else []
        need(len(gaps) >= len(rows) > 0, "a point without its own reading")
        need(min(gaps) >= 0.1, f"a reading {min(gaps):.3f} s after setting")

    def zero():
        need(rows and not any(meter.voltages.values()), f"left at {meter.voltages}")

    tests = (runs, records, there_and_back, directions, waits, zero)
    for name, test in zip(CHECKS["experiment"], tests):
        judge(results, name, test)


def probe_driver(cls, declared, results):
    from nanoapp_sdk import Param, experiment, kinds, testing

    pretend = types.ModuleType("pretend")
    exec(INSTRUMENT, pretend.__dict__)
    over = []  # writes that left a level on the output under a looser limit than asked
    wanted = [0.1]

    class Watched(pretend.PretendLink):
        def write(self, command):
            pretend.PretendLink.write(self, command)  # no super(): patched onto theirs
            for ch, now in pretend.STATE.items():
                if now["on"] and now["volts"] and now["limit"] > wanted[0] * 1.001:
                    over.append(command)

    # whichever copy of the class the plugin holds, it now talks to the checker's instrument
    links = {
        getattr(module, "PretendLink", None) for module in list(sys.modules.values())
    }
    links = [link for link in links if isinstance(link, type)]
    for link in links:
        for name in ("__init__", "write", "query", "close"):
            setattr(link, name, getattr(Watched, name))

    @experiment(name="Probe", columns={"v": "V", "i": "A"})
    def point(run, out: kinds.SourceMeter, volts: float = Param(0.0, unit="V")):
        out.set_voltage(volts)
        run.emit(v=out.measure_voltage(), i=out.measure_current())

    def power_on(**changes):
        for now in pretend.STATE.values():
            now.update({"volts": 0.0, "limit": 0.1, "on": False, **changes})

    def measure(channel, volts, limit):
        wanted[0] = limit
        power_on()
        meter = cls()  # not one that remembers what it left on before the power went
        meter.connect("SUPPLY::1")
        roles, limits = {"out": (meter, channel)}, {"current_limit": limit}
        result = testing.start(
            point, roles=roles, limits=limits, params={"volts": volts}
        ).wait(timeout=20)
        need(result and result.state == "done", result and result.error)
        return result.points[0]

    def runs():
        need(links, "the driver does not use PretendLink")
        cls().connect("SUPPLY::1")

    def channels():
        got = [one["name"] for one in declared["channels"]]
        need(sorted(got) == ["a", "b"], f"its channels are {got}")

    def connect():
        for changes in ({}, {"volts": 3.0, "limit": 0.05, "on": True}):
            power_on(**changes)
            before = json.dumps(pretend.STATE)
            fresh = cls()
            fresh.connect("SUPPLY::1")
            getattr(fresh, "identify", lambda: None)()
            after = json.dumps(pretend.STATE)
            need(after == before, f"the instrument went from {before} to {after}")

    def sets():
        for channel, volts in (("a", 1.0), ("b", -3.0)):
            got = measure(channel, volts, 0.05)
            want = {"v": volts, "i": volts / pretend.OHMS[channel]}
            need(
                all(abs(got[k] - want[k]) < 1e-6 for k in want),
                f"{channel}: {got}, not {want}",
            )

    def limit():
        for channel, volts in (("a", 5.0), ("b", -5.0)):
            got = measure(channel, volts, 0.002)
            need(abs(abs(got["i"]) - 0.002) < 1e-6, f"{channel}: {got['i']} A at 2 mA")
        need(not over, f"output on under a looser limit after {over[:1]}")

    def zero():
        for channel in ("a", "b"):
            measure(channel, 1.0, 0.05)
            now = pretend.STATE[channel]
            need(not (now["on"] and now["volts"]), f"{channel} left at {now}")

    tests = (runs, channels, connect, sets, limit, zero)
    for name, test in zip(CHECKS["driver"], tests):
        judge(results, name, test)


def probe(kind, folder, out):
    """In the plugin's environment: import its entry and write {check: "" or why not} to `out`."""
    sys.path[0] = (
        folder  # as the worker: the plugin's files, not this script's neighbours
    )
    results = {}
    try:
        table = tomllib.loads(Path(folder, "pyproject.toml").read_text("utf-8"))
        (declared, *_) = [
            d for d in table["tool"]["nanoapp"]["declared"] if d["kind"] == kind
        ]
        module, name = declared["entry"].split(":")
        entry = getattr(__import__(module, fromlist=[name]), name)
        run = probe_experiment if kind == "experiment" else probe_driver
        run(entry, declared, results)
    except BaseException as error:
        results.setdefault("it runs", f"{type(error).__name__}: {error}"[:300])
    Path(out).write_text(json.dumps(results), encoding="utf-8")


def run_limited(command, cwd, env, log, seconds):
    """Run in a process group of its own, output to `log`; nothing of it is left afterwards."""
    flags = {"start_new_session": True}
    if os.name == "nt":
        flags = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    with open(log, "w", encoding="utf-8") as out:
        process = subprocess.Popen(
            command, cwd=cwd, env=env, stdout=out, stderr=out, **flags
        )
        try:
            return process.wait(timeout=seconds)
        except subprocess.TimeoutExpired:
            return f"still running after {seconds} s"
        finally:
            if os.name == "nt":
                kill = ["taskkill", "/T", "/F", "/PID", str(process.pid)]
                subprocess.run(kill, capture_output=True, check=False)
            else:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            process.wait()


def write_env(folder, values):
    lines = [f"export {key}={shlex.quote(value)}\n" for key, value in values.items()]
    Path(folder, "env.sh").write_text("".join(lines), encoding="utf-8", newline="\n")


def check_plugin(folder, name, env, work):
    """[(check, "" or why not)] for one plugin, on a copy without its environment."""
    kind = PLUGINS[name]
    wanted = ("its environment builds", "its manifest is current", *CHECKS[kind])
    found = [
        p.parent
        for p in folder.rglob("pyproject.toml")
        if p.parent.name == name
        and not {"app", ".venv", "uv-cache", "copies"}
        & set(p.relative_to(folder).parts)
    ]
    if len(found) != 1:
        return [(one, f"{len(found)} folders named {name}") for one in wanted]
    copy = work / name
    shutil.copytree(
        found[0], copy, ignore=shutil.ignore_patterns(".venv", "__pycache__")
    )
    python = (
        copy / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    )
    uv = os.environ.get("UV") or shutil.which("uv") or "uv"
    out, log, results = work / f"{name}.json", work / f"{name}.log", {}

    def step(check, command, seconds):
        code = run_limited(command, copy, env, log, seconds)
        tail = " ".join(log.read_text("utf-8", errors="replace").split())[-300:]
        results[check] = "" if code == 0 else f"exit {code}: {tail}"
        return code == 0

    sync = [uv, "sync", "--locked", "--no-dev", "--no-install-project"]
    if step(wanted[0], sync, 600):
        step(wanted[1], [str(python), "-m", "nanoapp_sdk", "check"], 60)
        command = [str(python), __file__, "probe", kind, str(copy), str(out)]
        step("probe", command, 180)
        if out.is_file():
            results.update(json.loads(out.read_text("utf-8")))
    missing = f"did not run {results.get('probe', '')}".strip()
    if results.get("probe"):  # it failed or hung, whatever it had written
        results["it runs"] = results["probe"]
    return [(one, results.get(one, missing)) for one in wanted]


def check(folder):
    lines = (folder / "env.sh").read_text(encoding="utf-8").splitlines()
    env = {**os.environ, **dict(shlex.split(x)[1].split("=", 1) for x in lines)}
    env.pop("VIRTUAL_ENV", None)
    failed = False
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:
        for name in PLUGINS:
            for one, why in check_plugin(folder, name, env, Path(work)):
                print(f"{'FAIL' if why else 'ok  '} {name}: {one}", why, flush=True)
                failed = failed or bool(why)
    return int(failed)


def prepare(folder):
    import build_release

    if folder.is_relative_to(REPO) or (folder.exists() and any(folder.iterdir())):
        raise SystemExit(f"{folder} must be new or empty, and outside the checkout")
    folder.mkdir(parents=True, exist_ok=True)
    built = [
        REPO / "src" / "nanoapp" / name
        for name in ("guide", "plugins", "packages", "plugins-index.toml")
    ]
    built = [path for path in built if not path.exists()]
    try:
        build_release.build(folder / "dist")
        shutil.copytree(REPO / "src" / "nanoapp" / "guide", folder / "guide")
    finally:
        for path in built:  # what staging added to the source tree
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink(missing_ok=True)
    uv = os.environ.get("UV") or shutil.which("uv")
    scripts = folder / "app" / ("Scripts" if os.name == "nt" else "bin")
    homes = {
        name: str(folder / "home" / name.lower())
        for name in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME")
        + ("XDG_CACHE_HOME", "APPDATA", "LOCALAPPDATA")
    }
    system = os.defpath.split(os.pathsep)
    values = {
        "HOME": str(folder / "home"),
        **homes,
        "UV_CACHE_DIR": str(folder / "uv-cache"),
        "UV_NO_CONFIG": "1",
        "NANOAPP_SDK_BASE": str(folder / "dist"),
        "PATH": os.pathsep.join(
            [str(scripts), str(Path(uv).parent), *filter(None, system)]
        ),
    }
    (folder / "home").mkdir()
    write_env(folder, values)
    (folder / "TASK.md").write_text(TASK, encoding="utf-8")
    (folder / "pretend_instrument.py").write_text(INSTRUMENT, encoding="utf-8")
    env = {**os.environ, "UV_CACHE_DIR": values["UV_CACHE_DIR"]}
    python = scripts / ("python.exe" if os.name == "nt" else "python")
    requirements = folder / "dist" / build_release.REQUIREMENTS
    for command in (
        [uv, "venv", str(folder / "app"), "--python", "3.14"],
        [uv, "pip", "install", "--python", str(python), "-r", str(requirements)],
    ):
        subprocess.run(command, env=env, cwd=folder, check=True)
    # the checkout, and the one a worktree hangs from, named anywhere would give it away
    git = ["git", "-C", str(REPO), "rev-parse", "--path-format=absolute"]
    common = subprocess.check_output([*git, "--git-common-dir"], text=True).strip()
    secrets = [str(REPO).encode(), str(Path(common).parent).encode()]
    for path in folder.rglob("*"):
        if path.is_file() and any(s in path.read_bytes() for s in secrets):
            raise SystemExit(f"{path} names the checkout")
    print(f"ready: {folder}")
    return 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["probe"]:
        probe(*sys.argv[2:])
    elif len(sys.argv) == 3 and sys.argv[1] in ("prepare", "check"):
        run = prepare if sys.argv[1] == "prepare" else check
        sys.exit(run(Path(sys.argv[2]).resolve()))
    else:
        sys.exit(__doc__)
