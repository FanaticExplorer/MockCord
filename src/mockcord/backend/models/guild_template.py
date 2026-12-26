from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class GuildTemplate:
    code: str
    guild_id: int
    name: str
    description: str | None
    creator_id: int
    created_at: str
    updated_at: str
    snapshot: dict[str, Any] = field(default_factory=dict)
    usage_count: int = 0
