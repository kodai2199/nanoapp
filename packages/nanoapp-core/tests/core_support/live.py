"""What the live instruments' tests share: a rig over file source meters, hooks for time, helpers."""

from core_support.rolenames import bind_roles, role_view
from core_support.rolespec import Role, Roles, chosen, limited
import json
import os
import signal
import sys
import threading
import time
from pathlib import Path

from core_support import filemeter
from core_support.runner import alive
from nanoapp_core import instrument_files, plugins
from nanoapp_core.live import LiveInstruments

TESTS = Path(__file__).resolve().parents[1]
REPO = TESTS.parents[2]
PLUGINS = TESTS / "plugins"
FOLDERS = [REPO / "plugins", PLUGINS]
# Plugins whose drivers speak VISA: their environment needs packages an offline build cannot
# fetch, and their discovery asks the host's VISA. Tests about the core and the app leave them out.
VISA_PLUGINS = {"keithley", "hp34401a", "sr830"}
# pulses reads Feather and Parquet with pyarrow, a large wheel an offline build cannot fetch.
PYARROW_PLUGINS = {"pulses"}
ENV = {"offline": True, "python": sys.executable}
WAIT = 20.0
READ = 0.05  # the reading tick the rigs use
STEP = 0.0123  # the step delay the walks use (not the tick's READ)


def all_plugins():
    """The first-party and test plugins, but not the VISA ones: their drivers would search the
    host's VISA (these tests are about the core, whatever the host has)."""
    return [
        p
        for p in plugins.find([REPO / "plugins", PLUGINS])
        if p.name not in VISA_PLUGINS | PYARROW_PLUGINS
    ]


def processes_with(token):
    """The pids of the processes this one started that still hold `token`; None if unknown.

    Linux reads each `/proc/<pid>/environ`. macOS lists every process with its environment
    (`ps -E`) and looks for the token. Windows shows no environment to a plain Python, so
    it gives the live processes descended from this one (the token is inherited, so the
    same set, and a process whose parent already ended is still counted by the parent id
    Windows keeps for it).
    """
    if Path("/proc/self/environ").exists():
        return _proc_with(token)
    if sys.platform == "win32":
        return _descendants()
    return _ps_with(token)


def _proc_with(token):
    needle = token.encode()
    found = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit() or int(entry.name) == os.getpid():
            continue
        try:
            if needle in (entry / "environ").read_bytes():
                found.append(int(entry.name))
        except OSError:
            continue
    return found


def _ps_with(token):
    import subprocess

    try:
        ps = subprocess.Popen(
            ["ps", "-axwwE", "-o", "pid=,command="],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            errors="replace",
        )
        out, _ = ps.communicate(timeout=30)
    except OSError, subprocess.SubprocessError:
        return None
    if ps.returncode != 0:
        return None
    # `ps` itself holds the token in its environment, and so does this process
    return ps_with(out, token, {os.getpid(), ps.pid})


def ps_with(listing, token, skip=()):
    """The pids in a `ps -o pid=,command=` listing whose line holds `token`, but not `skip`."""
    found = []
    for line in listing.splitlines():
        fields = line.split(None, 1)
        if len(fields) < 2 or not fields[0].isdigit():
            continue
        if token in fields[1] and int(fields[0]) not in skip:
            found.append(int(fields[0]))
    return found


def _descendants():
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", ctypes.c_wchar * 260),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    for name in ("Process32FirstW", "Process32NextW"):
        function = getattr(kernel, name)
        function.restype = wintypes.BOOL
        function.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    snapshot = kernel.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if snapshot in (None, ctypes.c_void_p(-1).value):
        return None
    parents = {}
    try:
        entry = Entry()
        entry.dwSize = ctypes.sizeof(Entry)
        more = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            parents[entry.th32ProcessID] = entry.th32ParentProcessID
            more = kernel.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel.CloseHandle(snapshot)
    # Windows reuses process ids: an old process whose parent ended long ago still names that
    # parent's id, which may be ours now (the system's services name a session manager that
    # ended at boot). A child is made after its parent, so only a later process is ours.
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.GetProcessTimes.argtypes = [wintypes.HANDLE] + [
        ctypes.POINTER(wintypes.FILETIME)
    ] * 4
    born = {}

    def created(pid):
        if pid not in born:
            born[pid] = None
            handle = kernel.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
            if handle:
                try:
                    times = [wintypes.FILETIME() for _ in range(4)]
                    if kernel.GetProcessTimes(handle, *map(ctypes.byref, times)):
                        made = times[0]
                        born[pid] = (made.dwHighDateTime << 32) | made.dwLowDateTime
                finally:
                    kernel.CloseHandle(handle)
        return born[pid]

    mine, grew = {os.getpid()}, True
    while grew:
        grew = False
        for pid, parent in parents.items():
            if parent in mine and pid not in mine:
                child, father = created(pid), created(parent)
                if child is None or father is None or child < father:
                    continue  # not readable, or older than the id it names: not ours
                mine.add(pid)
                grew = True
    mine.discard(os.getpid())
    return sorted(pid for pid in mine if alive(pid))


def kill(pid):
    """End a process without giving it a say: SIGKILL, or TerminateProcess on Windows."""
    os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))


class Waits:
    """The instruments' pauses, under the test's hand, modelled on the real wait.

    A pause of `READ` seconds is the reading tick: "manual" waits for `tick()`, "real"
    waits for real, "none" does not wait. Any other pause is a step delay, as in real
    life: it returns True at once when the event is set, and otherwise lets the fake
    clock of the rig move on by the pause and returns False. The step delays are counted;
    while `hold_at` is a number, the step delay with that number or a later one blocks
    until `release()`.
    """

    def __init__(self, ticks="manual"):
        self.ticks = ticks
        self.rig = None  # the rig whose fake clock a step delay moves
        self.steps = 0
        self.hold_at = None
        self.cond = threading.Condition()
        self.generation = 0
        self.seen = {}
        self.released = threading.Event()
        self.stepped = threading.Condition()
        self.rounds = 0  # tick pauses begun: one more each time an agent goes round

    def tick(self):
        with self.cond:
            self.generation += 1
            self.cond.notify_all()

    def release(self):
        self.hold_at = None
        self.released.set()

    def hold(self, number):
        self.released.clear()
        self.hold_at = number

    def wait_for_steps(self, count, timeout=WAIT):
        deadline = time.monotonic() + timeout
        with self.stepped:
            while self.steps < count:
                left = deadline - time.monotonic()
                assert left > 0, f"only {self.steps} step delays, wanted {count}"
                self.stepped.wait(left)

    def wait_for_rounds(self, count, timeout=WAIT):
        """Block until `count` tick pauses were begun (an agent went round its loop)."""
        deadline = time.monotonic() + timeout
        with self.stepped:
            while self.rounds < count:
                left = deadline - time.monotonic()
                assert left > 0, f"only {self.rounds} rounds, wanted {count}"
                self.stepped.wait(left)

    def __call__(self, event, seconds):
        if seconds == READ:
            with self.stepped:
                self.rounds += 1
                self.stepped.notify_all()
        if seconds != READ:
            with self.stepped:
                self.steps += 1
                number = self.steps
                self.stepped.notify_all()
            if self.hold_at is not None and number >= self.hold_at:
                while not self.released.wait(0.01):
                    if event.is_set():
                        return True
            if event.is_set():
                return True
            if self.rig is not None:
                with self.rig.clock_lock:
                    self.rig.now += seconds
            return False
        if self.ticks == "real":
            return event.wait(seconds)
        if self.ticks == "none":
            time.sleep(0.001)
            return event.is_set()
        ident = threading.get_ident()
        with self.cond:
            while self.seen.get(ident, 0) >= self.generation:
                if event.is_set():
                    return True
                self.cond.wait(0.02)
            self.seen[ident] = self.generation
        return False


class Changes:
    """What `on_change` told: every call, with its time, and a way to wait for a state."""

    def __init__(self):
        self.calls = []
        self.cond = threading.Condition()
        self.live = None

    def __call__(self, parts):
        with self.cond:
            self.calls.append((time.monotonic(), parts))
            self.cond.notify_all()

    def wait_until(self, predicate, timeout=WAIT, what="the instruments to change"):
        """Wait until `predicate(view)` is true; the view it was true on."""
        deadline = time.monotonic() + timeout
        with self.cond:
            while True:
                view = self.live.view()
                if predicate(view):
                    return view
                left = deadline - time.monotonic()
                states = [(i.name, i.state) for i in view.instruments]
                assert left > 0, (
                    f"timed out waiting for {what}: {states} "
                    f"waiting={[r for r in view.waiting]} "
                    f"problems={view.problems} zero={view.zero} paused={view.paused}"
                )
                self.cond.wait(min(left, 0.2))


def instrument(tmp_path, name, **keys):
    """A file source meter instrument whose record lives in `tmp_path/<name>`."""
    # The product's own limits: a slow runner is not a lost instrument. A test about a lost
    # instrument sets its own short ones.
    keys = {"check_every": 0.0, "connect_timeout": 30.0, "call_timeout": 30.0, **keys}
    return instrument_files.Instrument(
        name, "file-source-meter", str(tmp_path / name), {}, {}, **keys
    )


def project(**roles):
    """The roles of a set of instruments from `role="inst:channel"` or `role=(channel, {limits})`."""
    built = {}
    for role, value in roles.items():
        channel, limits = value if isinstance(value, tuple) else (value, {})
        built[role] = Role(channel, dict(limits))
    return Roles(built)


FULL = {"max_voltage": 10.0, "max_step": 0.5, "step_delay": STEP}


class LiveInstrumentsRig:
    """A LiveInstruments over files in a temporary folder, with its hooks."""

    def __init__(
        self,
        tmp_path,
        *,
        instruments=(),
        roles=None,
        simulated=False,
        waits=None,
        plugins_=None,
        write=True,
        **kwargs,
    ):
        self.tmp_path = tmp_path
        self.instruments_path = tmp_path / "settings" / "instruments.toml"
        self.now = 0.0
        self.clock_lock = threading.Lock()
        self.waits = waits or Waits()
        self.waits.rig = self
        self.changes = Changes()
        if write and instruments:
            instrument_files.save_instruments(
                self.instruments_path, limited(instruments, roles or Roles())
            )
        options = {
            "instruments_path": self.instruments_path,
            "plugins": plugins_ if plugins_ is not None else all_plugins(),
            "simulated": simulated,
            "on_change": self.changes,
            "read_every": READ,
            "clock": lambda: self.now,
            "env": ENV,
            "wait": self.waits,
        }
        options.update(kwargs)
        self.live = LiveInstruments(**options)
        self.roles = chosen(roles) if roles is not None else {}
        self.changes.live = self.live
        self.closed = None

    def open(self):
        self.live.open()
        bind_roles(self.live, self.roles)
        return self

    def view(self):
        return self.live.view()

    def bind(self, role, channel):
        """Bind `role` to `channel` for every experiment (None leaves it unbound)."""
        roles = {**self.roles, role: channel}
        self.roles = {k: v for k, v in roles.items() if v is not None}
        bind_roles(self.live, self.roles)

    def role(self, name):
        return role_view(self.live, self.live.view(), name)

    def instrument_view(self, name):
        (found,) = [i for i in self.live.view().instruments if i.name == name]
        return found

    def wait_until(self, predicate, **kwargs):
        return self.changes.wait_until(predicate, **kwargs)

    def connected(self, *names):
        return self.wait_until(
            lambda v: all(
                i.state == "connected" for i in v.instruments if i.name in names
            ),
            what=f"{names} to connect",
        )

    def voltages(self, name):
        return filemeter.voltages(self.tmp_path / name)

    def close(self, **kwargs):
        if self.closed is None:
            self.closed = self.live.close(**kwargs)
        return self.closed


def read_lines(path):
    text = Path(path).read_text(encoding="utf-8") if Path(path).exists() else ""
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def files(rig):
    """What the instruments file holds, as bytes (None when it is not there)."""
    path = rig.instruments_path
    return path.read_bytes() if path.exists() else None


def bound(rig, role):
    """The channel `role` is bound to (None when none)."""
    text = rig.roles.get(role)
    return None if text is None else rig.live.channels.channel_key(text)


def saved_limits(rig, role):
    """The limits of `role`'s channel as the instruments file on disk holds them."""
    name, _, channel = bound(rig, role).partition(":")
    return instrument_files.load_instruments(rig.instruments_path)[name].limits_for(
        channel
    )


def volts(rig, name="m1", channel="a"):
    """The voltages one channel of the fake meter was sent, in order."""
    return [v for c, v in rig.voltages(name) if c == channel]


def instruments_on_m1(make_rig, tmp_path, roles=None, **kwargs):
    """An open instruments on one fake meter `m1`, connected; `gate` and `drain` on its two
    channels unless `roles` says otherwise."""
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")],
        roles=roles or project(gate=("m1:a", FULL), drain=("m1:b", FULL)),
        **kwargs,
    ).open()
    rig.connected("m1")
    return rig


def finished(rig, role="gate"):
    """Wait until the walk of `role` ends."""
    return rig.wait_until(
        lambda v: rig.role(role).walk is None, what=f"the walk of {role} to end"
    )


def step_limits(step=0.5, delay=0.0, top=10.0):
    return {"max_voltage": top, "max_step": step, "step_delay": delay}
