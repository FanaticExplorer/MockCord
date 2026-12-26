"""Explicit member presence fixtures shared by the gateway and public widget."""

from __future__ import annotations

from .. import errors, serializers
from ..models import PRESENCE_STATUSES, Presence, outward_presence_status
from .base import BackendBase


def _ids(values: list[int]) -> str:
    return ", ".join(str(value) for value in sorted(values))


class PresenceMixin(BackendBase):
    def _presence_status(self, status: str | None, *, allow_unknown: bool) -> None:
        if allow_unknown and status is None:
            return
        if status not in PRESENCE_STATUSES:
            allowed = ", ".join(sorted(PRESENCE_STATUSES))
            suffix = "None or " if allow_unknown else ""
            raise errors.SetupError(f"Presence status must be {suffix}one of: {allowed}")

    def seed_presence(self, guild_id: int, user_id: int, status: str | None) -> Presence:
        """Install an explicit per-member presence fixture without gateway events."""
        guild = self.get_guild(guild_id)
        if user_id not in guild.members:
            raise errors.SetupError("Presence can only be seeded for a member of this guild")
        self._presence_status(status, allow_unknown=True)
        presence = Presence(user_id=user_id, status=status)
        guild.presences[user_id] = presence
        return presence

    def set_presence_status(self, guild_id: int, user_id: int, status: str) -> Presence:
        """Change a live member status and announce only observable changes."""
        guild = self.get_guild(guild_id)
        if user_id not in guild.members:
            raise errors.SetupError("Presence can only be changed for a member of this guild")
        self._presence_status(status, allow_unknown=False)
        previous = guild.presences.get(user_id)
        before = outward_presence_status(previous.status) if previous is not None else None
        presence = Presence(user_id=user_id, status=status)
        guild.presences[user_id] = presence
        after = outward_presence_status(status)
        if before != after:
            self.emit("PRESENCE_UPDATE", serializers.presence_payload(guild, user_id, status))
        return presence

    def complete_presence_statuses(self, guild_id: int) -> dict[int, str]:
        """Return every member's seeded status, refusing to invent unknown presence."""
        guild = self.get_guild(guild_id)
        statuses: dict[int, str] = {}
        missing: list[int] = []
        unknown: list[int] = []
        for user_id in guild.members:
            presence = guild.presences.get(user_id)
            if presence is None:
                missing.append(user_id)
            elif presence.status is None:
                unknown.append(user_id)
            else:
                statuses[user_id] = presence.status
        if missing or unknown:
            details = []
            if missing:
                details.append(f"no presence fixture for member id(s) {_ids(missing)}")
            if unknown:
                details.append(f"presence explicitly unknown for member id(s) {_ids(unknown)}")
            raise errors.SetupError(
                "Guild widget refuses to fabricate presence: "
                + "; ".join(details)
                + ". Seed every member with guild.seed_presence(member, status=...)."
            )
        return statuses
