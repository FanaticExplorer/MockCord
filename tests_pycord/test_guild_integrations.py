import discord
import pytest
from discord.http import Route

import mockcord

INTEGRATIONS_ROUTE = "/guilds/{guild_id}/integrations"
INTEGRATION_ROUTE = "/guilds/{guild_id}/integrations/{integration_id}"
AUDIT_LOGS_ROUTE = "/guilds/{guild_id}/audit-logs"


async def _get_integrations(bot, guild_id):
    return await bot.http.request(Route("GET", INTEGRATIONS_ROUTE, guild_id=guild_id))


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


async def _get_audit_logs(bot, guild_id):
    return await bot.http.request(Route("GET", AUDIT_LOGS_ROUTE, guild_id=guild_id))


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


def _integration_events(env):
    return [
        (name, payload)
        for kind, name, payload in env.backend.transcript
        if kind == "GATEWAY"
        and name
        in {"INTEGRATION_CREATE", "INTEGRATION_UPDATE", "INTEGRATION_DELETE", "GUILD_INTEGRATIONS_UPDATE"}
    ]


async def test_pycord_guild_integrations_listing_parses_discord_and_twitch():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Integration Guild")
        other = env.create_guild("Other Guild")
        linker = env.create_user("linker")
        guild.add_member(linker)
        role = guild.create_role("Subscribers")
        await env.settle()
        cached = bot.get_guild(guild.id)

        assert await cached.integrations() == []
        assert await _get_integrations(bot, guild.id) == []
        assert env.guild.audit_log() == []

        discord_fixture = guild.seed_integration(
            "Helper",
            type="discord",
            account_id="acct-1",
            account_name="helper",
            enabled=True,
            user=linker,
            scopes=["bot", "applications.commands"],
            application_id=900000000000000123,
            application_name="Helper App",
            application_icon="icon-hash",
            application_description="Does helper things",
            application_summary="Pycord summary",
            application_bot=bot.user.id,
        )
        twitch_fixture = _seed_twitch(
            guild,
            name="Twitch",
            enabled=False,
            user=linker,
            role=role,
            syncing=True,
            expire_behavior=1,
            subscriber_count=12,
            revoked=True,
        )
        youtube_fixture = guild.seed_integration(
            "YouTube",
            type="youtube",
            account_id="channel-1",
            account_name="channel",
            enabled=True,
            syncing=False,
            role=role,
            enable_emoticons=False,
            expire_behavior=0,
            expire_grace_period=3,
            synced_at="2026-01-02T00:00:00+00:00",
            subscriber_count=5,
            revoked=False,
        )
        subscription_fixture = guild.seed_integration(
            "Creator Integration",
            type="guild_subscription",
            account_id="subscription-account",
            account_name="creator",
            enabled=True,
        )
        other_fixture = _seed_discord(other, name="Other Helper")
        await env.settle()

        assert _integration_events(env) == []
        assert env.guild.audit_log() == []

        listed = await cached.integrations()
        assert [item.id for item in listed] == [
            discord_fixture.id,
            twitch_fixture.id,
            youtube_fixture.id,
            subscription_fixture.id,
        ]
        assert all(item.guild is cached for item in listed)
        by_id = {item.id: item for item in listed}

        discord_model = by_id[discord_fixture.id]
        assert isinstance(discord_model, discord.BotIntegration)
        assert discord_model.name == "Helper"
        assert discord_model.type == "discord"
        assert discord_model.enabled is True
        assert discord_model.account.id == "acct-1"
        assert discord_model.account.name == "helper"
        assert discord_model.user is not None and discord_model.user.id == linker.id
        assert discord_model.application.id == 900000000000000123
        assert discord_model.application.name == "Helper App"
        assert discord_model.application.icon == "icon-hash"
        assert discord_model.application.description == "Does helper things"
        assert discord_model.application.summary == "Pycord summary"
        assert discord_model.application.user is not None
        assert discord_model.application.user.id == bot.user.id

        twitch_model = by_id[twitch_fixture.id]
        assert isinstance(twitch_model, discord.StreamIntegration)
        assert twitch_model.name == "Twitch"
        assert twitch_model.type == "twitch"
        assert twitch_model.enabled is False
        assert twitch_model.syncing is True
        assert twitch_model.role is not None and twitch_model.role.id == role.id
        assert twitch_model.enable_emoticons is True
        assert twitch_model.expire_behaviour is discord.ExpireBehaviour.kick
        assert twitch_model.expire_behavior is discord.ExpireBehaviour.kick
        assert twitch_model.expire_grace_period == 7
        assert twitch_model.synced_at == discord.utils.parse_time("2026-01-01T00:00:00+00:00")
        assert twitch_model.subscriber_count == 12
        assert twitch_model.revoked is True
        assert twitch_model.user is not None and twitch_model.user.id == linker.id

        youtube_model = by_id[youtube_fixture.id]
        assert isinstance(youtube_model, discord.StreamIntegration)
        assert youtube_model.type == "youtube"
        assert youtube_model.role is not None and youtube_model.role.id == role.id
        assert youtube_model.subscriber_count == 5

        subscription_model = by_id[subscription_fixture.id]
        assert type(subscription_model) is discord.Integration
        assert subscription_model.type == "guild_subscription"
        assert subscription_model.account.id == "subscription-account"
        assert subscription_model.enabled is True

        raw = await _get_integrations(bot, guild.id)
        raw_by_id = {item["id"]: item for item in raw}
        assert set(raw_by_id) == {
            str(discord_fixture.id),
            str(twitch_fixture.id),
            str(youtube_fixture.id),
            str(subscription_fixture.id),
        }
        raw_discord = raw_by_id[str(discord_fixture.id)]
        assert raw_discord["name"] == "Helper"
        assert raw_discord["type"] == "discord"
        assert raw_discord["enabled"] is True
        assert raw_discord["account"] == {"id": "acct-1", "name": "helper"}
        assert raw_discord["user"]["id"] == str(linker.id)
        assert raw_discord["scopes"] == ["bot", "applications.commands"]
        assert raw_discord["application"] == {
            "id": "900000000000000123",
            "name": "Helper App",
            "icon": "icon-hash",
            "description": "Does helper things",
            "summary": "Pycord summary",
            "bot": raw_discord["application"]["bot"],
        }
        assert raw_discord["application"]["bot"]["id"] == str(bot.user.id)
        assert "syncing" not in raw_discord
        assert "role_id" not in raw_discord

        raw_twitch = raw_by_id[str(twitch_fixture.id)]
        assert raw_twitch["syncing"] is True
        assert raw_twitch["role_id"] == str(role.id)
        assert raw_twitch["enable_emoticons"] is True
        assert raw_twitch["expire_behavior"] == 1
        assert raw_twitch["expire_grace_period"] == 7
        assert raw_twitch["synced_at"] == "2026-01-01T00:00:00+00:00"
        assert raw_twitch["subscriber_count"] == 12
        assert raw_twitch["revoked"] is True
        assert "application" not in raw_twitch

        raw_subscription = raw_by_id[str(subscription_fixture.id)]
        assert "application" not in raw_subscription
        assert "user" not in raw_subscription
        for key in (
            "syncing",
            "role_id",
            "enable_emoticons",
            "expire_behavior",
            "expire_grace_period",
            "synced_at",
            "subscriber_count",
            "revoked",
        ):
            assert key not in raw_subscription

        assert await _get_integrations(bot, other.id) == [
            {
                "id": str(other_fixture.id),
                "name": "Other Helper",
                "type": "discord",
                "enabled": True,
                "account": {"id": "900000000000000001", "name": "helper-account"},
                "application": {
                    "id": str(900000000000000002),
                    "name": "Helper App",
                    "icon": None,
                    "description": "Helper application",
                    "summary": "",
                },
            }
        ]
        assert set(env.backend.get_guild(guild.id).integrations) == {
            discord_fixture.id,
            twitch_fixture.id,
            youtube_fixture.id,
            subscription_fixture.id,
        }


async def test_pycord_delete_integration_events_audit_and_unknown_errors():
    bot = discord.Bot(intents=discord.Intents.default())
    raw_deletes = []
    guild_updates = []

    @bot.listen("on_raw_integration_delete")
    async def on_raw_integration_delete(event):
        raw_deletes.append(event)

    @bot.listen("on_guild_integrations_update")
    async def on_guild_integrations_update(guild):
        guild_updates.append(guild.id)

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        discord_fixture = _seed_discord(guild, name="Helper")
        twitch_fixture = _seed_twitch(guild)
        await env.settle()
        cached = bot.get_guild(guild.id)
        listed = await cached.integrations()
        discord_model = next(item for item in listed if item.id == discord_fixture.id)

        assert await discord_model.delete(reason="remove helper") is None
        await env.settle()

        assert len(raw_deletes) == 1
        assert raw_deletes[0].integration_id == discord_fixture.id
        assert raw_deletes[0].guild_id == guild.id
        assert raw_deletes[0].application_id == 900000000000000002
        assert raw_deletes[0].data == {
            "id": str(discord_fixture.id),
            "guild_id": str(guild.id),
            "application_id": "900000000000000002",
        }
        assert guild_updates == [guild.id]
        assert [item.id for item in await cached.integrations()] == [twitch_fixture.id]

        with pytest.raises(discord.NotFound) as error:
            await bot.http.delete_integration(guild.id, discord_fixture.id)
        assert error.value.status == 404
        assert error.value.code == 10005
        await env.settle()
        assert len(raw_deletes) == 1
        assert guild_updates == [guild.id]

        entries = [entry async for entry in cached.audit_logs(limit=10)]
        deletes = [entry for entry in entries if entry.action is discord.AuditLogAction.integration_delete]
        assert len(deletes) == 1
        entry = deletes[0]
        assert entry.target.id == discord_fixture.id
        assert entry.reason == "remove helper"
        assert entry.user is not None and entry.user.id == bot.user.id

        raw_audit = await _get_audit_logs(bot, guild.id)
        assert raw_audit["integrations"] == [
            {
                "id": str(discord_fixture.id),
                "name": "Helper",
                "type": "discord",
                "account": {"id": "900000000000000001", "name": "helper-account"},
                "application_id": "900000000000000002",
            }
        ]

        assert await _delete_integration(bot, guild.id, twitch_fixture.id, reason="remove twitch") is None
        await env.settle()
        assert len(raw_deletes) == 2
        assert raw_deletes[1].integration_id == twitch_fixture.id
        assert raw_deletes[1].application_id is None
        assert raw_deletes[1].data == {
            "id": str(twitch_fixture.id),
            "guild_id": str(guild.id),
        }
        assert guild_updates == [guild.id, guild.id]
        assert await cached.integrations() == []

        entries = [entry async for entry in cached.audit_logs(limit=10)]
        deletes = [entry for entry in entries if entry.action is discord.AuditLogAction.integration_delete]
        assert [entry.reason for entry in deletes] == ["remove twitch", "remove helper"]

        names = [
            name
            for kind, name, _payload in env.backend.transcript
            if kind == "GATEWAY" and name in {"INTEGRATION_DELETE", "GUILD_INTEGRATIONS_UPDATE"}
        ]
        assert names == [
            "INTEGRATION_DELETE",
            "GUILD_INTEGRATIONS_UPDATE",
            "INTEGRATION_DELETE",
            "GUILD_INTEGRATIONS_UPDATE",
        ]
        delete_payloads = [
            payload
            for kind, name, payload in env.backend.transcript
            if kind == "GATEWAY" and name == "INTEGRATION_DELETE"
        ]
        assert delete_payloads == [
            {
                "id": str(discord_fixture.id),
                "guild_id": str(guild.id),
                "application_id": "900000000000000002",
            },
            {"id": str(twitch_fixture.id), "guild_id": str(guild.id)},
        ]
        update_payloads = [
            payload
            for kind, name, payload in env.backend.transcript
            if kind == "GATEWAY" and name == "GUILD_INTEGRATIONS_UPDATE"
        ]
        assert update_payloads == [
            {"guild_id": str(guild.id)},
            {"guild_id": str(guild.id)},
        ]


async def test_pycord_guild_integration_routes_require_manage_guild():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        integration = _seed_discord(guild)
        await env.settle()
        cached = bot.get_guild(guild.id)
        model = (await cached.integrations())[0]
        _deny_manage_guild(env, guild.id)

        with pytest.raises(discord.Forbidden) as error:
            await cached.integrations()
        assert error.value.status == 403
        assert error.value.code == 50013
        with pytest.raises(discord.Forbidden) as error:
            await model.delete(reason="blocked")
        assert error.value.code == 50013
        with pytest.raises(discord.Forbidden) as error:
            await _delete_integration(bot, guild.id, integration.id, reason="blocked")
        assert error.value.code == 50013
        await env.settle()

        assert _integration_events(env) == []
        assert env.guild.audit_log() == []
        assert env.backend.get_guild(guild.id).integrations[integration.id].name == "Helper"


async def test_pycord_guild_integrations_unknown_cross_guild_and_subscription_delete():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        other = env.create_guild("Other")
        local = _seed_discord(guild)
        foreign = _seed_discord(other, name="Foreign")
        subscription = guild.seed_integration(
            "Creator",
            type="guild_subscription",
            account_id="sub-account",
            account_name="creator",
        )
        await env.settle()
        unknown_guild = 999999999999999999
        unknown_integration = 987654321098765432

        with pytest.raises(discord.NotFound) as error:
            await bot.http.get_all_integrations(unknown_guild)
        assert error.value.status == 404
        assert error.value.code == 10004
        with pytest.raises(discord.NotFound) as error:
            await bot.http.delete_integration(unknown_guild, local.id)
        assert error.value.code == 10004
        with pytest.raises(discord.NotFound) as error:
            await bot.http.delete_integration(guild.id, unknown_integration)
        assert error.value.status == 404
        assert error.value.code == 10005
        with pytest.raises(discord.NotFound) as error:
            await bot.http.delete_integration(guild.id, foreign.id)
        assert error.value.code == 10005
        with pytest.raises(discord.Forbidden) as error:
            await bot.http.delete_integration(guild.id, subscription.id)
        assert error.value.status == 403
        assert error.value.code == 50163
        await env.settle()

        assert [item["id"] for item in await bot.http.get_all_integrations(guild.id)] == [
            str(local.id),
            str(subscription.id),
        ]
        assert [item["id"] for item in await bot.http.get_all_integrations(other.id)] == [str(foreign.id)]
        assert _integration_events(env) == []
        assert env.guild.audit_log() == []
        assert other.audit_log() == []


async def test_pycord_guild_integrations_listing_caps_at_50():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        seeded = [_seed_discord(guild, name=f"Helper {index}") for index in range(51)]
        await env.settle()
        cached = bot.get_guild(guild.id)

        listed = await cached.integrations()
        assert len(listed) == 50
        assert [item.id for item in listed] == [item.id for item in seeded[:50]]
        raw = await _get_integrations(bot, guild.id)
        assert len(raw) == 50
        assert [item["id"] for item in raw] == [str(item.id) for item in seeded[:50]]
        assert len(env.backend.get_guild(guild.id).integrations) == 51


async def test_pycord_guild_integrations_isolated_between_guilds_and_worlds():
    first_bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(first_bot) as first:
        first_guild = first.create_guild(id=123456789012345678)
        second_guild = first.create_guild("Second")
        first_fixture = _seed_discord(first_guild, name="First")
        second_fixture = _seed_twitch(second_guild, name="Second")
        await first.settle()
        assert [item["id"] for item in await first_bot.http.get_all_integrations(first_guild.id)] == [
            str(first_fixture.id)
        ]
        assert [item["id"] for item in await first_bot.http.get_all_integrations(second_guild.id)] == [
            str(second_fixture.id)
        ]

    second_bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(second_bot) as second:
        guild = second.create_guild(id=123456789012345678)
        await second.settle()
        assert await second_bot.http.get_all_integrations(guild.id) == []
        replacement = _seed_discord(
            guild,
            name="Replacement",
            id=first_fixture.id,
        )
        await second.settle()
        assert [item["id"] for item in await second_bot.http.get_all_integrations(guild.id)] == [
            str(replacement.id)
        ]


async def test_pycord_guild_integration_fixture_validation_is_atomic():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        other = env.create_guild("Other")
        role = guild.create_role("Members")
        foreign_role = other.create_role("Foreign")
        await env.settle()
        valid = _seed_discord(guild, id=1234)
        await env.settle()
        expected = await _get_integrations(bot, guild.id)

        invalid = [
            {"name": ""},
            {"name": 1},
            {"type": "unknown"},
            {"type": "discord", "application_id": None},
            {"type": "discord", "application_name": None},
            {"type": "discord", "application_id": 0},
            {"type": "discord", "application_id": True},
            {"type": "discord", "application_name": ""},
            {"type": "discord", "application_description": 1},
            {"type": "discord", "application_summary": 1},
            {"type": "discord", "application_icon": 1},
            {"type": "discord", "application_bot": 999999999999999999},
            {"type": "discord", "syncing": False},
            {"type": "discord", "role": role},
            {"type": "twitch", "application_id": 1},
            {"type": "twitch", "application_bot": bot.user.id},
            {"account_id": ""},
            {"account_id": 1},
            {"account_name": ""},
            {"account_name": 1},
            {"enabled": 1},
            {"id": 0},
            {"id": True},
            {"id": valid.id},
            {"user": 999999999999999999},
            {"user": True},
            {"scopes": "bot"},
            {"scopes": [1]},
            {"scopes": [""]},
        ]
        for kwargs in invalid:
            options = {
                "type": "discord",
                "account_id": "acct",
                "account_name": "account",
                "application_id": 900000000000000002,
                "application_name": "App",
            }
            options.update({key: value for key, value in kwargs.items() if key != "name"})
            if kwargs.get("application_id", 1) is None:
                options.pop("application_id")
            with pytest.raises(mockcord.SetupError):
                guild.seed_integration(kwargs.get("name", "Invalid"), **options)
            assert await _get_integrations(bot, guild.id) == expected

        stream_defaults = {
            "type": "twitch",
            "account_id": "123",
            "account_name": "streamer",
            "syncing": False,
            "enable_emoticons": True,
            "expire_behavior": 0,
            "expire_grace_period": 7,
            "synced_at": "2026-01-01T00:00:00+00:00",
            "subscriber_count": 1,
            "revoked": False,
        }
        for field in (
            "syncing",
            "enable_emoticons",
            "expire_behavior",
            "expire_grace_period",
            "synced_at",
            "subscriber_count",
            "revoked",
        ):
            options = dict(stream_defaults)
            options.pop(field)
            with pytest.raises(mockcord.SetupError):
                guild.seed_integration("Missing stream data", **options)
            assert await _get_integrations(bot, guild.id) == expected
        for kwargs in (
            {"syncing": 1},
            {"enable_emoticons": 1},
            {"expire_behavior": 2},
            {"expire_behavior": True},
            {"expire_grace_period": -1},
            {"synced_at": "not-a-timestamp"},
            {"subscriber_count": -1},
            {"revoked": 1},
            {"role": 999999999999999999},
            {"role": foreign_role},
        ):
            options = dict(stream_defaults)
            options.update(kwargs)
            with pytest.raises(mockcord.SetupError):
                guild.seed_integration("Invalid stream", **options)
            assert await _get_integrations(bot, guild.id) == expected

        with pytest.raises(mockcord.SetupError):
            guild.seed_integration(
                "Duplicate",
                type="discord",
                account_id="acct",
                account_name="account",
                id=valid.id,
                application_id=900000000000000002,
                application_name="App",
            )
        assert await _get_integrations(bot, guild.id) == expected
        assert _integration_events(env) == []
        assert env.guild.audit_log() == []
