import discord
import pytest
from discord.http import Route

import mockcord

WELCOME_ROUTE = "/guilds/{guild_id}/welcome-screen"


async def _get_welcome_screen(bot, guild_id):
    return await bot.http.get_welcome_screen(guild_id)


async def _patch_welcome_screen(bot, guild_id, payload, *, reason=None):
    return await bot.http.request(
        Route("PATCH", WELCOME_ROUTE, guild_id=guild_id), json=payload, reason=reason
    )


def _channel_payload(channel, description="Read me", *, emoji_id=None, emoji_name="📘"):
    return {
        "channel_id": channel.id,
        "description": description,
        "emoji_id": emoji_id,
        "emoji_name": emoji_name,
    }


def _save_permissions(env, guild_id):
    return {role.id: role.permissions for role in env.backend.get_guild(guild_id).roles.values()}


def _restore_permissions(env, guild_id, permissions):
    for role in env.backend.get_guild(guild_id).roles.values():
        role.permissions = permissions[role.id]


def _deny_manage_guild(env, guild_id):
    mask = ~discord.Permissions(manage_guild=True).value
    for role in env.backend.get_guild(guild_id).roles.values():
        role.permissions &= mask


async def test_pycord_welcome_screen_initial_and_full_edit():
    bot = discord.Bot(intents=discord.Intents.default())
    guild_updates = []

    @bot.listen("on_guild_update")
    async def on_guild_update(before, after):
        guild_updates.append((before.id, after.id))

    async with mockcord.run(bot) as env:
        guild = env.create_guild(features=["COMMUNITY"])
        rules = guild.create_text_channel("rules")
        announcements = guild.create_text_channel("announcements")
        emoji_handle = guild.create_emoji("party")
        await env.settle()
        cached = bot.get_guild(guild.id)
        assert cached.features == ["COMMUNITY"]

        screen = await cached.welcome_screen()
        assert isinstance(screen, discord.WelcomeScreen)
        assert screen.guild is cached
        assert screen.description is None
        assert screen.welcome_channels == []
        assert screen.enabled is False
        assert await _get_welcome_screen(bot, guild.id) == {
            "description": None,
            "welcome_channels": [],
        }

        cached_rules = cached.get_channel(rules.id)
        cached_announcements = cached.get_channel(announcements.id)
        cached_emoji = cached.get_emoji(emoji_handle.id)
        edited = await cached.edit_welcome_screen(
            description="Welcome to the server",
            enabled=True,
            welcome_channels=[
                discord.WelcomeScreenChannel(cached_rules, "Read the rules", "📘"),
                discord.WelcomeScreenChannel(cached_announcements, "Server updates", cached_emoji),
            ],
        )
        await env.settle()
        assert isinstance(edited, discord.WelcomeScreen)
        assert edited is not screen
        assert edited.guild is cached
        assert edited.description == "Welcome to the server"
        assert edited.enabled is True
        assert cached.features == ["COMMUNITY", "WELCOME_SCREEN_ENABLED"]
        assert [channel.channel.id for channel in edited.welcome_channels] == [
            rules.id,
            announcements.id,
        ]
        assert [channel.description for channel in edited.welcome_channels] == [
            "Read the rules",
            "Server updates",
        ]
        assert edited.welcome_channels[0].emoji == "📘"
        assert edited.welcome_channels[1].emoji.id == cached_emoji.id

        expected = {
            "description": "Welcome to the server",
            "welcome_channels": [
                {
                    "channel_id": str(rules.id),
                    "description": "Read the rules",
                    "emoji_id": None,
                    "emoji_name": "📘",
                },
                {
                    "channel_id": str(announcements.id),
                    "description": "Server updates",
                    "emoji_id": str(cached_emoji.id),
                    "emoji_name": cached_emoji.name,
                },
            ],
        }
        assert await _get_welcome_screen(bot, guild.id) == expected
        assert env.backend.get_guild(guild.id).welcome_screen.description == "Welcome to the server"
        assert guild_updates and guild_updates[-1] == (guild.id, guild.id)
        gateway_updates = [
            payload
            for kind, name, payload in env.backend.transcript
            if kind == "GATEWAY" and name == "GUILD_UPDATE"
        ]
        assert gateway_updates[-1]["features"] == ["COMMUNITY", "WELCOME_SCREEN_ENABLED"]


async def test_pycord_welcome_screen_edit_object_partial_updates_and_nulls():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild(features=["COMMUNITY"])
        first = guild.create_text_channel("first")
        second = guild.create_text_channel("second")
        await env.settle()
        cached = bot.get_guild(guild.id)
        screen = await cached.welcome_screen()
        await screen.edit(
            description="Initial",
            enabled=True,
            welcome_channels=[
                discord.WelcomeScreenChannel(cached.get_channel(first.id), "First", "1️⃣"),
                discord.WelcomeScreenChannel(cached.get_channel(second.id), "Second", "2️⃣"),
            ],
        )
        await env.settle()
        assert screen.description == "Initial"
        assert screen.enabled is True
        assert len(screen.welcome_channels) == 2

        partial = await _patch_welcome_screen(bot, guild.id, {"description": "Description only"})
        assert partial["description"] == "Description only"
        assert partial["welcome_channels"] == [
            {
                "channel_id": str(first.id),
                "description": "First",
                "emoji_id": None,
                "emoji_name": "1️⃣",
            },
            {
                "channel_id": str(second.id),
                "description": "Second",
                "emoji_id": None,
                "emoji_name": "2️⃣",
            },
        ]
        await env.settle()
        assert (await cached.welcome_screen()).description == "Description only"

        replacement = [_channel_payload(first, "Replacement", emoji_name="📌")]
        partial = await _patch_welcome_screen(bot, guild.id, {"welcome_channels": replacement})
        assert partial == {
            "description": "Description only",
            "welcome_channels": [
                {
                    "channel_id": str(first.id),
                    "description": "Replacement",
                    "emoji_id": None,
                    "emoji_name": "📌",
                }
            ],
        }
        await env.settle()
        assert (await cached.welcome_screen()).description == "Description only"

        unchanged = await _patch_welcome_screen(bot, guild.id, {})
        assert unchanged == partial

        cleared_description = await _patch_welcome_screen(bot, guild.id, {"description": None})
        assert cleared_description["description"] is None
        assert cleared_description["welcome_channels"] == partial["welcome_channels"]

        cleared_channels = await _patch_welcome_screen(bot, guild.id, {"welcome_channels": None})
        assert cleared_channels == {"description": None, "welcome_channels": []}

        disabled = await _patch_welcome_screen(bot, guild.id, {"enabled": None})
        assert disabled == {"description": None, "welcome_channels": []}
        await env.settle()
        assert cached.features == ["COMMUNITY"]
        assert screen.enabled is False

        await screen.edit(description="Pycord clears channels when omitted")
        await env.settle()
        assert screen.description == "Pycord clears channels when omitted"
        assert screen.welcome_channels == []
        assert (await _get_welcome_screen(bot, guild.id)) == {
            "description": "Pycord clears channels when omitted",
            "welcome_channels": [],
        }


async def test_pycord_welcome_screen_permissions_follow_enabled_state():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild(features=["COMMUNITY"])
        channel = guild.create_text_channel("welcome")
        await env.settle()
        cached = bot.get_guild(guild.id)
        permissions = _save_permissions(env, guild.id)
        _deny_manage_guild(env, guild.id)

        with pytest.raises(discord.Forbidden) as error:
            await cached.welcome_screen()
        assert error.value.code == 50013
        with pytest.raises(discord.Forbidden) as error:
            await _patch_welcome_screen(bot, guild.id, {"description": "Denied"})
        assert error.value.code == 50013
        assert env.backend.get_guild(guild.id).welcome_screen.description is None

        _restore_permissions(env, guild.id, permissions)
        await cached.edit_welcome_screen(
            description="Enabled",
            enabled=True,
            welcome_channels=[discord.WelcomeScreenChannel(cached.get_channel(channel.id), "Read", "📘")],
        )
        await env.settle()
        assert cached.features == ["COMMUNITY", "WELCOME_SCREEN_ENABLED"]

        _deny_manage_guild(env, guild.id)
        fetched = await cached.welcome_screen()
        assert fetched.description == "Enabled"
        assert fetched.welcome_channels[0].channel.id == channel.id
        with pytest.raises(discord.Forbidden) as error:
            await _patch_welcome_screen(bot, guild.id, {"description": "Blocked"})
        assert error.value.code == 50013
        assert env.backend.get_guild(guild.id).welcome_screen.description == "Enabled"
        assert "WELCOME_SCREEN_ENABLED" in env.backend.get_guild(guild.id).features


async def test_pycord_welcome_screen_validation_leaves_state_unchanged():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild(features=["COMMUNITY"])
        channels = [guild.create_text_channel(f"welcome-{index}") for index in range(6)]
        await env.settle()
        original_payload = {
            "description": "Original",
            "welcome_channels": [_channel_payload(channels[0], "Read me")],
        }
        await _patch_welcome_screen(bot, guild.id, original_payload)
        original = {
            "description": "Original",
            "welcome_channels": [
                {
                    "channel_id": str(channels[0].id),
                    "description": "Read me",
                    "emoji_id": None,
                    "emoji_name": "📘",
                }
            ],
        }
        assert await _get_welcome_screen(bot, guild.id) == original

        invalid_payloads = (
            {"enabled": 1},
            {"enabled": "true"},
            {"description": 1},
            {"description": []},
            {"welcome_channels": "not-a-list"},
            {"welcome_channels": {}},
            {"welcome_channels": [None]},
            {"welcome_channels": ["not-an-object"]},
            {"welcome_channels": [{"description": "Missing channel"}]},
            {"welcome_channels": [{"channel_id": channels[0].id}]},
            {"welcome_channels": [_channel_payload(channels[0], "ok") | {"channel_id": True}]},
            {"welcome_channels": [_channel_payload(channels[0], "ok") | {"channel_id": 1.5}]},
            {"welcome_channels": [_channel_payload(channels[0], "ok") | {"channel_id": "bad"}]},
            {"welcome_channels": [_channel_payload(channels[0], "ok") | {"channel_id": 0}]},
            {"welcome_channels": [_channel_payload(channels[0], "ok") | {"channel_id": -1}]},
            {"welcome_channels": [_channel_payload(channels[0], 5)]},
            {"welcome_channels": [_channel_payload(channels[0], "ok") | {"emoji_id": "bad"}]},
            {"welcome_channels": [_channel_payload(channels[0], "ok") | {"emoji_id": 0}]},
            {"welcome_channels": [_channel_payload(channels[0], "ok") | {"emoji_name": 3}]},
            {"welcome_channels": [_channel_payload(channel, "too many") for channel in channels]},
        )
        for payload in invalid_payloads:
            with pytest.raises(discord.HTTPException) as error:
                await _patch_welcome_screen(bot, guild.id, payload)
            assert error.value.status == 400
            assert error.value.code == 50035
            assert await _get_welcome_screen(bot, guild.id) == original

        with pytest.raises(mockcord.UnsupportedField) as error:
            await _patch_welcome_screen(bot, guild.id, {"unexpected": True})
        assert error.value.fields == ["unexpected"]
        assert await _get_welcome_screen(bot, guild.id) == original

        with pytest.raises(mockcord.UnsupportedField) as error:
            await _patch_welcome_screen(
                bot,
                guild.id,
                {"welcome_channels": [_channel_payload(channels[0], "ok") | {"extra": "value"}]},
            )
        assert error.value.fields == ["extra"]
        assert await _get_welcome_screen(bot, guild.id) == original

        five = [_channel_payload(channel, f"Channel {index}") for index, channel in enumerate(channels[:5])]
        accepted = await _patch_welcome_screen(bot, guild.id, {"welcome_channels": five})
        assert len(accepted["welcome_channels"]) == 5


async def test_pycord_welcome_screen_unknown_resources():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild(features=["COMMUNITY"])
        channel = guild.create_text_channel("welcome")
        other_guild = env.create_guild("Other", features=["COMMUNITY"])
        other_channel = other_guild.create_text_channel("foreign")
        foreign_emoji = other_guild.create_emoji("foreign")
        await env.settle()
        await _patch_welcome_screen(bot, guild.id, {"description": "Original"})
        original = {"description": "Original", "welcome_channels": []}
        unknown_guild = 999999999999999999

        with pytest.raises(discord.NotFound) as error:
            await _get_welcome_screen(bot, unknown_guild)
        assert error.value.code == 10004
        with pytest.raises(discord.NotFound) as error:
            await _patch_welcome_screen(bot, unknown_guild, {"description": "Unknown"})
        assert error.value.code == 10004

        with pytest.raises(discord.NotFound) as error:
            await _patch_welcome_screen(
                bot,
                guild.id,
                {
                    "welcome_channels": [
                        _channel_payload(channel, "Unknown") | {"channel_id": 123456789012345678}
                    ]
                },
            )
        assert error.value.code == 10003
        assert await _get_welcome_screen(bot, guild.id) == original

        with pytest.raises(discord.NotFound) as error:
            await _patch_welcome_screen(
                bot, guild.id, {"welcome_channels": [_channel_payload(other_channel, "Foreign")]}
            )
        assert error.value.code == 10003
        assert await _get_welcome_screen(bot, guild.id) == original

        with pytest.raises(discord.NotFound) as error:
            await _patch_welcome_screen(
                bot,
                guild.id,
                {"welcome_channels": [_channel_payload(channel, "Foreign emoji", emoji_id=foreign_emoji.id)]},
            )
        assert error.value.code == 10014
        assert await _get_welcome_screen(bot, guild.id) == original
        assert await _get_welcome_screen(bot, other_guild.id) == {
            "description": None,
            "welcome_channels": [],
        }


async def test_pycord_welcome_screen_audit_reason_and_events():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild(features=["COMMUNITY"])
        channel = guild.create_text_channel("welcome")
        await env.settle()
        cached = bot.get_guild(guild.id)
        await cached.edit_welcome_screen(
            description="Audited",
            enabled=True,
            welcome_channels=[discord.WelcomeScreenChannel(cached.get_channel(channel.id), "Read me", "📘")],
            reason="welcome screen reason",
        )
        await env.settle()
        entries = [entry async for entry in cached.audit_logs(limit=10)]
        updates = [entry for entry in entries if entry.action is discord.AuditLogAction.guild_update]
        assert updates
        update = updates[0]
        assert update.target.id == guild.id
        assert update.reason == "welcome screen reason"
        assert update.before.features == ["COMMUNITY"]
        assert update.after.features == ["COMMUNITY", "WELCOME_SCREEN_ENABLED"]
        assert update.before.welcome_screen == {"description": None, "welcome_channels": []}
        assert update.after.welcome_screen == {
            "description": "Audited",
            "welcome_channels": [
                {
                    "channel_id": str(channel.id),
                    "description": "Read me",
                    "emoji_id": None,
                    "emoji_name": "📘",
                }
            ],
        }

        await _patch_welcome_screen(
            bot, guild.id, {"description": "Second"}, reason="welcome description reason"
        )
        await env.settle()
        entries = [entry async for entry in cached.audit_logs(limit=10)]
        updates = [entry for entry in entries if entry.action is discord.AuditLogAction.guild_update]
        update = updates[0]
        assert update.reason == "welcome description reason"
        assert update.before.welcome_screen["description"] == "Audited"
        assert update.after.welcome_screen["description"] == "Second"
        assert (
            update.after.welcome_screen["welcome_channels"]
            == update.before.welcome_screen["welcome_channels"]
        )


async def test_pycord_welcome_screen_isolated_between_guilds_and_worlds():
    first_bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(first_bot) as first:
        first_guild = first.create_guild(features=["COMMUNITY"])
        first_channel = first_guild.create_text_channel("first welcome")
        second_guild = first.create_guild("Second", features=["COMMUNITY"])
        second_channel = second_guild.create_text_channel("second welcome")
        await first.settle()
        first_cached = first_bot.get_guild(first_guild.id)
        await first_cached.edit_welcome_screen(
            description="First world",
            enabled=True,
            welcome_channels=[
                discord.WelcomeScreenChannel(
                    first_cached.get_channel(first_channel.id), "First channel", "📘"
                )
            ],
        )
        await first.settle()
        assert await _get_welcome_screen(first_bot, first_guild.id) == {
            "description": "First world",
            "welcome_channels": [
                {
                    "channel_id": str(first_channel.id),
                    "description": "First channel",
                    "emoji_id": None,
                    "emoji_name": "📘",
                }
            ],
        }
        assert await _get_welcome_screen(first_bot, second_guild.id) == {
            "description": None,
            "welcome_channels": [],
        }

        await _patch_welcome_screen(
            first_bot,
            second_guild.id,
            {"welcome_channels": [_channel_payload(second_channel, "Second channel")]},
        )
        await first.settle()
        assert await _get_welcome_screen(first_bot, first_guild.id) == {
            "description": "First world",
            "welcome_channels": [
                {
                    "channel_id": str(first_channel.id),
                    "description": "First channel",
                    "emoji_id": None,
                    "emoji_name": "📘",
                }
            ],
        }
        assert await _get_welcome_screen(first_bot, second_guild.id) == {
            "description": None,
            "welcome_channels": [
                {
                    "channel_id": str(second_channel.id),
                    "description": "Second channel",
                    "emoji_id": None,
                    "emoji_name": "📘",
                }
            ],
        }
        assert "WELCOME_SCREEN_ENABLED" in first.backend.get_guild(first_guild.id).features
        assert "WELCOME_SCREEN_ENABLED" not in first.backend.get_guild(second_guild.id).features

    second_bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(second_bot) as second:
        world_guild = second.create_guild(features=["COMMUNITY"])
        world_channel = world_guild.create_text_channel("world welcome")
        await second.settle()
        assert await _get_welcome_screen(second_bot, world_guild.id) == {
            "description": None,
            "welcome_channels": [],
        }
        await _patch_welcome_screen(
            second_bot,
            world_guild.id,
            {
                "description": "Second world",
                "enabled": True,
                "welcome_channels": [_channel_payload(world_channel, "World channel")],
            },
        )
        assert await _get_welcome_screen(second_bot, world_guild.id) == {
            "description": "Second world",
            "welcome_channels": [
                {
                    "channel_id": str(world_channel.id),
                    "description": "World channel",
                    "emoji_id": None,
                    "emoji_name": "📘",
                }
            ],
        }
