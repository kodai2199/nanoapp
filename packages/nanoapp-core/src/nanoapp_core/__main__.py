"""``python -m nanoapp_core``."""

import sys

from nanoapp_core.cli import main, utf8_streams

utf8_streams()
sys.exit(main())
