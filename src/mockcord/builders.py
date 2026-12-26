"""Omnipotent world builders: handles for arranging the virtual Discord.

Builders construct state directly on the backend — the *test* is omnipotent;
only the bot and simulated users are permission-checked. Queries return real
Pycord model objects from the bot's own cache wherever possible, which
doubles as a continuous check that gateway dispatch populated the cache.
"""

from __future__ import annotations

import inspect
from collections.abc import Sequence
from functools import wraps
from typing import TYPE_CHECKING, Any

import discord

from ._sdk_internals import resource_belongs_to_states
from .backend import serializers
from .backend.errors import SetupError
from .backend.models import (
    AuditLogEntry,
    Channel,
    Guild,
    GuildEmoji,
    Integration,
    IntegrationApplication,
    Invite,
    Overwrite,
    Presence,
    Role,
    ScheduledEvent,
    SoundboardSound,
    Sticker,
    User,
    VoiceState,
    Webhook,
)
from .enums import ChannelType, InteractionType, MessageType, OverwriteType
from .results import ResponseMessage, to_discord_message

if TYPE_CHECKING:
    from .actors import MemberActor
    from .env import Env


class UserHandle:
    """A virtual human user (independent of any guild)."""

    def __init__(self, env: Env, user: User) -> None:
        self._env = env
        self._user = user

    @property
    def id(self) -> int:
        return self._user.id

    @property
    def name(self) -> str:
        return self._user.name

    @property
    def bot(self) -> bool:
        """Whether this user is a bot/application account."""
        return self._user.bot

    @property
    def system(self) -> bool:
        """Whether this user is an official Discord system account."""
        return self._user.system

    @property
    def global_name(self) -> str | None:
        """The user's display name, if distinct from the username."""
        return self._user.global_name

    @property
    def discriminator(self) -> str:
        """The legacy four-digit tag (``"0"`` for migrated accounts)."""
        return self._user.discriminator

    @property
    def avatar(self) -> str | None:
        """The avatar image hash; ``None`` falls back to a default avatar."""
        return self._user.avatar

    @property
    def mention(self) -> str:
        return f"<@{self.id}>"

    @property
    def dm_channel(self) -> ChannelHandle:
        """The user's DM channel with the bot."""
        return ChannelHandle(self._env, None, self._env.backend.get_dm_channel(self.id))

    async def send_dm(self, content: str = "", **kwargs: Any) -> discord.Message:
        """DM the bot as this user."""
        channel = self._env.backend.get_dm_channel(self.id)
        message = self._env.backend.create_message(channel.id, self.id, content, **kwargs)
        await self._env._settle_internal(dispatch="USER.send_dm")
        return to_discord_message(self._env, message)

    async def send_as_bot(
        self,
        channel: ChannelHandle,
        content: str = "",
        *,
        embed: discord.Embed | None = None,
        embeds: Sequence[discord.Embed] = (),
        attachments: Sequence[tuple[str, bytes]] = (),
        interaction_user: UserHandle | MemberActor | None = None,
        interaction_name: str | None = None,
    ) -> discord.Message:
        """Seed a message from an external bot member, optionally as an interaction response.

        This fixture bypasses the bot member's send permissions and thread-state
        checks. Use the member actor's send method for permission-checked actions.
        """
        if not isinstance(channel, ChannelHandle):
            raise SetupError("channel must be a ChannelHandle")
        _require_handle(self._env, channel)
        if not self.bot or channel.guild is None or self.id not in channel.guild.member_ids():
            raise SetupError("The author must be a bot member of the channel's guild")
        return await _send_external_message(
            self._env,
            channel.id,
            self.id,
            content,
            embed=embed,
            embeds=embeds,
            attachments=attachments,
            interaction_user=interaction_user,
            interaction_name=interaction_name,
            dispatch="BOT.send_as_bot",
        )

    def available_commands(self) -> tuple[str, ...]:
        """List accepted slash invocations once; guild-shadowed names are DM-global only."""
        from .interactions import command_leaves

        commands = self._env.backend.visible_commands(user_id=self.id, channel_id=self.dm_channel.id)
        return tuple(
            dict.fromkeys(" ".join(path) for command in commands for path, _leaf in command_leaves(command))
        )

    async def slash(self, name: str, /, **options: Any) -> Any:
        """Invoke a global slash command visible in this user's bot DM."""
        from .actors import _check_user_dm_channel, _slash

        channel = self.dm_channel
        _check_user_dm_channel(self, channel.id)
        return await _slash(self, channel, name, options)

    async def autocomplete(
        self, name: str, option: str, value: str, /, **filled: Any
    ) -> list[dict[str, Any]]:
        """Type into an autocomplete option in this user's bot DM."""
        from .actors import _autocomplete, _check_user_dm_channel

        channel = self.dm_channel
        _check_user_dm_channel(self, channel.id)
        return await _autocomplete(self, channel, name, option, value, filled)

    async def edit(self, message: Any, content: str) -> None:
        from .actors import _visible_message

        stored = _visible_message(self, message)
        if stored.author_id != self.id:
            raise SetupError("Users can only edit their own messages")
        self._env.backend.edit_message(stored.channel_id, stored.id, {"content": content})
        await self._env._settle_internal(dispatch="USER.edit")

    async def delete(self, message: Any) -> None:
        from .actors import _visible_message

        stored = _visible_message(self, message)
        if stored.author_id != self.id:
            raise SetupError("Users can only delete their own DM messages")
        self._env.backend.delete_message(stored.channel_id, stored.id)
        await self._env._settle_internal(dispatch="USER.delete")

    async def set_reaction(self, message: Any, emoji: str, *, reacted: bool) -> None:
        from .actors import _visible_message

        stored = _visible_message(self, message)
        self._env.backend.set_reaction(stored.channel_id, stored.id, emoji, self.id, reacted)
        await self._env._settle_internal(dispatch="USER.set_reaction")

    async def set_poll_votes(self, message: Any, *, answers: Sequence[int]) -> None:
        from .actors import _visible_message

        stored = _visible_message(self, message)
        self._env.backend.set_poll_votes(stored.channel_id, stored.id, answers, self.id)
        await self._env._settle_internal(dispatch="USER.set_poll_votes")

    async def click(
        self,
        message: Any,
        *,
        label: str | None = None,
        custom_id: str | None = None,
    ) -> Any:
        """Click an interactive component in this user's DM."""
        from .actors import _component_click

        return await _component_click(self, message, label=label, custom_id=custom_id)

    async def select(
        self,
        message: Any,
        values: Sequence[Any],
        *,
        custom_id: str | None = None,
    ) -> Any:
        """Select values in a DM component using the same handle/value contract as guild actors."""
        from .actors import _component_select

        return await _component_select(self, message, values, custom_id=custom_id)

    async def submit_modal(self, shown: Any, values: dict[str, Any]) -> Any:
        """Submit a DM modal using strings, entity handles, booleans, or file tuples."""
        from ._modal import _submit_modal

        return await _submit_modal(self, shown, values)

    def __repr__(self) -> str:
        return f"<UserHandle id={self.id} name={self.name!r}>"


class WebhookHandle:
    """An incoming webhook that can post messages into its channel.

    Created via :meth:`GuildHandle.create_webhook`. Messages it sends arrive at
    the bot under test with ``message.webhook_id`` set and
    ``message.author.bot`` True — distinct from a bot *member* posting, which
    has ``author.bot`` True but no ``webhook_id``.
    """

    def __init__(self, env: Env, webhook: Webhook) -> None:
        self._env = env
        self._webhook = webhook

    @property
    def id(self) -> int:
        return self._webhook.id

    @property
    def name(self) -> str:
        return self._webhook.name

    @property
    def channel_id(self) -> int:
        return self._webhook.channel_id

    @property
    def integration_id(self) -> int | None:
        return self._webhook.integration_id

    async def send(
        self,
        content: str = "",
        *,
        username: str | None = None,
        avatar_url: str | None = None,
        embed: discord.Embed | None = None,
        embeds: Sequence[discord.Embed] = (),
        attachments: Sequence[tuple[str, bytes]] = (),
        interaction_user: UserHandle | MemberActor | None = None,
        interaction_name: str | None = None,
    ) -> discord.Message:
        """Post a message as this webhook, optionally overriding the display name.

        ``username`` mirrors a webhook execution's per-message ``username=``
        override (the message shows under that name, not the webhook's own).
        Pass ``embed`` or ``embeds`` (real ``discord.Embed`` objects) to post an
        embed — the common "service posts an embed" case.

        `interaction_user` and `interaction_name` are synthetic fixture
        fields for testing interaction consumers. They are not webhook API fields.
        """
        return await _send_external_message(
            self._env,
            self.channel_id,
            self._webhook.webhook_user_id,
            content,
            embed=embed,
            embeds=embeds,
            attachments=attachments,
            webhook_id=self._webhook.id,
            author_name=username,
            author_avatar=avatar_url,
            interaction_user=interaction_user,
            interaction_name=interaction_name,
            dispatch="WEBHOOK.send",
        )

    def __repr__(self) -> str:
        return f"<WebhookHandle id={self.id} name={self.name!r}>"


async def _send_external_message(
    env: Env,
    channel_id: int,
    author_id: int,
    content: str,
    *,
    embed: discord.Embed | None,
    embeds: Sequence[discord.Embed],
    attachments: Sequence[tuple[str, bytes]],
    interaction_user: UserHandle | MemberActor | None,
    interaction_name: str | None,
    dispatch: str,
    webhook_id: int | None = None,
    author_name: str | None = None,
    author_avatar: str | None = None,
) -> discord.Message:
    from .actors import MemberActor

    if embed is not None and embeds:
        raise SetupError("Pass either embed= or embeds=, not both")
    if interaction_name is not None and (
        not isinstance(interaction_name, str) or not interaction_name.strip() or interaction_user is None
    ):
        raise SetupError("interaction_name requires an interaction_user and a nonempty name")
    user = None
    if interaction_user is not None:
        if not isinstance(interaction_user, (UserHandle, MemberActor)):
            raise SetupError("interaction_user must be a UserHandle or MemberActor")
        _require_handle(env, interaction_user)
        user = serializers.user_payload(env.backend.users[interaction_user.id])
    chosen = [embed] if embed is not None else embeds
    uploads = env.backend.stage_attachments(channel_id, attachments)
    message = env.backend.prepare_message(
        channel_id,
        author_id,
        content,
        embeds=[dict(e.to_dict()) for e in chosen],
        attachments=[attachment for attachment, _ in uploads],
        webhook_id=webhook_id,
        author_name=author_name,
        author_avatar=author_avatar,
        message_type=MessageType.CHAT_INPUT_COMMAND if user is not None else None,
    )
    if user is not None:
        identity = {
            "id": str(env.backend.snowflake()),
            "type": int(InteractionType.APPLICATION_COMMAND),
            "user": user,
        }
        message.interaction_metadata = {**identity, "authorizing_integration_owners": {}}
        if interaction_name is not None:
            message.interaction = {**identity, "name": interaction_name}
    env.backend.cdn.install_attachments(uploads)
    message = env.backend.commit_message(message)
    await env._settle_internal(dispatch=dispatch)
    return to_discord_message(env, message)


class RoleHandle:
    def __init__(self, env: Env, guild: GuildHandle, role: Role) -> None:
        self._env = env
        self._role = role
        self.guild = guild

    @property
    def id(self) -> int:
        return self._role.id

    @property
    def name(self) -> str:
        return self._role.name

    @property
    def mention(self) -> str:
        return f"<@&{self.id}>"

    def __repr__(self) -> str:
        return f"<RoleHandle id={self.id} name={self.name!r}>"


class GuildHandle:
    def __init__(self, env: Env, guild: Guild) -> None:
        self._env = env
        self._guild = guild

    @property
    def id(self) -> int:
        return self._guild.id

    @property
    def name(self) -> str:
        return self._guild.name

    @property
    def default_role(self) -> RoleHandle:
        return RoleHandle(self._env, self, self._guild.everyone_role)

    @property
    def owner(self) -> UserHandle:
        return UserHandle(self._env, self._env.backend.get_user(self._guild.owner_id))

    @property
    def me(self) -> discord.Member | None:
        cached = self._env.bot.get_guild(self.id)
        return cached.me if cached else None

    @property
    def channels(self) -> dict[str, ChannelHandle]:
        backend = self._env.backend
        return {
            backend.channels[cid].name or str(cid): ChannelHandle(self._env, self, backend.channels[cid])
            for cid in self._guild.channel_ids
        }

    @property
    def roles(self) -> dict[str, RoleHandle]:
        return {r.name: RoleHandle(self._env, self, r) for r in self._guild.roles.values()}

    def create_text_channel(
        self,
        name: str,
        *,
        overwrites: dict[
            RoleHandle
            | MemberActor
            | UserHandle
            | discord.Role
            | discord.Member
            | discord.User
            | discord.ClientUser,
            discord.PermissionOverwrite,
        ]
        | None = None,
        topic: str | None = None,
        category: ChannelHandle | None = None,
    ) -> ChannelHandle:
        model_overwrites = []
        if category is not None:
            _require_handle(self._env, category, guild_id=self.id)
        for target, overwrite in (overwrites or {}).items():
            _require_overwrite_target(self._env, target, guild_id=self.id)
            allow, deny = overwrite.pair()
            model_overwrites.append(
                Overwrite(
                    target_id=target.id,
                    type=(
                        OverwriteType.ROLE
                        if isinstance(target, (RoleHandle, discord.Role))
                        else OverwriteType.MEMBER
                    ),
                    allow=allow.value,
                    deny=deny.value,
                )
            )
        channel = self._env.backend.create_channel(
            self.id,
            name,
            overwrites=model_overwrites,
            topic=topic,
            parent_id=category.id if category else None,
        )
        return ChannelHandle(self._env, self, channel)

    def create_voice_channel(
        self,
        name: str,
        *,
        category: ChannelHandle | None = None,
        user_limit: int = 0,
        bitrate: int = 64000,
    ) -> ChannelHandle:
        if category is not None:
            _require_handle(self._env, category, guild_id=self.id)
        channel = self._env.backend.create_channel(
            self.id,
            name,
            type=ChannelType.VOICE,
            user_limit=user_limit,
            bitrate=bitrate,
            parent_id=category.id if category else None,
        )
        return ChannelHandle(self._env, self, channel)

    def create_stage_channel(self, name: str, *, category: ChannelHandle | None = None) -> ChannelHandle:
        if category is not None:
            _require_handle(self._env, category, guild_id=self.id)
        channel = self._env.backend.create_channel(
            self.id, name, type=ChannelType.STAGE_VOICE, parent_id=category.id if category else None
        )
        return ChannelHandle(self._env, self, channel)

    def create_news_channel(self, name: str, *, category: ChannelHandle | None = None) -> ChannelHandle:
        if category is not None:
            _require_handle(self._env, category, guild_id=self.id)
        channel = self._env.backend.create_channel(
            self.id, name, type=ChannelType.NEWS, parent_id=category.id if category else None
        )
        return ChannelHandle(self._env, self, channel)

    def create_category(self, name: str) -> ChannelHandle:
        channel = self._env.backend.create_channel(self.id, name, type=ChannelType.CATEGORY)
        return ChannelHandle(self._env, self, channel)

    def create_forum_channel(self, name: str) -> ChannelHandle:
        channel = self._env.backend.create_channel(self.id, name, type=ChannelType.FORUM)
        return ChannelHandle(self._env, self, channel)

    def create_scheduled_event(
        self,
        name: str,
        *,
        start_time: str,
        entity_type: int = 2,
        channel: ChannelHandle | None = None,
        description: str | None = None,
        end_time: str | None = None,
        location: str | None = None,
    ) -> ScheduledEvent:
        """Create a scheduled event directly (omnipotent setup)."""
        if channel is not None:
            _require_handle(self._env, channel, guild_id=self.id)
        return self._env.backend.create_scheduled_event(
            self.id,
            name=name,
            entity_type=entity_type,
            scheduled_start_time=start_time,
            channel_id=channel.id if channel else None,
            description=description,
            scheduled_end_time=end_time,
            entity_metadata={"location": location} if location else None,
        )

    def create_webhook(
        self,
        channel: ChannelHandle,
        name: str = "Webhook",
        *,
        integration: Integration | int | None = None,
        integration_id: int | None = None,
    ) -> WebhookHandle:
        """Create an incoming webhook bound to ``channel`` (omnipotent setup).

        Use the returned handle's :meth:`~WebhookHandle.send` to post messages
        as the webhook would — they arrive with ``message.webhook_id`` set and
        ``message.author.bot`` True, which is how a webhook (a GitHub/CI
        integration, another service posting an embed, etc.) appears to the bot
        under test. This is the test-driven counterpart to the bot creating and
        executing a webhook itself over the API. Pass ``integration=`` (or
        ``integration_id=``) to explicitly link the webhook to a same-guild
        integration so deleting that integration cascades to this hook; no
        creator or application id is ever treated as ownership.
        """
        if integration is not None and integration_id is not None:
            raise SetupError("pass either integration or integration_id, not both")
        if integration_id is not None:
            integration = integration_id
        resolved_integration = self._resolve_integration(integration, label="integration")
        _require_handle(self._env, channel, guild_id=self.id)
        webhook = self._env.backend.create_webhook(
            channel.id,
            name,
            self._env.backend.bot_user.id,
            integration_id=resolved_integration,
        )
        return WebhookHandle(self._env, webhook)

    def link_webhook(
        self,
        webhook: WebhookHandle | int,
        integration: Integration | int,
    ) -> WebhookHandle:
        """Explicitly link a fixture webhook to a same-guild integration."""
        if isinstance(webhook, bool):
            raise SetupError("webhook must be a same-Env WebhookHandle or positive webhook id")
        if isinstance(webhook, int):
            if webhook <= 0:
                raise SetupError("webhook must be a same-Env WebhookHandle or positive webhook id")
            stored = self._env.backend.webhooks.get(webhook)
            if stored is None or stored.guild_id != self.id:
                raise SetupError("That webhook must belong to this guild")
            handle = WebhookHandle(self._env, stored)
        elif isinstance(webhook, WebhookHandle):
            if getattr(webhook, "_env", None) is not self._env:
                raise SetupError("That webhook must belong to this environment")
            if webhook._webhook.guild_id != self.id:
                raise SetupError("That webhook must belong to this guild")
            handle = webhook
        else:
            raise SetupError("webhook must be a same-Env WebhookHandle or positive webhook id")
        integration_id = self._resolve_integration(integration, label="integration")
        assert integration_id is not None
        self._env.backend.link_webhook_integration(handle.id, integration_id)
        return handle

    def _resolve_integration(
        self,
        integration: Integration | int | None,
        *,
        label: str,
    ) -> int | None:
        if integration is None:
            return None
        if isinstance(integration, bool):
            raise SetupError(f"{label} must be a same-guild integration or positive integration id")
        if isinstance(integration, int):
            if integration <= 0:
                raise SetupError(f"{label} must be a same-guild integration or positive integration id")
            integration_id = integration
        elif isinstance(integration, Integration):
            if (
                integration.guild_id != self.id
                or self._guild.integrations.get(integration.id) is not integration
            ):
                raise SetupError(f"{label} must belong to this guild")
            integration_id = integration.id
        else:
            raise SetupError(f"{label} must be a same-guild integration or positive integration id")
        if integration_id not in self._guild.integrations:
            raise SetupError(f"{label} must belong to this guild")
        return integration_id

    def create_emoji(self, name: str, *, animated: bool = False) -> GuildEmoji:
        return self._env.backend.create_emoji(self.id, name, self._env.backend.bot_user.id, animated=animated)

    def create_sticker(
        self,
        name: str,
        *,
        description: str | None = None,
        tags: str = "",
        format_type: int = 1,
    ) -> Sticker:
        return self._env.backend.create_sticker(
            self.id,
            name,
            self._env.backend.bot_user.id,
            description=description,
            tags=tags,
            format_type=format_type,
        )

    def create_sound(
        self,
        name: str,
        *,
        volume: float = 1.0,
        emoji_id: int | None = None,
        emoji_name: str | None = None,
        available: bool = True,
        sound_data: bytes | None = None,
        id: int | None = None,
    ) -> SoundboardSound:
        return self._env.backend.create_soundboard_sound(
            self.id,
            name,
            self._env.backend.bot_user.id,
            volume=volume,
            emoji_id=emoji_id,
            emoji_name=emoji_name,
            available=available,
            sound_data=sound_data,
            id=id,
        )

    def create_system_message(
        self,
        channel: ChannelHandle,
        message_type: MessageType,
        *,
        author: UserHandle | MemberActor,
        recipient: UserHandle | MemberActor | None = None,
        target_channel: ChannelHandle | None = None,
        referenced_message: discord.Message | ResponseMessage | None = None,
    ) -> discord.Message:
        """Seed a typed service message with real identities, not arbitrary content.

        References must belong to this Env and guild, but may come from another channel.
        """
        if channel._env is not self._env or channel.guild is None or channel.guild.id != self.id:
            raise SetupError("system message channel must belong to this guild and environment")
        _require_handle(self._env, author, guild_id=self.id)
        if recipient is not None:
            _require_handle(self._env, recipient, guild_id=self.id)
        if target_channel is not None and (
            target_channel._env is not self._env
            or target_channel.guild is None
            or target_channel.guild.id != self.id
        ):
            raise SetupError("system message target channel must belong to this guild and environment")
        referenced_channel_id = None
        referenced_message_id = None
        if referenced_message is not None:
            from .actors import _channel_id_of

            referenced_channel_id = _channel_id_of(referenced_message, self._env)
            if self._env.backend.get_channel(referenced_channel_id).guild_id != self.id:
                raise SetupError("system message reference must belong to this guild and environment")
            referenced_message_id = referenced_message.id
        stored = self._env.backend.create_system_message(
            channel.id,
            message_type,
            author.id,
            recipient_id=recipient.id if recipient is not None else None,
            target_channel_id=target_channel.id if target_channel is not None else None,
            referenced_channel_id=referenced_channel_id,
            referenced_message_id=referenced_message_id,
        )
        return to_discord_message(self._env, stored)

    def set_command_permissions(
        self, command: Any, permissions: dict[RoleHandle | ChannelHandle | UserHandle | MemberActor, bool]
    ) -> None:
        """Set an app command's per-guild permission overrides (omnipotent setup).

        ``command`` is a positive command id or a Pycord ``discord.ApplicationCommand``
        registered on this environment's bot. Pycord command objects have no connection
        state, so world ownership cannot be proven from the object itself: objects must be
        registered on this bot and their synced id must exist in this guild or globally.
        ``permissions`` maps role/user/channel handles to allow (``True``) / deny
        (``False``). The bot then reads these back over the permissions routes.
        """
        if isinstance(command, bool):
            raise SetupError("command must be a positive command id or a registered Pycord command")
        if isinstance(command, int):
            if command <= 0:
                raise SetupError("command id must be a positive integer")
            command_id = command
        elif isinstance(command, discord.ApplicationCommand):
            if command.guild_ids is not None and self.id not in command.guild_ids:
                raise SetupError("That command must belong to this guild")
            registered = (
                *_command_objects(self._env.bot, "pending_application_commands"),
                *_command_objects(self._env.bot, "application_commands"),
            )
            if not any(candidate is command for candidate in registered):
                raise SetupError(
                    "That command is not registered on this environment's bot; "
                    "Pycord command objects carry no connection state, so its world ownership cannot be proven"
                )
            raw_id = command.id
            if isinstance(raw_id, bool) or not isinstance(raw_id, (int, str)):
                raise SetupError("That command has no synced command id in this environment")
            try:
                command_id = int(raw_id)
            except ValueError:
                raise SetupError("That command has no synced command id in this environment") from None
            if command_id <= 0:
                raise SetupError("That command has no synced command id in this environment")
            known_ids = {
                int(stored["id"])
                for scope in (self.id, None)
                for stored in self._env.backend.commands.get(scope, {}).values()
            }
            if command_id not in known_ids:
                raise SetupError("That command must belong to this environment")
        else:
            raise SetupError(
                "command must be a positive command id or a Pycord ApplicationCommand "
                "registered on this environment's bot"
            )
        for target in permissions:
            _require_handle(self._env, target, guild_id=self.id)
        entries = [
            {
                "id": str(target.id),
                "type": 1
                if isinstance(target, RoleHandle)
                else 3
                if isinstance(target, ChannelHandle)
                else 2,
                "permission": bool(allowed),
            }
            for target, allowed in permissions.items()
        ]
        self._env.backend.set_command_permissions(self.id, command_id, entries)

    def audit_log(self) -> list[AuditLogEntry]:
        """The guild's recorded audit-log entries, oldest first."""
        return list(self._guild.audit_log_entries)

    def voice_states(self) -> dict[int, VoiceState]:
        """Current voice states keyed by user id."""
        return dict(self._guild.voice_states)

    def invites(self) -> list[Invite]:
        return [inv for inv in self._env.backend.invites.values() if inv.guild_id == self.id]

    def set_vanity_url(self, code: str) -> None:
        """Give the guild a vanity invite code so ``Guild.vanity_invite()`` resolves.

        Discord backs a vanity URL with a real invite, so this stores one under
        ``code`` pointing at the guild's first channel — the populated path is
        genuine modelled state a test can read back, not a constant fake.
        """
        self._env.backend.set_vanity_url(self.id, code)

    def seed_presence(
        self,
        member: UserHandle | MemberActor | int,
        *,
        status: discord.Status | str | None,
    ) -> Presence:
        """Seed an explicit presence fixture without gateway events.

        ``status=None`` records presence as explicitly unknown. Every current
        member needs a non-unknown fixture before the public guild widget can
        report its presence list and count; the gateway emits only explicit
        known fixtures and maps invisible to offline.
        """
        if isinstance(status, discord.Status):
            status_value: str | None = status.value
        elif status is None or isinstance(status, str):
            status_value = status
        else:
            raise SetupError("status must be a discord.Status, a documented status string, or None")
        if isinstance(member, bool):
            raise SetupError("member must be a same-Env handle or member id")
        if isinstance(member, int):
            member_id = member
        else:
            _require_handle(self._env, member, guild_id=self.id)
            member_id = member.id
        return self._env.backend.seed_presence(self.id, member_id, status_value)

    def seed_integration(
        self,
        name: str,
        *,
        type: str = "discord",
        account_id: str,
        account_name: str,
        enabled: bool = True,
        id: int | None = None,
        user: UserHandle | MemberActor | int | None = None,
        scopes: Sequence[str] | None = None,
        application_id: int | None = None,
        application_name: str | None = None,
        application_icon: str | None = None,
        application_description: str | None = None,
        application_summary: str | None = None,
        application_bot: UserHandle | MemberActor | int | None = None,
        syncing: bool | None = None,
        role: RoleHandle | int | None = None,
        enable_emoticons: bool | None = None,
        expire_behavior: int | None = None,
        expire_grace_period: int | None = None,
        synced_at: str | None = None,
        subscriber_count: int | None = None,
        revoked: bool | None = None,
    ) -> Integration:
        """Seed an explicit per-guild integration fixture without gateway events.

        Discord and Twitch/YouTube fixtures carry the provider data they model;
        MockCord never derives integrations from bot membership, webhooks, or
        OAuth/provider linking. ``discord`` fixtures require explicit
        ``application_id`` and ``application_name``; ``twitch``/``youtube``
        fixtures require the stream fields Pycord parses (``role`` is optional).
        ``guild_subscription`` is seedable for listing and cannot be deleted
        (Discord error ``50163``). Deleting a seeded integration removes any
        webhooks explicitly linked to it with :meth:`create_webhook` or
        :meth:`link_webhook`, invalidates their tokens, and kicks a discord
        integration's explicit ``application_bot`` member from that guild when
        present. Roles and unrelated webhooks or members are preserved.
        """

        def resolved_user(value: UserHandle | MemberActor | int | None, label: str) -> int | None:
            if value is None:
                return None
            if isinstance(value, bool):
                raise SetupError(f"{label} must be a same-Env user handle or positive snowflake")
            if isinstance(value, int):
                if value <= 0:
                    raise SetupError(f"{label} must be a same-Env user handle or positive snowflake")
                return value
            _require_handle(self._env, value)
            return value.id

        user_id = resolved_user(user, "user")
        application_bot_id = resolved_user(application_bot, "application_bot")
        role_id: int | None
        if role is None:
            role_id = None
        elif isinstance(role, bool):
            raise SetupError("role must be a RoleHandle or positive snowflake")
        elif isinstance(role, int):
            role_id = role
        else:
            _require_handle(self._env, role, guild_id=self.id)
            role_id = role.id
        normalized_scopes: list[str] | None = None
        if scopes is not None:
            if isinstance(scopes, (str, bytes)) or not isinstance(scopes, Sequence):
                raise SetupError("scopes must be a sequence of strings or None")
            normalized_scopes = list(scopes)
        application = None
        if type == "discord":
            if application_id is None or application_name is None:
                raise SetupError("discord integrations require application_id and application_name")
            application = IntegrationApplication(
                id=application_id,
                name=application_name,
                icon=application_icon,
                description=application_description or "",
                summary=application_summary or "",
                bot_id=application_bot_id,
            )
        elif application_bot_id is not None or any(
            value is not None
            for value in (
                application_id,
                application_name,
                application_icon,
                application_description,
                application_summary,
            )
        ):
            raise SetupError("application fields are only valid for discord integrations")
        return self._env.backend.seed_integration(
            self.id,
            name,
            type=type,
            account_id=account_id,
            account_name=account_name,
            enabled=enabled,
            id=id,
            user_id=user_id,
            scopes=normalized_scopes,
            application=application,
            syncing=syncing,
            role_id=role_id,
            enable_emoticons=enable_emoticons,
            expire_behavior=expire_behavior,
            expire_grace_period=expire_grace_period,
            synced_at=synced_at,
            subscriber_count=subscriber_count,
            revoked=revoked,
        )

    def create_role(
        self, name: str, *, permissions: discord.Permissions | None = None, **fields: Any
    ) -> RoleHandle:
        role = self._env.backend.create_role(
            self.id, name, permissions=permissions.value if permissions else 0, **fields
        )
        return RoleHandle(self._env, self, role)

    def add_member(
        self,
        user: UserHandle,
        *,
        roles: Sequence[RoleHandle] = (),
        nick: str | None = None,
        avatar: str | None = None,
    ) -> MemberActor:
        from .actors import MemberActor

        _require_handle(self._env, user)
        for role in roles:
            _require_handle(self._env, role, guild_id=self.id)

        self._env.backend.add_member(
            self.id,
            user.id,
            roles=[r.id for r in roles],
            nick=nick,
            avatar=avatar,
            announce=True,
        )
        return MemberActor(self._env, self, user)

    def remove_member(self, member: MemberActor | UserHandle) -> None:
        """The member leaves the guild (dispatches the leave event)."""
        _require_handle(self._env, member, guild_id=self.id)
        self._env.backend.remove_member(self.id, member.id)

    def get_ban(self, user: UserHandle | MemberActor) -> dict[str, Any] | None:
        _require_handle(self._env, user, guild_id=self.id)
        if user.id not in self._guild.bans:
            return None
        return {"user": user, "reason": self._guild.bans[user.id]}

    def member_ids(self) -> list[int]:
        return list(self._guild.members)

    def __repr__(self) -> str:
        return f"<GuildHandle id={self.id} name={self.name!r}>"


class ChannelHandle:
    def __init__(self, env: Env, guild: GuildHandle | None, channel: Channel) -> None:
        self._env = env
        self._channel = channel
        self.guild = guild

    @property
    def id(self) -> int:
        return self._channel.id

    @property
    def name(self) -> str | None:
        return self._channel.name

    @property
    def mention(self) -> str:
        return f"<#{self.id}>"

    @property
    def is_thread(self) -> bool:
        return self._channel.is_thread

    @property
    def threads(self) -> list[ChannelHandle]:
        backend = self._env.backend
        return [
            ChannelHandle(self._env, self.guild, c)
            for c in backend.channels.values()
            if c.is_thread and c.parent_id == self.id
        ]

    def history(self, *, viewer: MemberActor | UserHandle | None = None) -> list[discord.Message]:
        """All messages, oldest first, as real ``discord.Message`` objects.

        With ``viewer=``, ephemeral messages not addressed to that user are
        hidden — exactly what that user would see in their client.
        """
        if viewer is not None:
            from .backend.access import can_access_channel

            _require_handle(self._env, viewer, guild_id=self.guild.id if self.guild else None)
            if not can_access_channel(self._env, self.id, viewer, history=True):
                raise SetupError("That viewer cannot read this channel's history")
        viewer_id = viewer.id if viewer is not None else None
        return [
            to_discord_message(self._env, message)
            for message in self._env.backend.iter_messages(self.id, viewer_id=viewer_id)
        ]

    @property
    def last_message(self) -> discord.Message | None:
        messages = self._env.backend.select_messages(self.id, newest_first=True, limit=1)
        return to_discord_message(self._env, messages[0]) if messages else None

    def pinned_messages(self) -> list[discord.Message]:
        return [
            to_discord_message(self._env, message)
            for message in self._env.backend.iter_messages(self.id, pinned=True)
        ]

    def __repr__(self) -> str:
        return f"<ChannelHandle id={self.id} name={self.name!r}>"


def _require_handle(env: Env, handle: Any, *, guild_id: int | None = None) -> None:
    """Validate a public handle before using its identity in this world."""
    if getattr(handle, "_env", None) is not env:
        raise SetupError("That handle must belong to this environment")
    if guild_id is not None and not isinstance(handle, UserHandle):
        guild = getattr(handle, "guild", None)
        if guild is None or guild.id != guild_id or guild._env is not env:
            raise SetupError("That handle must belong to this guild")


def _command_objects(bot: Any, attribute: str) -> list[Any]:
    value = getattr(bot, attribute, ())
    return list(value) if isinstance(value, (list, tuple)) else []


def _require_overwrite_target(env: Env, target: Any, *, guild_id: int) -> None:
    if not isinstance(target, (discord.Role, discord.Member, discord.User, discord.ClientUser)):
        _require_handle(env, target, guild_id=guild_id)
        return
    if not resource_belongs_to_states(target, env._message_states):
        raise SetupError("That overwrite target must belong to this environment")
    if isinstance(target, (discord.Role, discord.Member)):
        if not resource_belongs_to_states(target.guild, env._message_states) or target.guild.id != guild_id:
            raise SetupError("That overwrite target must belong to this guild")


def _guard_builder_operation(method: Any) -> Any:
    if inspect.iscoroutinefunction(method):

        @wraps(method)
        async def guarded_async(self: Any, *args: Any, **kwargs: Any) -> Any:
            self._env._begin_operation(method.__name__)
            try:
                return await method(self, *args, **kwargs)
            finally:
                self._env._end_operation()

        return guarded_async

    @wraps(method)
    def guarded_sync(self: Any, *args: Any, **kwargs: Any) -> Any:
        self._env._begin_operation(method.__name__)
        try:
            return method(self, *args, **kwargs)
        finally:
            self._env._end_operation()

    return guarded_sync


for _operation_name in (
    "send_dm",
    "send_as_bot",
    "edit",
    "delete",
    "set_reaction",
    "set_poll_votes",
    "click",
    "select",
    "submit_modal",
    "slash",
    "autocomplete",
):
    setattr(UserHandle, _operation_name, _guard_builder_operation(getattr(UserHandle, _operation_name)))
WebhookHandle.send = _guard_builder_operation(WebhookHandle.send)
for _operation_name in (
    "create_text_channel",
    "create_voice_channel",
    "create_stage_channel",
    "create_news_channel",
    "create_category",
    "create_forum_channel",
    "create_scheduled_event",
    "create_webhook",
    "link_webhook",
    "create_emoji",
    "create_sticker",
    "create_sound",
    "create_system_message",
    "set_command_permissions",
    "set_vanity_url",
    "seed_presence",
    "seed_integration",
    "create_role",
    "add_member",
    "remove_member",
):
    setattr(GuildHandle, _operation_name, _guard_builder_operation(getattr(GuildHandle, _operation_name)))
