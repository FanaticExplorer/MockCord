from __future__ import annotations

from dataclasses import dataclass


@dataclass
class InviteTargetUsersJob:
    """The target-users CSV processing job recorded for one invite."""

    status: int
    total_users: int
    processed_users: int
    created_at: str
    completed_at: str | None = None
    error_message: str | None = None


@dataclass
class Invite:
    """A guild invite to a channel."""

    code: str
    guild_id: int
    channel_id: int
    inviter_id: int
    created_at: str
    uses: int = 0
    max_uses: int = 0
    max_age: int = 0  # seconds; 0 = never
    temporary: bool = False
    expires_at: str | None = None
    #: ``None`` means no target-users CSV was ever applied; an empty list is a
    #: configured empty target list (distinct from never configured).
    target_users: list[int] | None = None
    target_users_job: InviteTargetUsersJob | None = None
