"""Put the spike's packages and plugins on sys.path for the tests."""

import sys
from pathlib import Path

SPIKE = Path(__file__).resolve().parent.parent

for sub in ("sdk", "host", "app", "plugins/sim-smu", "plugins/transfer-curve"):
    path = str(SPIKE / sub)
    if path not in sys.path:
        sys.path.insert(0, path)
