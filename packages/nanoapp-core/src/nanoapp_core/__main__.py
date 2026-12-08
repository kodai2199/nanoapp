"""``python -m nanoapp_core``."""

import sys

from nanoapp_core.cli import main

# Names carry any character (a run folder is named "Mean current · 2 runs"), and a
# pipe on Windows takes the ANSI code page: say UTF-8, never lose or break a name.
for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")

sys.exit(main())
