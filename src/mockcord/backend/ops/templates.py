"""Guild templates and their frozen source-guild snapshots."""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from typing import Any

from .. import errors
from ..models import Channel, Guild, GuildTemplate, Role
from .base import BackendBase

_CODE_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"


def _encode_template_code(value: int) -> str:
    chars: list[str] = []
    while value:
        value, remainder = divmod(value, len(_CODE_ALPHABET))
        chars.append(_CODE_ALPHABET[remainder])
    return "".join(reversed(chars)) or "A"


class TemplateMixin(BackendBase):
    def _new_template_code(self) -> str:
        while True:
            code = _encode_template_code(self.snowflake())
            if code not in self.guild_templates:
                return code

    def _role_snapshot(self, role: Role, placeholder_id: int) -> dict[str, Any]:
        return {
            "id": placeholder_id,
            "name": role.name,
            "permissions": str(role.permissions),
            "color": role.color,
            # The live API currently returns null here; Pycord's Role parser
            # requires a colors object, so emit the normal role-colors shape.
            "colors": {
                "primary_color": role.color,
                "secondary_color": None,
                "tertiary_color": None,
            },
            "hoist": role.hoist,
            "mentionable": role.mentionable,
            "icon": None,
            "unicode_emoji": None,
        }

    def _tags_snapshot(self, channel: Channel) -> list[dict[str, Any]]:
        tags: list[dict[str, Any]] = []
        for index, tag in enumerate(channel.available_tags, start=1):
            tags.append(
                {
                    "id": index,
                    "name": tag.get("name"),
                    "moderated": bool(tag.get("moderated", False)),
                    # Custom emojis are not part of the guild snapshot, so only
                    # a unicode emoji name can be represented faithfully.
                    "emoji_id": None,
                    "emoji_name": tag.get("emoji_name"),
                }
            )
        return tags

    def _channel_snapshot(
        self,
        channel: Channel,
        placeholder_id: int,
        channel_placeholders: Mapping[int, int],
        role_placeholders: Mapping[int, int],
    ) -> dict[str, Any]:
        parent_id = channel.parent_id
        overwrites = [
            {
                "id": role_placeholders[overwrite.target_id],
                "type": int(overwrite.type),
                "allow": str(overwrite.allow),
                "deny": str(overwrite.deny),
            }
            for overwrite in channel.overwrites
            if int(overwrite.type) == 0 and overwrite.target_id in role_placeholders
        ]
        return {
            "id": placeholder_id,
            "type": int(channel.type),
            "name": channel.name,
            "position": channel.position,
            "topic": channel.topic,
            "bitrate": channel.bitrate,
            "user_limit": channel.user_limit,
            "nsfw": False,
            "rate_limit_per_user": channel.rate_limit_per_user,
            "parent_id": channel_placeholders.get(parent_id) if parent_id is not None else None,
            "default_auto_archive_duration": None,
            "permission_overwrites": overwrites,
            "available_tags": self._tags_snapshot(channel),
            "default_reaction_emoji": deepcopy(channel.default_reaction_emoji),
        }

    def build_guild_template_snapshot(self, guild_id: int) -> dict[str, Any]:
        guild: Guild = self.get_guild(guild_id)
        everyone = guild.roles.get(guild.id)
        roles = [role for role in guild.roles.values() if not role.managed]
        roles.sort(key=lambda role: (role.id == guild.id, role.position, role.id))

        role_placeholders: dict[int, int] = {}
        role_payloads: list[dict[str, Any]] = []
        next_role_id = 1
        if everyone is not None and not everyone.managed:
            role_placeholders[everyone.id] = 0
            role_payloads.append(self._role_snapshot(everyone, 0))
        for role in roles:
            if role.id == guild.id:
                continue
            role_placeholders[role.id] = next_role_id
            role_payloads.append(self._role_snapshot(role, next_role_id))
            next_role_id += 1

        channels = [
            self.channels[channel_id]
            for channel_id in guild.channel_ids
            if channel_id in self.channels and not self.channels[channel_id].is_thread
        ]
        channel_placeholders = {channel.id: index for index, channel in enumerate(channels, start=1)}

        def placeholder_for(channel_id: int | None) -> int | None:
            if channel_id is None:
                return None
            return channel_placeholders.get(channel_id)

        return {
            "name": guild.name,
            "description": guild.description,
            "verification_level": guild.verification_level,
            "default_message_notifications": guild.default_message_notifications,
            "explicit_content_filter": guild.explicit_content_filter,
            "preferred_locale": guild.preferred_locale,
            "afk_channel_id": placeholder_for(guild.afk_channel_id),
            "afk_timeout": guild.afk_timeout,
            "system_channel_id": placeholder_for(guild.system_channel_id),
            "system_channel_flags": 0,
            "icon_hash": None,
            "roles": role_payloads,
            "channels": [
                self._channel_snapshot(
                    channel, channel_placeholders[channel.id], channel_placeholders, role_placeholders
                )
                for channel in channels
            ],
        }

    def get_guild_template(self, code: str) -> GuildTemplate:
        template = self.guild_templates.get(code)
        if template is None:
            raise errors.unknown_guild_template()
        return template

    def list_guild_templates(self, guild_id: int) -> list[GuildTemplate]:
        self.get_guild(guild_id)
        return [template for template in self.guild_templates.values() if template.guild_id == guild_id]

    def _get_guild_template(self, guild_id: int, code: str) -> GuildTemplate:
        template = self.get_guild_template(code)
        if template.guild_id != guild_id:
            raise errors.unknown_guild_template()
        return template

    def create_guild_template(
        self,
        guild_id: int,
        *,
        name: str,
        description: str | None,
        creator_id: int,
    ) -> GuildTemplate:
        guild = self.get_guild(guild_id)
        if any(template.guild_id == guild_id for template in self.guild_templates.values()):
            raise errors.guild_already_has_template()
        if creator_id not in self.users:
            raise errors.SetupError("template creator must exist")
        now = self.now_iso()
        template = GuildTemplate(
            code=self._new_template_code(),
            guild_id=guild_id,
            name=name,
            description=description,
            creator_id=creator_id,
            created_at=now,
            updated_at=now,
            snapshot=self.build_guild_template_snapshot(guild.id),
        )
        self.guild_templates[template.code] = template
        return template

    def sync_guild_template(self, guild_id: int, code: str) -> GuildTemplate:
        self.get_guild(guild_id)
        template = self._get_guild_template(guild_id, code)
        template.snapshot = self.build_guild_template_snapshot(guild_id)
        template.updated_at = self.now_iso()
        return template

    def edit_guild_template(self, guild_id: int, code: str, changes: Mapping[str, Any]) -> GuildTemplate:
        template = self._get_guild_template(guild_id, code)
        if changes.keys() - {"name", "description"}:
            raise errors.invalid_form_body("Unknown guild template field")
        for attr, value in changes.items():
            setattr(template, attr, value)
        return template

    def delete_guild_template(self, guild_id: int, code: str) -> GuildTemplate:
        template = self._get_guild_template(guild_id, code)
        del self.guild_templates[code]
        return template

    def guild_template_is_dirty(self, template: GuildTemplate) -> bool:
        return template.snapshot != self.build_guild_template_snapshot(template.guild_id)

    def remove_guild_templates(self, guild_id: int) -> None:
        for code, template in list(self.guild_templates.items()):
            if template.guild_id == guild_id:
                del self.guild_templates[code]
