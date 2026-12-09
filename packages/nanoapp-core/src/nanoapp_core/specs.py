"""The manifest specs the app reads, as the core hands them over.

The app imports PySide6 and the core only, so the SDK's read-only manifest model reaches it
through here: the same classes, not copies.
"""

from nanoapp_sdk.manifest import ExperimentSpec, RoleSpec

__all__ = ["ExperimentSpec", "RoleSpec"]
