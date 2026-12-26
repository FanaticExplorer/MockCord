from __future__ import annotations

from dataclasses import dataclass


@dataclass
class SoundboardSound:
    id: int
    name: str
    volume: float = 1.0
    emoji_id: int | None = None
    emoji_name: str | None = None
    guild_id: int | None = None
    user_id: int | None = None
    available: bool = True
