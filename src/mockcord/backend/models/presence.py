from __future__ import annotations

from dataclasses import dataclass

PRESENCE_STATUSES = frozenset({"online", "idle", "dnd", "offline", "invisible"})
ONLINE_PRESENCE_STATUSES = frozenset({"online", "idle", "dnd"})


def outward_presence_status(status: str | None) -> str | None:
    """Map a fixture status onto the gateway status clients can observe."""
    if status is None:
        return None
    return "offline" if status == "invisible" else status


@dataclass
class Presence:
    """An explicit fixture-owned presence status for one guild member.

    ``status=None`` records presence as explicitly unknown. A member with no
    Presence record is also unknown; neither is coerced to offline.
    """

    user_id: int
    status: str | None
