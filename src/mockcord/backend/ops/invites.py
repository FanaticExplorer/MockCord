"""Invites."""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Sequence

from .. import errors, serializers
from ..models import Guild, Invite, InviteTargetUsersJob
from .base import BackendBase

_USER_ID_FORMAT = re.compile(r"[0-9]+")
_MAX_SNOWFLAKE = (1 << 64) - 1
_TARGET_USERS_ERRORS = "target_users_file"


def _invalid_target_users_file(messages: list[str]) -> errors.BackendError:
    return errors.invalid_form_body(
        errors={
            _TARGET_USERS_ERRORS: {
                "_errors": [{"code": "BASE_TYPE_INVALID", "message": message} for message in messages]
            }
        }
    )


def parse_target_users_csv(data: bytes) -> list[int]:
    """Parse a target-users CSV into unique positive 64-bit user IDs.

    Accepts an optional ``user_id`` header (the standardized header returned by
    Discord), ignores blank rows, and rejects non-numeric, out-of-range, or
    multi-column rows with a 400 error listing every invalid physical line.
    Duplicate IDs are ignored in first-seen order.
    """

    try:
        text = bytes(data).decode("utf-8-sig")
    except UnicodeDecodeError:
        raise _invalid_target_users_file(["File must be UTF-8 encoded CSV"]) from None
    user_ids: list[int] = []
    seen: set[int] = set()
    failures: list[str] = []
    first_row = True
    try:
        reader = csv.reader(io.StringIO(text, newline=""), strict=True)
        for row in reader:
            line = reader.line_num
            if not row or all(not cell.strip() for cell in row):
                continue
            if first_row:
                first_row = False
                if len(row) == 1 and row[0].strip().casefold() == "user_id":
                    continue
            if len(row) != 1:
                failures.append(f"Line {line}: invalid user ID format")
                continue
            raw = row[0].strip()
            if not _USER_ID_FORMAT.fullmatch(raw):
                failures.append(f"Line {line}: invalid user ID format")
                continue
            value = int(raw)
            if value < 1 or value > _MAX_SNOWFLAKE:
                failures.append(f"Line {line}: invalid user ID - must be a valid Discord snowflake")
                continue
            if value not in seen:
                seen.add(value)
                user_ids.append(value)
    except csv.Error:
        line = getattr(reader, "line_num", 1)
        raise _invalid_target_users_file([f"Line {line}: invalid CSV file"]) from None
    if failures:
        raise _invalid_target_users_file(failures)
    return user_ids


class InviteMixin(BackendBase):
    def _complete_target_users_job(self, invite: Invite, user_ids: Sequence[int]) -> None:
        """Apply validated IDs and record a synchronously completed simulation job."""
        now = self.now_iso()
        invite.target_users = list(user_ids)
        invite.target_users_job = InviteTargetUsersJob(
            status=2,
            total_users=len(user_ids),
            processed_users=len(user_ids),
            created_at=now,
            completed_at=now,
            error_message=None,
        )

    def set_vanity_url(self, guild_id: int, code: str) -> None:
        """Install a fixture-owned vanity invite without an API invite event."""
        guild = self.get_guild(guild_id)
        if not guild.channel_ids:
            raise errors.SetupError("set_vanity_url needs a channel; create one first")
        invite = Invite(
            code=code,
            guild_id=guild_id,
            channel_id=guild.channel_ids[0],
            inviter_id=self.bot_user.id,
            created_at=self.now_iso(),
        )
        guild.vanity_url_code = code
        self.invites[code] = invite

    def create_invite(
        self,
        channel_id: int,
        inviter_id: int,
        *,
        max_uses: int = 0,
        max_age: int = 86400,
        temporary: bool = False,
        target_users: Sequence[int] | None = None,
    ) -> Invite:
        channel = self.get_channel(channel_id)
        invite = Invite(
            code=f"sc{self.snowflake() % 100000000:08d}",
            guild_id=channel.guild_id,  # type: ignore[arg-type]
            channel_id=channel_id,
            inviter_id=inviter_id,
            created_at=self.now_iso(),
            max_uses=max_uses,
            max_age=max_age,
            temporary=temporary,
            expires_at=self.iso_after(max_age) if max_age else None,
        )
        if target_users is not None:
            self._complete_target_users_job(invite, target_users)
        self.invites[invite.code] = invite
        self.emit("INVITE_CREATE", serializers.invite_payload(self, invite, with_inviter=True))
        return invite

    def update_invite_target_users(self, code: str, user_ids: Sequence[int]) -> Invite:
        invite = self.get_invite(code)
        if invite.target_users_job is not None and invite.target_users_job.status == 1:
            raise errors.invite_target_users_processing()
        self._complete_target_users_job(invite, user_ids)
        return invite

    def get_invite(self, code: str) -> Invite:
        invite = self.invites.get(code)
        if invite is None:
            raise errors.unknown_invite()
        return invite

    def delete_invite(self, code: str) -> Invite:
        invite = self.get_invite(code)
        del self.invites[code]
        self.emit(
            "INVITE_DELETE",
            {
                "code": code,
                "channel_id": str(invite.channel_id),
                "guild_id": str(invite.guild_id),
            },
        )
        return invite

    def ensure_widget_invite(self, guild: Guild) -> Invite | None:
        """Return the widget's persistent instant invite, generating one when needed.

        The documented GET widget route fires INVITE_CREATE when an invite
        channel is defined and a new invite is generated. The widget reuses its
        existing invite until the channel changes or the invite disappears.
        """
        if guild.widget_channel_id is None:
            return None
        channel = self.channels.get(guild.widget_channel_id)
        if channel is None or channel.guild_id != guild.id:
            return None
        code = guild.widget_invite_code
        invite = self.invites.get(code) if code is not None else None
        if (
            invite is not None
            and invite.guild_id == guild.id
            and invite.channel_id == guild.widget_channel_id
        ):
            return invite
        invite = self.create_invite(
            guild.widget_channel_id,
            guild.owner_id,
            max_age=0,
            max_uses=0,
            temporary=False,
        )
        guild.widget_invite_code = invite.code
        return invite
