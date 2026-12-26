"""Serialization of backend models into Discord wire-format payloads.

Return annotations reference Pycord's own ``discord.types`` TypedDicts —
the exact contract its parsers consume — so payload shape drift against the
installed Pycord version is caught by static type checking rather than at
users' test runtime. Some payloads are intentionally partial (Discord itself
omits keys per context), hence the casts.
"""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from typing import TYPE_CHECKING, Any, cast

from ..enums import VOICE_CHANNEL_TYPES, ChannelType
from .access import channel_visible_to_everyone
from .cdn import sticker_url
from .models import (
    ONLINE_PRESENCE_STATUSES,
    SKU,
    Application,
    AuditLogEntry,
    AutoModRule,
    Channel,
    Entitlement,
    Guild,
    GuildEmoji,
    GuildTemplate,
    IncidentsData,
    Integration,
    Invite,
    InviteTargetUsersJob,
    Member,
    Message,
    Onboarding,
    OnboardingPrompt,
    OnboardingPromptOption,
    Poll,
    Role,
    ScheduledEvent,
    SoundboardSound,
    StageInstance,
    StandardSticker,
    Sticker,
    StickerPack,
    Subscription,
    User,
    VoiceState,
    Webhook,
    WelcomeScreen,
    outward_presence_status,
)

if TYPE_CHECKING:
    from discord.types import (
        activity as activity_types,
    )

    # discord.types modules are import-order sensitive at runtime (Pycord
    # itself only imports them under TYPE_CHECKING), so we do the same.
    from discord.types import (
        channel as channel_types,
    )
    from discord.types import (
        guild as guild_types,
    )
    from discord.types import (
        integration as integration_types,
    )
    from discord.types import (
        member as member_types,
    )
    from discord.types import (
        message as message_types,
    )
    from discord.types import monetization as monetization_types
    from discord.types import (
        onboarding as onboarding_types,
    )
    from discord.types import (
        role as role_types,
    )
    from discord.types import sticker as sticker_types
    from discord.types import (
        threads as thread_types,
    )
    from discord.types import (
        user as user_types,
    )
    from discord.types import (
        welcome_screen as welcome_screen_types,
    )
    from discord.types import (
        widget as widget_types,
    )

    from .state import Backend, BackendBase


def sku_payload(sku: SKU) -> monetization_types.SKU:
    return cast(
        "monetization_types.SKU",
        {
            "id": str(sku.id),
            "application_id": str(sku.application_id),
            "type": sku.type,
            "name": sku.name,
            "slug": sku.slug,
            "flags": sku.flags,
        },
    )


def entitlement_payload(
    entitlement: Entitlement, *, interaction: bool = False
) -> monetization_types.Entitlement:
    payload: dict[str, Any] = {
        "id": str(entitlement.id),
        "application_id": str(entitlement.application_id),
        "sku_id": str(entitlement.sku_id),
        "type": entitlement.type,
        "deleted": entitlement.deleted,
        "starts_at": entitlement.starts_at.isoformat() if entitlement.starts_at is not None else None,
        "ends_at": entitlement.ends_at.isoformat() if entitlement.ends_at is not None else None,
        "gift_code_flags": 0,
        "promotion_id": None,
    }
    if entitlement.user_id is not None:
        payload["user_id"] = str(entitlement.user_id)
    if entitlement.guild_id is not None:
        payload["guild_id"] = str(entitlement.guild_id)
    if entitlement.consumed is not None:
        payload["consumed"] = entitlement.consumed
    if entitlement.source_type is not None:
        payload["source_type"] = entitlement.source_type
    if not interaction:
        payload["fulfilled_at"] = (
            entitlement.fulfilled_at.isoformat() if entitlement.fulfilled_at is not None else None
        )
        payload["fulfillment_status"] = entitlement.fulfillment_status
    return cast("monetization_types.Entitlement", payload)


def subscription_payload(subscription: Subscription) -> monetization_types.Subscription:
    return cast(
        "monetization_types.Subscription",
        {
            "id": str(subscription.id),
            "user_id": str(subscription.user_id),
            "sku_ids": [str(sku_id) for sku_id in subscription.sku_ids],
            "entitlement_ids": [str(entitlement_id) for entitlement_id in subscription.entitlement_ids],
            "renewal_sku_ids": (
                [str(sku_id) for sku_id in subscription.renewal_sku_ids]
                if subscription.renewal_sku_ids is not None
                else None
            ),
            "current_period_start": subscription.current_period_start.isoformat(),
            "current_period_end": subscription.current_period_end.isoformat(),
            "status": subscription.status,
            "canceled_at": (
                subscription.canceled_at.isoformat() if subscription.canceled_at is not None else None
            ),
        },
    )


def user_payload(user: User) -> user_types.User:
    return cast(
        "user_types.User",
        {
            "id": str(user.id),
            "username": user.name,
            "discriminator": user.discriminator,
            "global_name": user.global_name if user.global_name is not None else user.name,
            "avatar": user.avatar,
            "bot": user.bot,
            "system": user.system,
            "public_flags": user.public_flags,
            "verified": True,
            "mfa_enabled": False,
            "locale": "en-US",
            "flags": 0,
        },
    )


def _install_params_payload(install_params: Any) -> dict[str, Any]:
    return {
        "scopes": list(install_params.scopes),
        "permissions": install_params.permissions,
    }


def application_payload(backend: BackendBase, application: Application) -> dict[str, Any]:
    bot = dict(user_payload(backend.bot_user))
    install_params = (
        _install_params_payload(application.install_params)
        if application.install_params is not None
        else None
    )
    integration_types_config: dict[str, Any] | None = None
    if application.integration_types_config is not None:
        integration_types_config = {}
        for key, config in application.integration_types_config.items():
            context: dict[str, Any] = {}
            if config.oauth2_install_params is not None:
                context["oauth2_install_params"] = _install_params_payload(config.oauth2_install_params)
            integration_types_config[key] = context
    payload: dict[str, Any] = {
        "id": str(application.id),
        "name": backend.bot_user.name,
        "icon": application.icon,
        "description": application.description,
        "summary": "",
        "bot_public": True,
        "bot_require_code_grant": False,
        "verify_key": "0" * 64,
        "owner": bot,
        "flags": application.flags,
        "team": None,
        "bot": bot,
        "cover_image": application.cover_image,
        "terms_of_service_url": application.terms_of_service_url,
        "privacy_policy_url": application.privacy_policy_url,
        "interactions_endpoint_url": application.interactions_endpoint_url,
        "role_connections_verification_url": application.role_connections_verification_url,
        "event_webhooks_url": application.event_webhooks_url,
        "event_webhooks_status": application.event_webhooks_status,
        "tags": list(application.tags),
        "install_params": install_params,
        "integration_types_config": integration_types_config,
        "custom_install_url": application.custom_install_url,
    }
    if application.event_webhooks_types is not None:
        payload["event_webhooks_types"] = list(application.event_webhooks_types)
    return payload


def role_payload(role: Role) -> role_types.Role:
    return cast(
        "role_types.Role",
        {
            "id": str(role.id),
            "name": role.name,
            "permissions": str(role.permissions),
            "position": role.position,
            "color": role.color,
            "colors": {
                "primary_color": role.color,
                "secondary_color": None,
                "tertiary_color": None,
            },
            "hoist": role.hoist,
            "managed": role.managed,
            "mentionable": role.mentionable,
            "flags": 0,
            "icon": None,
            "unicode_emoji": None,
        },
    )


def roles_payload(guild: Guild) -> list[role_types.Role]:
    # Discord serves a guild's role list sorted by role id ascending (the
    # @everyone role shares the guild id, so it can sort anywhere).
    return [role_payload(r) for r in sorted(guild.roles.values(), key=lambda r: r.id)]


def member_payload(
    backend: BackendBase, guild: Guild, member: Member, *, with_user: bool = True
) -> member_types.MemberWithUser:
    payload: dict[str, Any] = {
        "roles": [str(r) for r in member.role_ids],
        "nick": member.nick,
        "joined_at": member.joined_at,
        "premium_since": None,
        "deaf": member.deaf,
        "mute": member.mute,
        "pending": member.pending,
        "flags": 0,
        "communication_disabled_until": member.timed_out_until,
        "avatar": member.avatar,
    }
    if with_user:
        payload["user"] = user_payload(backend.users[member.user_id])
    return cast("member_types.MemberWithUser", payload)


def presence_payload(guild: Guild, user_id: int, status: str) -> activity_types.PartialPresenceUpdate:
    """Serialize one explicit status; activities and client platforms stay empty."""
    return cast(
        "activity_types.PartialPresenceUpdate",
        {
            "user": {"id": str(user_id)},
            "guild_id": str(guild.id),
            "status": outward_presence_status(status),
            "activities": [],
            "client_status": {},
        },
    )


def overwrite_payloads(channel: Channel) -> list[dict[str, Any]]:
    return [
        {"id": str(o.target_id), "type": o.type, "allow": str(o.allow), "deny": str(o.deny)}
        for o in channel.overwrites
    ]


def channel_payload(backend: BackendBase, channel: Channel) -> channel_types.GuildChannel:
    if channel.is_thread:
        return cast("channel_types.GuildChannel", thread_payload(backend, channel))
    payload: dict[str, Any] = {
        "id": str(channel.id),
        "type": channel.type,
        "name": channel.name,
        "position": channel.position,
        "permission_overwrites": overwrite_payloads(channel),
        "parent_id": str(channel.parent_id) if channel.parent_id else None,
        "topic": channel.topic,
        "rate_limit_per_user": channel.rate_limit_per_user,
        "last_message_id": str(channel.last_message_id) if channel.last_message_id else None,
        "flags": channel.flags,
    }
    if channel.guild_id is not None:
        payload["guild_id"] = str(channel.guild_id)
    if channel.type in VOICE_CHANNEL_TYPES:
        payload["bitrate"] = channel.bitrate
        payload["user_limit"] = channel.user_limit
        payload["rtc_region"] = channel.rtc_region
    if channel.type == ChannelType.VOICE:
        payload["status"] = channel.status
    if channel.type == ChannelType.FORUM:
        payload["default_auto_archive_duration"] = 4320
        payload["available_tags"] = list(channel.available_tags)
        payload["default_reaction_emoji"] = channel.default_reaction_emoji
    if channel.type == ChannelType.DM:
        payload["recipients"] = [user_payload(backend.users[uid]) for uid in channel.recipient_ids]
        payload.pop("name")
        payload.pop("position")
        payload.pop("permission_overwrites")
    return cast("channel_types.GuildChannel", payload)


def thread_payload(backend: BackendBase, thread: Channel) -> thread_types.Thread:
    meta = thread.thread_metadata
    assert meta is not None
    return cast(
        "thread_types.Thread",
        {
            "id": str(thread.id),
            "type": thread.type,
            "guild_id": str(thread.guild_id),
            "name": thread.name,
            "parent_id": str(thread.parent_id),
            "owner_id": str(thread.owner_id),
            "last_message_id": str(thread.last_message_id) if thread.last_message_id else None,
            "rate_limit_per_user": thread.rate_limit_per_user,
            "message_count": thread.message_count,
            "member_count": len(thread.thread_members),
            "total_message_sent": thread.message_count,
            "applied_tags": [str(t) for t in thread.applied_tags],
            "flags": thread.flags,
            "thread_metadata": {
                "archived": meta.archived,
                "auto_archive_duration": meta.auto_archive_duration,
                "archive_timestamp": meta.archive_timestamp,
                "locked": meta.locked,
                "create_timestamp": meta.create_timestamp,
                **({"invitable": meta.invitable} if thread.type == ChannelType.PRIVATE_THREAD else {}),
            },
        },
    )


def thread_member_payload(thread: Channel, user_id: int) -> dict[str, Any]:
    return {
        "id": str(thread.id),
        "user_id": str(user_id),
        "join_timestamp": thread.thread_members[user_id],
        "flags": 0,
    }


def thread_list_payload(
    backend: BackendBase, threads: list[Channel], *, has_more: bool | None = None
) -> dict[str, Any]:
    """The `{threads, members}` envelope shared by the active/archived listings.

    ``members`` carries the bot's own thread-member entry for each thread it has
    joined (which is all Pycord needs to populate ``Thread.me``). ``has_more``
    is included only when provided — the active-threads endpoint omits it.
    """
    payload: dict[str, Any] = {
        "threads": [dict(thread_payload(backend, t)) for t in threads],
        "members": [
            thread_member_payload(t, backend.bot_user.id)
            for t in threads
            if backend.bot_user.id in t.thread_members
        ],
    }
    if has_more is not None:
        payload["has_more"] = has_more
    return payload


def emoji_payload(emoji: str) -> dict[str, Any]:
    if ":" in emoji:
        name, _, emoji_id = emoji.partition(":")
        return {"id": emoji_id, "name": name}
    return {"id": None, "name": emoji}


def message_payload(
    backend: BackendBase,
    message: Message,
    *,
    for_user: int | None = None,
) -> message_types.Message:
    channel = backend.channels[message.channel_id]
    author: dict[str, Any] = dict(user_payload(backend.users[message.author_id]))
    if message.author_name is not None:
        # An incoming webhook's per-message ``username=`` override: the message
        # displays under this name, not the authoring webhook user's own name.
        author["username"] = author["global_name"] = message.author_name
    payload: dict[str, Any] = {
        "id": str(message.id),
        "channel_id": str(message.channel_id),
        "author": author,
        "content": message.content,
        "timestamp": message.timestamp,
        "edited_timestamp": message.edited_timestamp,
        "tts": message.tts,
        "mention_everyone": message.mention_everyone,
        "mentions": [
            user_payload(backend.users[uid]) for uid in message.mention_user_ids if uid in backend.users
        ],
        "mention_roles": [str(r) for r in message.mention_role_ids],
        "attachments": list(message.attachments),
        "embeds": list(message.embeds),
        "components": list(message.components),
        "pinned": message.pinned,
        "sticker_items": [
            {"id": str(item.id), "name": item.name, "format_type": item.format_type}
            for item in message.stickers
        ],
        "type": message.type,
        "flags": message.flags,
        "nonce": None,
        "reactions": [
            {
                "emoji": emoji_payload(r.emoji),
                "count": len(r.user_ids),
                "me": for_user in r.user_ids if for_user is not None else False,
                "count_details": {"normal": len(r.user_ids), "burst": 0},
                "me_burst": False,
                "burst_colors": [],
            }
            for r in message.reactions
            if r.user_ids
        ],
    }
    if (
        message.reply_author_id is not None
        and message.allowed_mentions.replied_user
        and message.reply_author_id not in message.mention_user_ids
        and message.reply_author_id in backend.users
    ):
        payload["mentions"].append(user_payload(backend.users[message.reply_author_id]))
    if channel.guild_id is not None:
        payload["guild_id"] = str(channel.guild_id)
    metadata = message.system_metadata
    if metadata is not None and metadata.recipient_id is not None:
        payload["mentions"] = [user_payload(backend.users[metadata.recipient_id])]
    reference = message.reference
    if metadata is not None and metadata.referenced_message_id is not None:
        reference = {
            "channel_id": str(metadata.referenced_channel_id or message.channel_id),
            "message_id": str(metadata.referenced_message_id),
        }
    if reference is not None:
        if message.snapshots:
            payload["message_snapshots"] = deepcopy(message.snapshots)
        payload["message_reference"] = {
            key: value for key, value in reference.items() if key != "fail_if_not_exists"
        }
        if reference.get("type", 0) == 0:
            referenced = backend.messages.get(int(reference.get("channel_id", message.channel_id)), {}).get(
                int(reference["message_id"])
            )
            if referenced is not None:
                payload["referenced_message"] = message_payload(backend, referenced)
    if message.interaction_metadata is not None:
        payload["interaction_metadata"] = dict(message.interaction_metadata)
    if message.interaction is not None:
        payload["interaction"] = deepcopy(message.interaction)
    if message.webhook_id is not None:
        payload["webhook_id"] = str(message.webhook_id)
    if message.poll is not None:
        payload["poll"] = poll_payload(message.poll, for_user=for_user)
    return cast("message_types.Message", payload)


def message_snapshot_payload(backend: BackendBase, message: Message) -> dict[str, Any]:
    """Capture only Discord's documented snapshot fields, without live references."""
    return {
        "message": deepcopy(
            {
                "type": message.type,
                "content": message.content,
                "embeds": message.embeds,
                "attachments": message.attachments,
                "timestamp": message.timestamp,
                "edited_timestamp": message.edited_timestamp,
                "flags": message.flags,
                "mentions": [
                    user_payload(backend.users[uid])
                    for uid in message.mention_user_ids
                    if uid in backend.users
                ],
                "mention_roles": [str(uid) for uid in message.mention_role_ids],
                "sticker_items": [
                    {"id": str(item.id), "name": item.name, "format_type": item.format_type}
                    for item in message.stickers
                ],
                "components": message.components,
            }
        )
    }


def _poll_media(text: str | None, emoji: str | None) -> dict[str, Any]:
    media: dict[str, Any] = {"text": text}
    if emoji is not None:
        media["emoji"] = emoji_payload(emoji)
    return media


def poll_payload(poll: Poll, *, for_user: int | None = None) -> dict[str, Any]:
    counts = [
        {
            "id": answer.answer_id,
            "count": len(poll.votes.get(answer.answer_id, set())),
            "me_voted": for_user is not None and for_user in poll.votes.get(answer.answer_id, set()),
        }
        for answer in poll.answers
    ]
    return {
        "question": _poll_media(poll.question, None),
        "answers": [
            {"answer_id": answer.answer_id, "poll_media": _poll_media(answer.text, answer.emoji)}
            for answer in poll.answers
        ],
        "expiry": poll.expiry,
        "allow_multiselect": poll.allow_multiselect,
        "layout_type": poll.layout_type,
        "results": {"is_finalized": poll.finalized, "answer_counts": counts},
    }


def guild_create_payload(backend: BackendBase, guild: Guild) -> guild_types.Guild:
    return cast(
        "guild_types.Guild",
        {
            "id": str(guild.id),
            "name": guild.name,
            "owner_id": str(guild.owner_id),
            "icon": None,
            "splash": None,
            "discovery_splash": None,
            "banner": None,
            "description": guild.description,
            "widget_enabled": guild.widget_enabled,
            "widget_channel_id": str(guild.widget_channel_id)
            if guild.widget_channel_id is not None
            else None,
            "afk_channel_id": str(guild.afk_channel_id) if guild.afk_channel_id is not None else None,
            "afk_timeout": guild.afk_timeout,
            "verification_level": guild.verification_level,
            "default_message_notifications": guild.default_message_notifications,
            "explicit_content_filter": guild.explicit_content_filter,
            "mfa_level": 0,
            "premium_tier": guild.premium_tier,
            "premium_subscription_count": 0,
            "preferred_locale": guild.preferred_locale,
            "system_channel_id": str(guild.system_channel_id)
            if guild.system_channel_id is not None
            else None,
            "system_channel_flags": 0,
            "rules_channel_id": str(guild.rules_channel_id) if guild.rules_channel_id is not None else None,
            "public_updates_channel_id": (
                str(guild.public_updates_channel_id) if guild.public_updates_channel_id is not None else None
            ),
            "vanity_url_code": None,
            "application_id": None,
            "max_members": 500000,
            "max_presences": None,
            "features": list(guild.features),
            "incidents_data": incidents_data_payload(guild.incidents_data),
            "emojis": [guild_emoji_payload(backend, e) for e in guild.emojis.values()],
            "stickers": [sticker_payload(backend, s) for s in guild.stickers.values()],
            "roles": roles_payload(guild),
            "member_count": len(guild.members),
            "large": False,
            "unavailable": False,
            "joined_at": backend.now_iso(),
            "members": [member_payload(backend, guild, m) for m in guild.members.values()],
            "channels": [channel_payload(backend, backend.channels[cid]) for cid in guild.channel_ids],
            "threads": [thread_payload(backend, backend.channels[tid]) for tid in guild.thread_ids],
            "presences": [
                presence_payload(guild, user_id, presence.status)
                for user_id in guild.members
                if (presence := guild.presences.get(user_id)) is not None and presence.status is not None
            ],
            "voice_states": [
                voice_state_payload(backend, v, with_member=False) for v in guild.voice_states.values()
            ],
            "stage_instances": [],
            "guild_scheduled_events": [
                scheduled_event_payload(backend, e) for e in guild.scheduled_events.values()
            ],
            "soundboard_sounds": [
                soundboard_sound_payload(backend, sound, include_user=True) for sound in guild.sounds.values()
            ],
            "premium_progress_bar_enabled": False,
        },
    )


def incidents_data_payload(incidents: IncidentsData) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "invites_disabled_until": incidents.invites_disabled_until,
        "dms_disabled_until": incidents.dms_disabled_until,
    }
    if incidents.dm_spam_detected_at is not None:
        payload["dm_spam_detected_at"] = incidents.dm_spam_detected_at
    if incidents.raid_detected_at is not None:
        payload["raid_detected_at"] = incidents.raid_detected_at
    return payload


def guild_widget_settings_payload(guild: Guild) -> dict[str, Any]:
    return {
        "enabled": guild.widget_enabled,
        "channel_id": str(guild.widget_channel_id) if guild.widget_channel_id is not None else None,
    }


_WIDGET_MEMBER_LIMIT = 100


def guild_widget_payload(
    backend: BackendBase,
    guild: Guild,
    statuses: Mapping[int, str],
    invite: Invite | None,
) -> widget_types.Widget:
    """Build Discord's public guild widget payload from explicit seeded presence."""
    channels: list[dict[str, Any]] = []
    channel_ids: set[int] = set()
    for channel_id in guild.channel_ids:
        channel = backend.channels.get(channel_id)
        if channel is None or channel.type not in (ChannelType.VOICE, ChannelType.STAGE_VOICE):
            continue
        if not channel_visible_to_everyone(backend, channel_id):
            continue
        channel_ids.add(channel_id)
        channels.append(
            {
                "id": str(channel_id),
                "name": channel.name or "",
                "position": channel.position,
            }
        )

    online = [
        member
        for user_id, member in guild.members.items()
        if statuses.get(user_id) in ONLINE_PRESENCE_STATUSES
    ]
    online.sort(key=lambda member: member.user_id)
    members: list[dict[str, Any]] = []
    for index, member in enumerate(online[:_WIDGET_MEMBER_LIMIT]):
        user = backend.users[member.user_id]
        entry: dict[str, Any] = {
            "id": str(index),
            "username": user.name,
            "discriminator": "0000",
            "avatar": None,
            "status": statuses[member.user_id],
            "bot": user.bot,
        }
        voice = guild.voice_states.get(member.user_id)
        if voice is not None and voice.channel_id in channel_ids:
            entry.update(
                {
                    "channel_id": str(voice.channel_id),
                    "deaf": voice.deaf,
                    "mute": voice.mute,
                    "self_deaf": voice.self_deaf,
                    "self_mute": voice.self_mute,
                    "suppress": voice.suppress,
                }
            )
        members.append(entry)

    return cast(
        "widget_types.Widget",
        {
            "id": str(guild.id),
            "name": guild.name,
            "instant_invite": (f"https://discord.com/invite/{invite.code}" if invite is not None else None),
            "channels": channels,
            "members": members,
            "presence_count": len(online),
        },
    )


def integration_payload(backend: BackendBase, integration: Integration) -> integration_types.Integration:
    payload: dict[str, Any] = {
        "id": str(integration.id),
        "name": integration.name,
        "type": integration.type,
        "enabled": integration.enabled,
        "account": {
            "id": integration.account.id,
            "name": integration.account.name,
        },
    }
    if integration.user_id is not None and integration.user_id in backend.users:
        payload["user"] = user_payload(backend.users[integration.user_id])
    if integration.scopes is not None:
        payload["scopes"] = list(integration.scopes)
    if integration.type == "discord":
        application = integration.application
        if application is not None:
            application_payload: dict[str, Any] = {
                "id": str(application.id),
                "name": application.name,
                "icon": application.icon,
                "description": application.description,
                # Pycord's IntegrationApplication parser reads this key even
                # though current Discord docs no longer list it.
                "summary": application.summary,
            }
            if application.bot_id is not None and application.bot_id in backend.users:
                application_payload["bot"] = user_payload(backend.users[application.bot_id])
            payload["application"] = application_payload
    else:
        for key in (
            "syncing",
            "enable_emoticons",
            "expire_behavior",
            "expire_grace_period",
            "synced_at",
            "subscriber_count",
            "revoked",
        ):
            value = getattr(integration, key)
            if value is not None:
                payload[key] = value
        if integration.role_id is not None:
            payload["role_id"] = str(integration.role_id)
    return cast("integration_types.Integration", payload)


def integration_partial_payload(integration: Integration) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": str(integration.id),
        "name": integration.name,
        "type": integration.type,
        "account": {
            "id": integration.account.id,
            "name": integration.account.name,
        },
    }
    if integration.application is not None:
        payload["application_id"] = str(integration.application.id)
    return payload


def onboarding_prompt_option_payload(
    option: OnboardingPromptOption,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": str(option.id),
        "channel_ids": [str(channel_id) for channel_id in option.channel_ids],
        "role_ids": [str(role_id) for role_id in option.role_ids],
        "title": option.title,
        "description": option.description,
    }
    if option.emoji_id is not None or option.emoji_name is not None:
        payload["emoji"] = {
            "id": str(option.emoji_id) if option.emoji_id is not None else None,
            "name": option.emoji_name,
            "animated": option.emoji_animated,
        }
        if option.emoji_id is not None:
            payload["emoji_id"] = str(option.emoji_id)
        if option.emoji_name is not None:
            payload["emoji_name"] = option.emoji_name
        payload["emoji_animated"] = option.emoji_animated
    return payload


def onboarding_prompt_payload(prompt: OnboardingPrompt) -> dict[str, Any]:
    return {
        "id": str(prompt.id),
        "type": prompt.type,
        "options": [onboarding_prompt_option_payload(option) for option in prompt.options],
        "title": prompt.title,
        "single_select": prompt.single_select,
        "required": prompt.required,
        "in_onboarding": prompt.in_onboarding,
    }


def onboarding_payload(guild: Guild) -> onboarding_types.Onboarding:
    onboarding: Onboarding = guild.onboarding
    return cast(
        "onboarding_types.Onboarding",
        {
            "guild_id": str(guild.id),
            "prompts": [onboarding_prompt_payload(prompt) for prompt in onboarding.prompts],
            "default_channel_ids": [str(channel_id) for channel_id in onboarding.default_channel_ids],
            "enabled": onboarding.enabled,
            "mode": onboarding.mode,
        },
    )


def guild_template_payload(backend: BackendBase, template: GuildTemplate) -> dict[str, Any]:
    creator = backend.users.get(template.creator_id)
    is_dirty = cast("Backend", backend).guild_template_is_dirty(template)
    return {
        "code": template.code,
        "name": template.name,
        "description": template.description,
        "usage_count": template.usage_count,
        "creator_id": str(template.creator_id),
        "creator": user_payload(creator) if creator is not None else None,
        "created_at": template.created_at,
        "updated_at": template.updated_at,
        "source_guild_id": str(template.guild_id),
        "serialized_source_guild": deepcopy(template.snapshot),
        "is_dirty": is_dirty,
    }


def soundboard_sound_payload(
    backend: BackendBase,
    sound: SoundboardSound,
    *,
    include_user: bool = False,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "name": sound.name,
        "sound_id": str(sound.id),
        "volume": sound.volume,
        "emoji_id": str(sound.emoji_id) if sound.emoji_id is not None else None,
        "emoji_name": sound.emoji_name,
        "available": sound.available,
    }
    if sound.guild_id is not None:
        payload["guild_id"] = str(sound.guild_id)
    if include_user and sound.user_id is not None and sound.user_id in backend.users:
        payload["user"] = user_payload(backend.users[sound.user_id])
    return payload


def voice_channel_effect_sound_payload(
    backend: BackendBase, channel: Channel, sound: SoundboardSound, user_id: int
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "channel_id": str(channel.id),
        "guild_id": str(channel.guild_id),
        "user_id": str(user_id),
        "sound_id": str(sound.id),
        "sound_volume": sound.volume,
        "animation_type": 1,
        "animation_id": 0,
    }
    if sound.emoji_id is not None or sound.emoji_name is not None:
        guild = backend.guilds.get(sound.guild_id) if sound.guild_id is not None else None
        emoji = guild.emojis.get(sound.emoji_id) if guild is not None and sound.emoji_id else None
        payload["emoji"] = {
            "id": str(sound.emoji_id) if sound.emoji_id is not None else None,
            "name": emoji.name if emoji is not None else sound.emoji_name,
            "animated": emoji.animated if emoji is not None else False,
        }
    return payload


def welcome_screen_payload(screen: WelcomeScreen) -> welcome_screen_types.WelcomeScreen:
    return cast(
        "welcome_screen_types.WelcomeScreen",
        {
            "description": screen.description,
            "welcome_channels": [
                {
                    "channel_id": str(channel.channel_id),
                    "description": channel.description,
                    "emoji_id": str(channel.emoji_id) if channel.emoji_id is not None else None,
                    "emoji_name": channel.emoji_name,
                }
                for channel in screen.welcome_channels
            ],
        },
    )


def webhook_payload(backend: BackendBase, webhook: Webhook, *, include_token: bool = True) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": str(webhook.id),
        "type": 1,
        "channel_id": str(webhook.channel_id),
        "guild_id": str(webhook.guild_id) if webhook.guild_id else None,
        "name": webhook.name,
        "avatar": None,
        "application_id": None,
        "user": user_payload(backend.users[webhook.creator_id]),
    }
    if include_token:
        payload["token"] = webhook.token
    return payload


def audit_log_entry_payload(entry: AuditLogEntry) -> dict[str, Any]:
    return {
        "id": str(entry.id),
        "action_type": entry.action_type,
        "user_id": str(entry.user_id),
        "target_id": str(entry.target_id) if entry.target_id is not None else None,
        "reason": entry.reason,
        "changes": list(entry.changes),
        "options": dict(entry.options) or None,
    }


def audit_log_payload(backend: BackendBase, entries: list[AuditLogEntry]) -> dict[str, Any]:
    """A GET /audit-logs response: entries (newest first) plus referenced users."""
    user_ids: set[int] = set()
    integrations: list[dict[str, Any]] = []
    seen_integrations: set[str] = set()
    for entry in entries:
        user_ids.add(entry.user_id)
        if entry.target_id is not None and entry.target_id in backend.users:
            user_ids.add(entry.target_id)
        for integration in entry.integrations:
            integration_id = integration.get("id")
            if isinstance(integration_id, str) and integration_id not in seen_integrations:
                seen_integrations.add(integration_id)
                integrations.append(dict(integration))
    return {
        "audit_log_entries": [audit_log_entry_payload(e) for e in reversed(entries)],
        "users": [user_payload(backend.users[uid]) for uid in user_ids if uid in backend.users],
        "integrations": integrations,
        "webhooks": [],
        "threads": [],
        "application_commands": [],
        "auto_moderation_rules": [],
        "guild_scheduled_events": [],
    }


def scheduled_event_payload(backend: BackendBase, event: ScheduledEvent) -> dict[str, Any]:
    return {
        "id": str(event.id),
        "guild_id": str(event.guild_id),
        "channel_id": str(event.channel_id) if event.channel_id is not None else None,
        "creator_id": str(event.creator_id),
        "name": event.name,
        "description": event.description,
        "scheduled_start_time": event.scheduled_start_time,
        "scheduled_end_time": event.scheduled_end_time,
        "privacy_level": event.privacy_level,
        "status": event.status,
        "entity_type": event.entity_type,
        "entity_id": None,
        "entity_metadata": event.entity_metadata,
        "creator": user_payload(backend.users[event.creator_id])
        if event.creator_id in backend.users
        else None,
        "user_count": len(event.user_ids),
        "image": None,
    }


def voice_state_payload(
    backend: BackendBase, state: VoiceState, *, with_member: bool = True
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "guild_id": str(state.guild_id),
        "channel_id": str(state.channel_id) if state.channel_id is not None else None,
        "user_id": str(state.user_id),
        "session_id": state.session_id,
        "deaf": state.deaf,
        "mute": state.mute,
        "self_deaf": state.self_deaf,
        "self_mute": state.self_mute,
        "self_stream": state.self_stream,
        "self_video": state.self_video,
        "suppress": state.suppress,
        "request_to_speak_timestamp": state.request_to_speak_timestamp,
    }
    guild = backend.guilds.get(state.guild_id)
    if with_member and guild is not None and state.user_id in guild.members:
        payload["member"] = member_payload(backend, guild, guild.members[state.user_id])
    return payload


def invite_payload(backend: BackendBase, invite: Invite, *, with_inviter: bool = True) -> dict[str, Any]:
    channel = backend.channels.get(invite.channel_id)
    payload: dict[str, Any] = {
        "code": invite.code,
        "guild_id": str(invite.guild_id),
        "channel_id": str(invite.channel_id),
        "channel": {
            "id": str(invite.channel_id),
            "name": channel.name if channel else None,
            "type": channel.type if channel else 0,
        },
        "created_at": invite.created_at,
        "uses": invite.uses,
        "max_uses": invite.max_uses,
        "max_age": invite.max_age,
        "temporary": invite.temporary,
        "expires_at": invite.expires_at,
    }
    if with_inviter and invite.inviter_id in backend.users:
        payload["inviter"] = user_payload(backend.users[invite.inviter_id])
    return payload


def invite_target_users_csv(user_ids: list[int]) -> bytes:
    """Return Discord's standardized ``user_id`` CSV payload as bytes."""

    return ("\n".join(["user_id", *(str(user_id) for user_id in user_ids)]) + "\n").encode("utf-8")


def invite_target_users_job_payload(job: InviteTargetUsersJob) -> dict[str, Any]:
    return {
        "status": job.status,
        "total_users": job.total_users,
        "processed_users": job.processed_users,
        "created_at": job.created_at,
        "completed_at": job.completed_at,
        "error_message": job.error_message,
    }


def guild_emoji_payload(backend: BackendBase, emoji: GuildEmoji) -> dict[str, Any]:
    return {
        "id": str(emoji.id),
        "name": emoji.name,
        "roles": [str(r) for r in emoji.role_ids],
        "user": user_payload(backend.users[emoji.user_id]) if emoji.user_id in backend.users else None,
        "require_colons": True,
        "managed": emoji.managed,
        "animated": emoji.animated,
        "available": emoji.available,
    }


def stage_instance_payload(instance: StageInstance) -> dict[str, Any]:
    return {
        "id": str(instance.id),
        "guild_id": str(instance.guild_id),
        "channel_id": str(instance.channel_id),
        "topic": instance.topic,
        "privacy_level": instance.privacy_level,
        "discoverable_disabled": instance.discoverable_disabled,
        "guild_scheduled_event_id": (
            str(instance.scheduled_event_id) if instance.scheduled_event_id else None
        ),
    }


def sticker_payload(backend: BackendBase, sticker: Sticker) -> dict[str, Any]:
    return {
        "id": str(sticker.id),
        "name": sticker.name,
        "description": sticker.description,
        "tags": sticker.tags,
        "type": 2,  # GUILD
        "format_type": sticker.format_type,
        "guild_id": str(sticker.guild_id),
        "available": sticker.available,
        "url": sticker.url or sticker_url(sticker.id, sticker.format_type),
        "user": user_payload(backend.users[sticker.user_id]) if sticker.user_id in backend.users else None,
    }


def standard_sticker_payload(sticker: StandardSticker) -> Any:
    payload: dict[str, Any] = {
        "id": str(sticker.id),
        "name": sticker.name,
        "description": sticker.description,
        "tags": sticker.tags,
        "type": 1,
        "format_type": sticker.format_type,
        "pack_id": str(sticker.pack_id),
    }
    if sticker.sort_value is not None:
        payload["sort_value"] = sticker.sort_value
    return cast("sticker_types.StandardSticker", payload)


def sticker_pack_payload(pack: StickerPack) -> Any:
    payload: dict[str, Any] = {
        "id": str(pack.id),
        "stickers": [standard_sticker_payload(sticker) for sticker in pack.stickers],
        "name": pack.name,
        "sku_id": str(pack.sku_id),
        "description": pack.description,
    }
    if pack.cover_sticker_id is not None:
        payload["cover_sticker_id"] = str(pack.cover_sticker_id)
    if pack.banner_asset_id is not None:
        payload["banner_asset_id"] = str(pack.banner_asset_id)
    return cast("sticker_types.StickerPack", payload)


def auto_mod_rule_payload(backend: BackendBase, rule: AutoModRule) -> dict[str, Any]:
    return deepcopy(
        {
            "id": str(rule.id),
            "guild_id": str(rule.guild_id),
            "name": rule.name,
            "creator_id": str(rule.creator_id),
            "event_type": rule.event_type,
            "trigger_type": rule.trigger_type,
            "trigger_metadata": rule.trigger_metadata,
            "actions": rule.actions,
            "enabled": rule.enabled,
            "exempt_roles": [str(r) for r in rule.exempt_roles],
            "exempt_channels": [str(c) for c in rule.exempt_channels],
        }
    )
