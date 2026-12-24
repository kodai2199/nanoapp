"""A real worker process and a test playing the app core over its pipes (shared by the worker tests)."""

import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from nanoapp_sdk.wire import Channel, decode

WAIT = 5  # seconds: far more than anything here needs


class Spy:
    """The worker's output, noting every line that is not a protocol frame."""

    def __init__(self, stream):
        self._stream = stream
        self.bad = []

    def readline(self):
        line = self._stream.readline()
        if line.strip():
            try:
                decode(line)
            except ValueError:
                self.bad.append(line)
        return line


class Core:
    """The app core, as far as a test needs it: one worker process and a Channel to it."""

    def __init__(self, folder, entry, stderr=subprocess.PIPE):
        self.folder = folder
        self.entry = entry
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "nanoapp_sdk", "worker", entry],
            cwd=folder,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=stderr,
        )
        self.notices = []
        self.cond = threading.Condition()
        self.on_call = None  # handles the worker's kind.call requests
        self.err = bytearray()
        if stderr == subprocess.PIPE:
            threading.Thread(target=self._drain, daemon=True).start()
        self.spy = Spy(self.proc.stdout)
        self.channel = Channel(
            self.spy,
            self.proc.stdin,
            on_request=self._request,
            on_notice=self._notice,
        )
        self.channel.start()
        self.pool = ThreadPoolExecutor(max_workers=4)

    def _drain(self):
        for chunk in iter(lambda: self.proc.stderr.read1(4096), b""):
            self.err += chunk

    @property
    def stderr(self):
        return self.err.decode(errors="replace")

    def _notice(self, method, params):
        with self.cond:
            self.notices.append((method, params))
            self.cond.notify_all()

    def _request(self, method, params):
        if method == "kind.call" and self.on_call is not None:
            return self.on_call(params)
        raise LookupError(method)

    # -- talking ---------------------------------------------------------------------

    def request(self, name, /, **params):
        """A request; a parameter called ``method`` is passed as it is."""
        return self.channel.request(name, timeout=WAIT, **params)

    def later(self, name, /, **params):
        """A request that may take long: the Future of its reply."""
        return self.pool.submit(self.request, name, **params)

    def notify(self, name, /, **params):
        self.channel.notify(name, **params)

    def mark(self):
        with self.cond:
            return len(self.notices)

    def wait_notice(self, method, since=0, match=None, timeout=WAIT):
        """The first notice of ``method`` (matching) at or after index ``since``."""
        end = time.monotonic() + timeout
        with self.cond:
            seen = since
            while True:
                while seen < len(self.notices):
                    name, params = self.notices[seen]
                    seen += 1
                    if name == method and (match is None or match(params)):
                        return params
                left = end - time.monotonic()
                if left <= 0:
                    raise AssertionError(f"no {method} notice within {timeout} s")
                self.cond.wait(left)

    def count(self, method, since=0):
        with self.cond:
            return sum(1 for name, _ in self.notices[since:] if name == method)

    def hello(self):
        return self.wait_notice("hello")

    def exit_code(self, timeout=WAIT):
        return self.proc.wait(timeout)

    def close_input(self):
        self.channel.close()

    def kill(self):
        self.proc.kill()
        self.proc.wait()
        self.pool.shutdown(wait=False, cancel_futures=True)
