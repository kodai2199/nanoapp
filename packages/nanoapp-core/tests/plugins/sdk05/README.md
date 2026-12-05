This plugin is built with SDK 0.5, the one before kinds became data (M6.4): `vendor/nanoapp-sdk` is a
copy of that SDK as it was at commit 5d737ce, and `pyproject.toml`'s manifest is format 1, written by that
copy's `sync`. The core's tests load and run it to show an old plugin keeps working (R13).
Never re-sync it with the new SDK, and never update `vendor/`: that would turn it into a plugin that
proves nothing.
