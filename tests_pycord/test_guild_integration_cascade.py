import discord
import pytest
from discord.http import Route

import mockcord

INTEGRATION_ROUTE = "/guilds/{guild_id}/integrations/{integration_id}"
WEBHOOK_TOKEN_ROUTE = "/webhooks/{webhook_id}/{token}"


async def _delete_integration(bot, guild_id, integration_id, *, reason=None):
    return await bot.http.request(
        Route(
            "DELETE",
            INTEGRATION_ROUTE,
            guild_id=guild_id,
            integration_id=integration_id,
        ),
        reason=reason,
    )


def _deny_manage_guild(env, guild_id):
    mask = ~discord.Permissions(manage_guild=True).value
    for role in env.backend.get_guild(guild_id).roles.values():
        role.permissions &= mask


def _seed_discord(guild, *, name="Helper", **overrides):
    options = {
        "type": "discord",
        "account_id": "900000000000000001",
        "account_name": "helper-account",
        "application_id": 900000000000000002,
        "application_name": "Helper App",
        "application_description": "Helper application",
    }
    options.update(overrides)
    return guild.seed_integration(name, **options)


def _seed_twitch(guild, *, name="Twitch", role=None, **overrides):
    options = {
        "type": "twitch",
        "account_id": "1234567",
        "account_name": "streamer-account",
        "syncing": False,
        "role": role,
        "enable_emoticons": True,
        "expire_behavior": 0,
        "expire_grace_period": 7,
        "synced_at": "2026-01-01T00:00:00+00:00",
        "subscriber_count": 3,
        "revoked": False,
    }
    options.update(overrides)
    return guild.seed_integration(name, **options)


def _gateway_events(env, start=0):
    return [(name, payload) for kind, name, payload in env.backend.transcript[start:] if kind == "GATEWAY"]


async def test_pycord_integration_delete_cascades_explicit_webhooks_and_bot():
    bot = discord.Bot(intents=discord.Intents.all())
    raw_deletes = []

    @bot.listen("on_raw_integration_delete")
    async def on_raw_integration_delete(event):
        raw_deletes.append(event)

    async with mockcord.run(bot) as env:
        guild = env.create_guild("Primary")
        other = env.create_guild("Secondary")
        channel = guild.create_text_channel("general")
        second_channel = guild.create_text_channel("announcements")
        other_channel = other.create_text_channel("other")
        helper = env.create_user("HelperBot", bot=True)
        other_bot = env.create_user("OtherBot", bot=True)
        linker = env.create_user("linker")
        role = guild.create_role("Subscribers")
        guild.add_member(linker, roles=[role])
        guild.add_member(helper)
        guild.add_member(other_bot)
        other.add_member(helper)
        integration = _seed_discord(
            guild,
            user=linker,
            application_bot=helper,
        )
        other_integration = _seed_discord(
            guild,
            name="Other",
            application_id=900000000000000003,
            application_bot=other_bot,
        )
        foreign_integration = _seed_discord(other, name="Foreign", application_bot=helper)
        owned_first = guild.create_webhook(channel, "Owned First", integration=integration)
        owned_second = guild.create_webhook(
            second_channel,
            "Owned Second",
            integration_id=integration.id,
        )
        owned_later = guild.create_webhook(channel, "Owned Later")
        guild.link_webhook(owned_later, integration)
        plain = guild.create_webhook(channel, "Plain")
        other_owned = guild.create_webhook(channel, "Other Owned", integration=other_integration)
        foreign_owned = other.create_webhook(other_channel, "Foreign Owned", integration=foreign_integration)
        await env.settle()
        transcripts_before = len(env.backend.transcript)
        tokens = {
            hook.id: env.backend.webhooks[hook.id].token
            for hook in (owned_first, owned_second, owned_later, plain)
        }
        role_ids = set(env.backend.get_guild(guild.id).roles)
        channel_ids = set(env.backend.get_guild(guild.id).channel_ids)

        cached = bot.get_guild(guild.id)
        model = next(item for item in await cached.integrations() if item.id == integration.id)
        assert await model.delete(reason="uninstall Helper") is None
        await env.settle()

        assert len(raw_deletes) == 1
        assert raw_deletes[0].integration_id == integration.id
        assert raw_deletes[0].guild_id == guild.id

        backend = env.backend
        backend_guild = backend.get_guild(guild.id)
        assert integration.id not in backend_guild.integrations
        assert other_integration.id in backend_guild.integrations
        assert foreign_integration.id in backend.get_guild(other.id).integrations
        assert owned_first.id not in backend.webhooks
        assert owned_second.id not in backend.webhooks
        assert owned_later.id not in backend.webhooks
        assert tokens[owned_first.id] not in backend.webhook_tokens
        assert tokens[owned_second.id] not in backend.webhook_tokens
        assert tokens[owned_later.id] not in backend.webhook_tokens
        assert plain.id in backend.webhooks
        assert tokens[plain.id] in backend.webhook_tokens
        assert other_owned.id in backend.webhooks
        assert foreign_owned.id in backend.webhooks

        assert helper.id not in backend_guild.members
        assert helper.id in backend.get_guild(other.id).members
        assert helper.id in backend.users
        assert other_bot.id in backend_guild.members
        assert linker.id in backend_guild.members
        assert backend_guild.members[linker.id].role_ids == [role.id]
        assert set(backend_guild.roles) == role_ids
        assert set(backend_guild.channel_ids) == channel_ids
        assert role.id in backend_guild.roles

        events = _gateway_events(env, transcripts_before)
        webhook_updates = [
            payload
            for name, payload in events
            if name == "WEBHOOKS_UPDATE" and payload.get("guild_id") == str(guild.id)
        ]
        assert webhook_updates == [
            {"channel_id": str(channel.id), "guild_id": str(guild.id)},
            {"channel_id": str(second_channel.id), "guild_id": str(guild.id)},
            {"channel_id": str(channel.id), "guild_id": str(guild.id)},
        ]
        assert not [
            payload
            for name, payload in events
            if name == "WEBHOOKS_UPDATE" and payload.get("guild_id") == str(other.id)
        ]
        member_removes = [payload for name, payload in events if name == "GUILD_MEMBER_REMOVE"]
        assert len(member_removes) == 1
        assert member_removes[0]["guild_id"] == str(guild.id)
        assert member_removes[0]["user"]["id"] == str(helper.id)
        integration_events = [
            (name, payload)
            for name, payload in events
            if name in {"INTEGRATION_DELETE", "GUILD_INTEGRATIONS_UPDATE"}
        ]
        assert integration_events == [
            (
                "INTEGRATION_DELETE",
                {
                    "id": str(integration.id),
                    "guild_id": str(guild.id),
                    "application_id": "900000000000000002",
                },
            ),
            ("GUILD_INTEGRATIONS_UPDATE", {"guild_id": str(guild.id)}),
        ]
        notification_names = [
            name
            for name, _payload in events
            if name
            in {
                "WEBHOOKS_UPDATE",
                "GUILD_MEMBER_REMOVE",
                "INTEGRATION_DELETE",
                "GUILD_INTEGRATIONS_UPDATE",
            }
        ]
        assert notification_names == [
            "WEBHOOKS_UPDATE",
            "WEBHOOKS_UPDATE",
            "WEBHOOKS_UPDATE",
            "GUILD_MEMBER_REMOVE",
            "INTEGRATION_DELETE",
            "GUILD_INTEGRATIONS_UPDATE",
        ]

        entries = backend_guild.audit_log_entries
        assert len(entries) == 1
        entry = entries[0]
        assert entry.action_type == discord.AuditLogAction.integration_delete.value
        assert entry.target_id == integration.id
        assert entry.reason == "uninstall Helper"
        assert entry.integrations == [
            {
                "id": str(integration.id),
                "name": "Helper",
                "type": "discord",
                "account": {"id": "900000000000000001", "name": "helper-account"},
                "application_id": "900000000000000002",
            }
        ]
        assert backend.get_guild(other.id).audit_log_entries == []

        with pytest.raises(discord.NotFound) as error:
            await bot.http.request(
                Route(
                    "GET",
                    WEBHOOK_TOKEN_ROUTE,
                    webhook_id=owned_first.id,
                    token=tokens[owned_first.id],
                )
            )
        assert error.value.status == 404
        assert error.value.code == 10015
        fetched = await bot.http.request(
            Route("GET", WEBHOOK_TOKEN_ROUTE, webhook_id=plain.id, token=tokens[plain.id])
        )
        assert fetched["id"] == str(plain.id)

        assert bot.get_guild(guild.id).get_member(helper.id) is None
        assert bot.get_guild(other.id).get_member(helper.id) is not None
        assert [item.id for item in await bot.get_guild(guild.id).integrations()] == [other_integration.id]

        with pytest.raises(discord.NotFound) as error:
            await bot.http.delete_integration(guild.id, integration.id)
        assert error.value.code == 10005
        await env.settle()
        assert len(backend.get_guild(guild.id).audit_log_entries) == 1


async def test_pycord_webhook_ownership_fixture_validation_is_atomic():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Primary")
        other = env.create_guild("Secondary")
        channel = guild.create_text_channel("general")
        other_channel = other.create_text_channel("other")
        integration = _seed_discord(guild)
        same_guild_other = _seed_discord(guild, name="Same Guild Other")
        foreign_integration = _seed_discord(other, name="Foreign")
        local_hook = guild.create_webhook(channel, "Local")
        foreign_hook = other.create_webhook(other_channel, "Foreign")
        await env.settle()
        backend = env.backend
        webhook_ids = set(backend.webhooks)
        token_map = dict(backend.webhook_tokens)
        user_ids = set(backend.users)

        with pytest.raises(mockcord.SetupError):
            guild.create_webhook(channel, "Invalid", integration=foreign_integration)
        with pytest.raises(mockcord.SetupError):
            guild.create_webhook(channel, "Invalid", integration=foreign_integration.id)
        with pytest.raises(mockcord.SetupError):
            guild.create_webhook(channel, "Invalid", integration=999999999999999999)
        with pytest.raises(mockcord.SetupError):
            guild.create_webhook(channel, "Invalid", integration=True)
        with pytest.raises(mockcord.SetupError):
            guild.create_webhook(channel, "Invalid", integration=0)
        with pytest.raises(mockcord.SetupError):
            guild.create_webhook(channel, "Invalid", integration="missing")
        with pytest.raises(mockcord.SetupError):
            guild.create_webhook(
                channel,
                "Invalid",
                integration=integration,
                integration_id=integration.id,
            )
        with pytest.raises(mockcord.SetupError):
            guild.link_webhook(local_hook, foreign_integration)
        with pytest.raises(mockcord.SetupError):
            guild.link_webhook(local_hook, foreign_integration.id)
        with pytest.raises(mockcord.SetupError):
            guild.link_webhook(local_hook, 999999999999999999)
        with pytest.raises(mockcord.SetupError):
            guild.link_webhook(local_hook, True)
        with pytest.raises(mockcord.SetupError):
            guild.link_webhook(foreign_hook, integration)
        with pytest.raises(mockcord.SetupError):
            other.link_webhook(local_hook, foreign_integration)
        assert set(backend.webhooks) == webhook_ids
        assert backend.webhook_tokens == token_map
        assert set(backend.users) == user_ids
        assert local_hook.integration_id is None
        assert backend.webhooks[local_hook.id].integration_id is None

        guild.link_webhook(local_hook, integration)
        assert local_hook.integration_id == integration.id
        assert backend.webhooks[local_hook.id].integration_id == integration.id
        with pytest.raises(mockcord.SetupError):
            guild.link_webhook(local_hook, same_guild_other)
        assert local_hook.integration_id == integration.id
        guild.link_webhook(local_hook, integration.id)
        assert local_hook.integration_id == integration.id

        owned = guild.create_webhook(channel, "Owned", integration=integration.id)
        assert owned.integration_id == integration.id
        assert backend.webhooks[owned.id].integration_id == integration.id
        by_id = guild.create_webhook(channel, "Linked By Id")
        guild.link_webhook(by_id.id, integration)
        assert by_id.integration_id == integration.id
        with pytest.raises(mockcord.SetupError):
            backend.create_webhook(
                channel.id,
                "Backend Invalid",
                backend.bot_user.id,
                integration_id=foreign_integration.id,
            )
        assert owned.id in backend.webhooks
        assert by_id.id in backend.webhooks
        assert len(backend.webhooks) == len(webhook_ids) + 2


async def test_pycord_integration_delete_cascade_is_atomic_on_errors_and_permissions():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Primary")
        other = env.create_guild("Secondary")
        channel = guild.create_text_channel("general")
        other_channel = other.create_text_channel("other")
        helper = env.create_user("HelperBot", bot=True)
        guild.add_member(helper)
        other.add_member(helper)
        integration = _seed_discord(guild, application_bot=helper)
        foreign_integration = _seed_discord(other, name="Foreign", application_bot=helper)
        subscription = guild.seed_integration(
            "Creator",
            type="guild_subscription",
            account_id="sub-account",
            account_name="creator",
        )
        owned = guild.create_webhook(channel, "Owned", integration=integration)
        subscription_hook = guild.create_webhook(channel, "Subscription", integration=subscription)
        foreign_hook = other.create_webhook(
            other_channel,
            "Foreign Owned",
            integration=foreign_integration,
        )
        await env.settle()
        start = len(env.backend.transcript)
        backend = env.backend
        token_map = dict(backend.webhook_tokens)
        original_permissions = {
            role.id: role.permissions for role in backend.get_guild(guild.id).roles.values()
        }

        _deny_manage_guild(env, guild.id)
        with pytest.raises(discord.Forbidden) as error:
            await bot.http.delete_integration(guild.id, integration.id, reason="blocked")
        assert error.value.status == 403
        assert error.value.code == 50013
        assert integration.id in backend.get_guild(guild.id).integrations
        assert owned.id in backend.webhooks
        assert backend.webhook_tokens == token_map
        assert helper.id in backend.get_guild(guild.id).members
        assert _gateway_events(env, start) == []
        assert backend.get_guild(guild.id).audit_log_entries == []
        for role in backend.get_guild(guild.id).roles.values():
            role.permissions = original_permissions[role.id]

        with pytest.raises(discord.NotFound) as error:
            await bot.http.delete_integration(guild.id, foreign_integration.id)
        assert error.value.code == 10005
        with pytest.raises(discord.NotFound) as error:
            await bot.http.delete_integration(guild.id, 987654321098765432)
        assert error.value.code == 10005
        with pytest.raises(discord.NotFound) as error:
            await bot.http.delete_integration(987654321098765432, integration.id)
        assert error.value.code == 10004
        with pytest.raises(discord.Forbidden) as error:
            await bot.http.delete_integration(guild.id, subscription.id, reason="not allowed")
        assert error.value.status == 403
        assert error.value.code == 50163
        await env.settle()
        assert integration.id in backend.get_guild(guild.id).integrations
        assert subscription.id in backend.get_guild(guild.id).integrations
        assert foreign_integration.id in backend.get_guild(other.id).integrations
        assert owned.id in backend.webhooks
        assert subscription_hook.id in backend.webhooks
        assert foreign_hook.id in backend.webhooks
        assert backend.webhook_tokens == token_map
        assert helper.id in backend.get_guild(guild.id).members
        assert helper.id in backend.get_guild(other.id).members
        assert _gateway_events(env, start) == []
        assert backend.get_guild(guild.id).audit_log_entries == []
        assert backend.get_guild(other.id).audit_log_entries == []

        assert await _delete_integration(bot, guild.id, integration.id, reason="uninstall") is None
        await env.settle()
        assert integration.id not in backend.get_guild(guild.id).integrations
        assert subscription.id in backend.get_guild(guild.id).integrations
        assert owned.id not in backend.webhooks
        assert subscription_hook.id in backend.webhooks
        assert foreign_hook.id in backend.webhooks
        assert foreign_integration.id in backend.get_guild(other.id).integrations
        assert helper.id not in backend.get_guild(guild.id).members
        assert helper.id in backend.get_guild(other.id).members
        assert foreign_hook.id in backend.webhooks
        assert len(backend.get_guild(guild.id).audit_log_entries) == 1
        assert backend.get_guild(guild.id).audit_log_entries[0].reason == "uninstall"
        assert backend.get_guild(other.id).audit_log_entries == []


async def test_pycord_integration_delete_handles_absent_bot_and_preserves_roles():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Primary")
        other = env.create_guild("Secondary")
        channel = guild.create_text_channel("general")
        absent_bot = env.create_user("AbsentBot", bot=True)
        other.add_member(absent_bot)
        role = guild.create_role("Subscribers")
        subscriber = env.create_user("subscriber")
        guild.add_member(subscriber, roles=[role])
        integration = _seed_discord(guild, application_bot=absent_bot)
        no_bot_integration = _seed_discord(guild, name="No Bot", application_id=900000000000000003)
        stream = _seed_twitch(guild, role=role)
        owned = guild.create_webhook(channel, "Discord Owned", integration=integration)
        no_bot_hook = guild.create_webhook(
            channel,
            "No Bot Owned",
            integration=no_bot_integration,
        )
        stream_hook = guild.create_webhook(channel, "Stream Owned", integration=stream)
        await env.settle()
        start = len(env.backend.transcript)
        backend = env.backend
        backend_guild = backend.get_guild(guild.id)
        role_ids = set(backend_guild.roles)
        token_map = dict(backend.webhook_tokens)
        owned_token = backend.webhooks[owned.id].token

        assert await _delete_integration(bot, guild.id, integration.id) is None
        await env.settle()
        assert integration.id not in backend_guild.integrations
        assert owned.id not in backend.webhooks
        assert owned_token not in backend.webhook_tokens
        assert token_map[owned_token] == owned.id
        assert absent_bot.id not in backend_guild.members
        assert absent_bot.id in backend.get_guild(other.id).members
        assert absent_bot.id in backend.users
        assert not [name for name, _payload in _gateway_events(env, start) if name == "GUILD_MEMBER_REMOVE"]
        assert backend_guild.roles[role.id] is not None
        assert backend_guild.members[subscriber.id].role_ids == [role.id]
        assert set(backend_guild.roles) == role_ids

        assert await _delete_integration(bot, guild.id, no_bot_integration.id) is None
        assert await _delete_integration(bot, guild.id, stream.id) is None
        await env.settle()
        assert no_bot_integration.id not in backend_guild.integrations
        assert stream.id not in backend_guild.integrations
        assert no_bot_hook.id not in backend.webhooks
        assert stream_hook.id not in backend.webhooks
        assert set(backend_guild.roles) == role_ids
        assert backend_guild.roles[role.id] is not None
        assert backend_guild.members[subscriber.id].role_ids == [role.id]
        assert subscriber.id in backend_guild.members
        assert not [name for name, _payload in _gateway_events(env, start) if name == "GUILD_MEMBER_REMOVE"]


async def test_pycord_integration_delete_with_simulator_bot_kicks_only_target_guild_member():
    bot = discord.Bot(intents=discord.Intents.all())
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Primary")
        other = env.create_guild("Secondary")
        channel = guild.create_text_channel("general")
        other_channel = other.create_text_channel("other")
        integration = _seed_discord(guild, application_bot=bot.user.id)
        other_integration = _seed_discord(other, name="Other", application_bot=bot.user.id)
        owned = guild.create_webhook(channel, "Owned", integration=integration)
        other_owned = other.create_webhook(
            other_channel,
            "Other Owned",
            integration=other_integration,
        )
        await env.settle()
        start = len(env.backend.transcript)
        backend = env.backend
        backend_guild = backend.get_guild(guild.id)
        owner_id = backend_guild.owner_id
        channel_ids = set(backend_guild.channel_ids)
        role_ids = set(backend_guild.roles)
        removed_events = []

        @bot.listen("on_member_remove")
        async def on_member_remove(member):
            removed_events.append((member.guild.id, member.id))

        assert await bot.http.delete_integration(guild.id, integration.id, reason="self kick") is None
        await env.settle()
        assert integration.id not in backend_guild.integrations
        assert owned.id not in backend.webhooks
        assert bot.user.id not in backend_guild.members
        assert owner_id in backend_guild.members
        assert channel_ids <= set(backend_guild.channel_ids)
        assert set(backend_guild.roles) == role_ids
        assert backend.get_guild(other.id).members[bot.user.id].user_id == bot.user.id
        assert other_integration.id in backend.get_guild(other.id).integrations
        assert other_owned.id in backend.webhooks
        assert bot.user.id in backend.users
        assert [item["id"] for item in await bot.http.get_all_integrations(other.id)] == [
            str(other_integration.id)
        ]
        events = _gateway_events(env, start)
        assert any(
            name == "GUILD_MEMBER_REMOVE" and payload["guild_id"] == str(guild.id) for name, payload in events
        )
        assert not any(
            name == "GUILD_MEMBER_REMOVE" and payload["guild_id"] == str(other.id) for name, payload in events
        )
        assert any(name == "INTEGRATION_DELETE" for name, _payload in events)
        assert not any(name == "GUILD_DELETE" for name, _payload in events)
        assert backend_guild.audit_log_entries[0].reason == "self kick"
        assert removed_events == [(guild.id, bot.user.id)]


async def test_pycord_deleting_owned_webhook_preserves_integration_and_bot_member():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Primary")
        channel = guild.create_text_channel("general")
        helper = env.create_user("HelperBot", bot=True)
        guild.add_member(helper)
        integration = _seed_discord(guild, application_bot=helper)
        owned = guild.create_webhook(channel, "Owned", integration=integration)
        token = env.backend.webhooks[owned.id].token
        await env.settle()
        start = len(env.backend.transcript)
        sdk_channel = bot.get_channel(channel.id)
        webhooks = await sdk_channel.webhooks()
        sdk_hook = next(item for item in webhooks if item.id == owned.id)
        assert await sdk_hook.delete() is None
        await env.settle()

        assert owned.id not in env.backend.webhooks
        assert token not in env.backend.webhook_tokens
        assert integration.id in env.backend.get_guild(guild.id).integrations
        assert helper.id in env.backend.get_guild(guild.id).members
        assert env.backend.get_guild(guild.id).audit_log_entries == []
        events = _gateway_events(env, start)
        assert not [name for name, _payload in events if name == "INTEGRATION_DELETE"]
        assert not [name for name, _payload in events if name == "GUILD_MEMBER_REMOVE"]
        with pytest.raises(discord.NotFound) as error:
            await bot.http.request(Route("GET", WEBHOOK_TOKEN_ROUTE, webhook_id=owned.id, token=token))
        assert error.value.code == 10015
