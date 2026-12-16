"""What the instruments' parts have in common: how each reaches the others."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from nanoapp_core.live.channels import Channels
    from nanoapp_core.live.connections import Connections
    from nanoapp_core.live.life import Lifecycle
    from nanoapp_core.live.loans import Loans
    from nanoapp_core.live.notify import Notifier
    from nanoapp_core.live.view import Viewing
    from nanoapp_core.live.walk import Walks
    from nanoapp_core.live.zero import Zeroing


class Part:
    """One part of the live instruments, owning its own state under the instruments' lock.

    The instruments call `wire` once, before `open`, with every other part; a part calls them as
    `self._channels`, `self._walks`, and so on.
    """

    _channels: "Channels"
    _connections: "Connections"
    _life: "Lifecycle"
    _loans: "Loans"
    _notify: "Notifier"
    _viewing: "Viewing"
    _walks: "Walks"
    _zeroing: "Zeroing"

    def wire(self, **parts: object) -> None:
        for name, part in parts.items():
            setattr(self, f"_{name}", part)
