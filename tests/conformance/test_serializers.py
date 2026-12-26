"""Read-projection conformance: every serializer payload must parse through
Pycord's *real* model constructors.

Serializers are annotated with ``discord.types`` TypedDicts, but those are a
static promise only — ``cast()`` silences them, so a payload that omits a
required key or stubs the wrong shape still type-checks. This suite proves the
promise at runtime by feeding each payload to the actual Pycord parser the
user's bot would use. If Pycord's own constructor accepts it, the shape is
honest; a missing/renamed key surfaces as a real ``KeyError``/``ValueError``.

``discord.Guild(data=guild_create_payload(...))`` recursively constructs
members, channels, threads, roles, emojis, stickers, voice states, scheduled
events and stage instances, so one parse exercises most nested serializers; the
remaining top-level objects are parsed individually below.
"""

from __future__ import annotations

from datetime import timedelta

import discord

from mockcord import _sdk_internals
from mockcord.backend import serializers as S
from mockcord.backend.models import (
    InstallParams,
    IntegrationApplication,
    IntegrationTypeConfig,
    OnboardingPrompt,
    OnboardingPromptOption,
    Poll,
    PollAnswer,
)
from mockcord.enums import ChannelType


async def _populate(backend, gid):
    """Create one of (nearly) everything in ``gid`` and return a handle bag."""
    user = backend.make_user("alice")
    backend.add_member(gid, user.id)
    text = backend.create_channel(gid, "general", type=ChannelType.TEXT)
    voice = backend.create_channel(gid, "Voice", type=ChannelType.VOICE)
    backend.create_channel(gid, "Category", type=ChannelType.CATEGORY)
    forum = backend.create_channel(gid, "forum", type=ChannelType.FORUM)
    stage = backend.create_channel(gid, "Stage", type=ChannelType.STAGE_VOICE)
    role = backend.create_role(gid, "Mods", permissions=0)
    emoji = backend.create_emoji(gid, "smile", user.id)
    sticker = backend.create_sticker(gid, "sticky", user.id, tags="smile")
    message = backend.create_message(text.id, user.id, "hi")
    thread = backend.create_thread(text.id, "thread", user.id)
    rule = backend.create_auto_mod_rule(
        gid,
        user.id,
        {
            "name": "no-spam",
            "event_type": 1,
            "trigger_type": 1,
            "trigger_metadata": {"keyword_filter": ["badword"]},
            "actions": [{"type": 1, "metadata": {}}],
        },
    )
    event = backend.create_scheduled_event(
        gid,
        name="Launch",
        entity_type=2,
        scheduled_start_time=backend.iso_after(3600),
        channel_id=voice.id,
        creator_id=user.id,
    )
    invite = backend.create_invite(text.id, user.id)
    template = backend.create_guild_template(
        gid, name="base template", description="snapshot", creator_id=user.id
    )
    integration = backend.seed_integration(
        gid,
        "Integration Bot",
        type="discord",
        account_id="integration-account",
        account_name="integration-account-name",
        user_id=user.id,
        scopes=["bot", "applications.commands"],
        application=IntegrationApplication(
            id=backend.application_id,
            name="Integration Bot",
            icon=None,
            description="Explicit fixture application",
            summary="Pycord parser field",
            bot_id=backend.bot_user.id,
        ),
    )
    stream_integration = backend.seed_integration(
        gid,
        "Twitch",
        type="twitch",
        account_id="1234567",
        account_name="streamer",
        enabled=False,
        user_id=user.id,
        syncing=True,
        role_id=role.id,
        enable_emoticons=True,
        expire_behavior=0,
        expire_grace_period=7,
        synced_at=backend.now_iso(),
        subscriber_count=4,
        revoked=False,
    )
    backend.edit_guild_onboarding(
        gid,
        {
            "prompts": [
                OnboardingPrompt(
                    id=101,
                    type=0,
                    title="Question",
                    options=[
                        OnboardingPromptOption(
                            id=202,
                            title="Option",
                            description="Choose",
                            channel_ids=[text.id],
                            role_ids=[role.id],
                            emoji_id=emoji.id,
                            emoji_name=emoji.name,
                            emoji_animated=emoji.animated,
                        )
                    ],
                    single_select=False,
                    required=True,
                    in_onboarding=True,
                )
            ],
            "default_channel_ids": [text.id],
            "enabled": False,
            "mode": 1,
        },
    )
    backend.edit_guild_incident_actions(
        gid,
        {
            "invites_disabled_until": backend.iso_after(3600),
            "dms_disabled_until": None,
        },
    )
    backend.edit_application(
        {
            "description": "Test application",
            "tags": ["tools"],
            "terms_of_service_url": "https://example.com/terms",
            "privacy_policy_url": "https://example.com/privacy",
            "interactions_endpoint_url": "https://example.com/interactions",
            "role_connections_verification_url": "https://example.com/verify",
            "custom_install_url": "https://example.com/install",
            "event_webhooks_url": "https://example.com/events",
            "event_webhooks_status": 2,
            "event_webhooks_types": ["APPLICATION_AUTHORIZED"],
            "install_params": InstallParams(["bot", "applications.commands"], "2048"),
            "integration_types_config": {
                "0": IntegrationTypeConfig(InstallParams(["bot"], "8")),
                "1": IntegrationTypeConfig(None),
            },
            "flags": 1 << 19,
        }
    )
    sku = backend.create_sku("Premium")
    subscription = backend.seed_subscription(
        sku.id,
        user_id=user.id,
        current_period_start=backend.clock.now(),
        current_period_end=backend.clock.now() + timedelta(days=30),
    )
    backend.set_voice_state(gid, user.id, voice.id)
    voice_state = backend.get_guild(gid).voice_states[user.id]
    guild = backend.get_guild(gid)
    for member_id in guild.members:
        backend.seed_presence(gid, member_id, "offline")
    backend.seed_presence(gid, user.id, "online")
    backend.edit_guild_widget(gid, {"widget_enabled": True, "widget_channel_id": voice.id})
    webhook = backend.create_webhook(text.id, "hook", user.id)
    instance = backend.create_stage_instance(stage.id, "Topic")
    poll = Poll(
        question="Pizza?",
        answers=[PollAnswer(1, "Yes"), PollAnswer(2, "No")],
        expiry=backend.iso_after(3600),
    )
    poll_msg = backend.create_message(text.id, user.id, "vote", poll=poll)
    return {
        "user": user,
        "text": text,
        "voice": voice,
        "forum": forum,
        "role": role,
        "emoji": emoji,
        "sticker": sticker,
        "message": message,
        "thread": thread,
        "rule": rule,
        "event": event,
        "invite": invite,
        "template": template,
        "integration": integration,
        "stream_integration": stream_integration,
        "subscription": subscription,
        "voice_state": voice_state,
        "webhook": webhook,
        "instance": instance,
        "poll_msg": poll_msg,
    }


async def test_serializers_parse_through_real_pycord(env):
    """Each serializer's payload is accepted by Pycord's real parser."""
    backend = env.backend
    state = _sdk_internals.get_state(env.bot)
    gid = env.guild.id
    bag = await _populate(backend, gid)
    bg = backend.get_guild(gid)

    # The big one: a full GUILD_CREATE payload recursively constructs members,
    # channels, threads, roles, emojis, stickers, voice states, scheduled events
    # and stage instances — validating all of those serializers at once.
    sdk_guild = discord.Guild(data=S.guild_create_payload(backend, bg), state=state)
    assert sdk_guild.id == gid
    assert {c.name for c in sdk_guild.channels} >= {"general", "Voice", "Category", "forum", "Stage"}
    assert sdk_guild.get_role(bag["role"].id) is not None
    assert sdk_guild.get_member(bag["user"].id) is not None
    assert len(sdk_guild.emojis) >= 1 and len(sdk_guild.stickers) >= 1
    assert len(sdk_guild.scheduled_events) >= 1
    assert sdk_guild.incidents_data is not None
    assert sdk_guild.incidents_data.invites_disabled_until is not None

    sdk_member = sdk_guild.get_member(bag["user"].id)
    text_channel = sdk_guild.get_channel(bag["text"].id)
    assert sdk_member is not None
    assert sdk_member.status is discord.Status.online
    assert sdk_member.activities == ()

    # Top-level serializers not (fully) covered by the guild payload above. Each
    # thunk must construct the real Pycord model without raising.
    cases = {
        "user_payload": lambda: discord.User(state=state, data=S.user_payload(bag["user"])),
        "role_payload": lambda: discord.Role(guild=sdk_guild, state=state, data=S.role_payload(bag["role"])),
        "member_payload": lambda: discord.Member(
            data=S.member_payload(backend, bg, bg.members[bag["user"].id]),
            guild=sdk_guild,
            state=state,
        ),
        "message_payload": lambda: discord.Message(
            state=state, channel=text_channel, data=S.message_payload(backend, bag["message"])
        ),
        "message_payload(poll)": lambda: discord.Message(
            state=state, channel=text_channel, data=S.message_payload(backend, bag["poll_msg"])
        ),
        "thread_payload": lambda: discord.Thread(
            guild=sdk_guild, state=state, data=S.thread_payload(backend, bag["thread"])
        ),
        "guild_emoji_payload": lambda: discord.Emoji(
            guild=sdk_guild, state=state, data=S.guild_emoji_payload(backend, bag["emoji"])
        ),
        "sticker_payload": lambda: discord.GuildSticker(
            state=state, data=S.sticker_payload(backend, bag["sticker"])
        ),
        "scheduled_event_payload": lambda: discord.ScheduledEvent(
            state=state,
            data=S.scheduled_event_payload(backend, bag["event"]),
            guild=sdk_guild,
            creator=sdk_member,
        ),
        "auto_mod_rule_payload": lambda: discord.AutoModRule(
            data=S.auto_mod_rule_payload(backend, bag["rule"]), state=state
        ),
        "voice_state_payload": lambda: discord.VoiceState(
            data=S.voice_state_payload(backend, bag["voice_state"]), channel=None
        ),
        "webhook_payload": lambda: discord.Webhook.from_state(
            data=S.webhook_payload(backend, bag["webhook"]), state=state
        ),
        "invite_payload": lambda: discord.Invite.from_incomplete(
            state=state, data=S.invite_payload(backend, bag["invite"])
        ),
        "stage_instance_payload": lambda: discord.StageInstance(
            state=state, guild=sdk_guild, data=S.stage_instance_payload(bag["instance"])
        ),
        "guild_template_payload": lambda: discord.Template(
            state=state, data=S.guild_template_payload(backend, bag["template"])
        ),
        "onboarding_payload": lambda: discord.Onboarding(data=S.onboarding_payload(bg), guild=sdk_guild),
        "application_payload": lambda: discord.AppInfo(
            state=state, data=S.application_payload(backend, backend.application)
        ),
        "integration_payload(discord)": lambda: discord.BotIntegration(
            data=S.integration_payload(backend, bag["integration"]), guild=sdk_guild
        ),
        "integration_payload(twitch)": lambda: discord.StreamIntegration(
            data=S.integration_payload(backend, bag["stream_integration"]), guild=sdk_guild
        ),
        "subscription_payload": lambda: discord.Subscription(
            state=state, data=S.subscription_payload(bag["subscription"])
        ),
        "guild_widget_payload": lambda: discord.Widget(
            state=state,
            data=S.guild_widget_payload(
                backend,
                bg,
                backend.complete_presence_statuses(gid),
                backend.ensure_widget_invite(bg),
            ),
        ),
    }
    failures = []
    for label, thunk in cases.items():
        try:
            model = thunk()
            assert model is not None
        except Exception as exc:  # collect every failure and report them together
            failures.append(f"{label}: {type(exc).__name__}: {exc}")

    # The poll rides along on its message; prove it actually parsed.
    poll_model = discord.Message(
        state=state, channel=text_channel, data=S.message_payload(backend, bag["poll_msg"])
    )
    if poll_model.poll is None:
        failures.append("poll_payload: message.poll did not parse from the payload")

    assert sdk_member is not None
    assert not failures, "serializers rejected by Pycord's real parsers:\n" + "\n".join(failures)
