"""``python -m nanoapp_sdk``: sync, check and run, in a plugin folder."""

from __future__ import annotations


def main(argv=None, folder=None) -> int:
    """Run one command and return the exit code (0 when it did its job).

    ``sync``            rewrite the generated part of the manifest
    ``check``           change nothing; exit 1 and list what differs
    ``run [entry]``     run an experiment on simulated instruments; ``--set name=value``
                        changes a parameter (repeatable); Ctrl+C is Stop

    ``folder`` defaults to the current folder. A command that cannot do its job prints
    one plain message to the error stream, with no traceback, and returns 1.
    """
    raise NotImplementedError
