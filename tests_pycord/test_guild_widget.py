import discord
import pytest
from discord.http import Route

import mockcord

WIDGET_ROUTE = "/guilds/{guild_id}/widget"


async def _widget_settings(bot, guild_id):
    return await bot.http.request(Route("GET", WIDGET_ROUTE, guild_id=guild_id))


async def _patch_widget(bot, guild_id, payload, *, reason=None):
    return await bot.http.request(
        Route("PATCH", WIDGET_ROUTE, guild_id=guild_id), json=payload, reason=reason
    )


def _deny_manage_guild(env, guild_id):
    mask = ~discord.Permissions(manage_guild=True).value
    for role in env.backend.get_guild(guild_id).roles.values():
        role.permissions &= mask


async def test_pycord_guild_widget_settings_initial_and_round_trip():
    bot = discord.Bot(intents=discord.Intents.default())
    guild_updates = []

    @bot.listen("on_guild_update")
    async def on_guild_update(before, after):
        guild_updates.append(after.id)

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("widget")
        await env.settle()
        cached = bot.get_guild(guild.id)

        assert await _widget_settings(bot, guild.id) == {"enabled": False, "channel_id": None}
        assert env.backend.get_guild(guild.id).widget_enabled is False
        assert env.backend.get_guild(guild.id).widget_channel_id is None

        assert await cached.edit_widget(enabled=True) is None
        await env.settle()
        assert await _widget_settings(bot, guild.id) == {"enabled": True, "channel_id": None}

        assert await cached.edit_widget(channel=bot.get_channel(channel.id)) is None
        await env.settle()
        assert await _widget_settings(bot, guild.id) == {
            "enabled": True,
            "channel_id": str(channel.id),
        }

        assert await _patch_widget(bot, guild.id, {}) == {
            "enabled": True,
            "channel_id": str(channel.id),
        }
        await env.settle()
        assert await _widget_settings(bot, guild.id) == {
            "enabled": True,
            "channel_id": str(channel.id),
        }

        await cached.edit_widget(enabled=False)
        await env.settle()
        assert await _widget_settings(bot, guild.id) == {
            "enabled": False,
            "channel_id": str(channel.id),
        }

        await cached.edit_widget(channel=None)
        await env.settle()
        assert await _widget_settings(bot, guild.id) == {"enabled": False, "channel_id": None}

        assert await _patch_widget(bot, guild.id, {"enabled": True, "channel_id": str(channel.id)}) == {
            "enabled": True,
            "channel_id": str(channel.id),
        }
        await env.settle()
        assert await _widget_settings(bot, guild.id) == {
            "enabled": True,
            "channel_id": str(channel.id),
        }

        raw_guild = await bot.http.request(Route("GET", "/guilds/{guild_id}", guild_id=guild.id))
        assert raw_guild["widget_enabled"] is True
        assert raw_guild["widget_channel_id"] == str(channel.id)

        updates = [
            payload
            for kind, name, payload in env.backend.transcript
            if kind == "GATEWAY" and name == "GUILD_UPDATE"
        ]
        assert updates
        assert updates[-1]["widget_enabled"] is True
        assert updates[-1]["widget_channel_id"] == str(channel.id)
        assert guild_updates


async def test_pycord_guild_widget_settings_validation_leaves_state_unchanged():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("widget")
        await env.settle()
        await _patch_widget(bot, guild.id, {"enabled": True, "channel_id": channel.id})
        original = {"enabled": True, "channel_id": str(channel.id)}
        assert await _widget_settings(bot, guild.id) == original

        invalid_payloads = (
            {"enabled": 1},
            {"enabled": "true"},
            {"enabled": None},
            {"channel_id": True},
            {"channel_id": 1.5},
            {"channel_id": "not-a-channel"},
            {"channel_id": "0"},
            {"channel_id": 0},
            {"channel_id": -1},
            {"channel_id": []},
            {"channel_id": {}},
            {"enabled": False, "channel_id": "not-a-channel"},
        )
        for payload in invalid_payloads:
            with pytest.raises(discord.HTTPException) as error:
                await _patch_widget(bot, guild.id, payload)
            assert error.value.status == 400
            assert error.value.code == 50035
            assert await _widget_settings(bot, guild.id) == original

        with pytest.raises(mockcord.UnsupportedField) as error:
            await _patch_widget(bot, guild.id, {"enabled": False, "unexpected": True})
        assert error.value.fields == ["unexpected"]
        assert await _widget_settings(bot, guild.id) == original


async def test_pycord_guild_widget_settings_require_manage_guild():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("widget")
        await env.settle()
        cached = bot.get_guild(guild.id)
        await cached.edit_widget(enabled=True, channel=cached.get_channel(channel.id))
        await env.settle()
        original = {"enabled": True, "channel_id": str(channel.id)}
        assert await _widget_settings(bot, guild.id) == original

        _deny_manage_guild(env, guild.id)
        with pytest.raises(discord.Forbidden) as error:
            await cached.edit_widget(enabled=False)
        assert error.value.code == 50013
        assert env.backend.get_guild(guild.id).widget_enabled is True
        assert env.backend.get_guild(guild.id).widget_channel_id == channel.id

        with pytest.raises(discord.Forbidden) as error:
            await _patch_widget(bot, guild.id, {"channel_id": None})
        assert error.value.code == 50013
        assert env.backend.get_guild(guild.id).widget_enabled is True
        assert env.backend.get_guild(guild.id).widget_channel_id == channel.id

        with pytest.raises(discord.Forbidden) as error:
            await _widget_settings(bot, guild.id)
        assert error.value.code == 50013


async def test_pycord_guild_widget_settings_unknown_guild_and_channel():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("widget")
        other_guild = env.create_guild("Other")
        other_channel = other_guild.create_text_channel("foreign")
        await env.settle()
        await _patch_widget(bot, guild.id, {"enabled": True, "channel_id": channel.id})
        original = {"enabled": True, "channel_id": str(channel.id)}

        unknown_guild = 999999999999999999
        with pytest.raises(discord.NotFound) as error:
            await _widget_settings(bot, unknown_guild)
        assert error.value.code == 10004
        with pytest.raises(discord.NotFound) as error:
            await _patch_widget(bot, unknown_guild, {"enabled": True})
        assert error.value.code == 10004

        with pytest.raises(discord.NotFound) as error:
            await _patch_widget(bot, guild.id, {"channel_id": 123456789012345678})
        assert error.value.code == 10003
        assert await _widget_settings(bot, guild.id) == original

        with pytest.raises(discord.NotFound) as error:
            await _patch_widget(bot, guild.id, {"channel_id": other_channel.id})
        assert error.value.code == 10003
        assert await _widget_settings(bot, guild.id) == original
        assert await _widget_settings(bot, other_guild.id) == {
            "enabled": False,
            "channel_id": None,
        }


async def test_pycord_guild_widget_settings_audit_reason_and_changes():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("widget")
        await env.settle()
        cached_guild = bot.get_guild(guild.id)

        await _patch_widget(
            bot,
            guild.id,
            {"enabled": True, "channel_id": channel.id},
            reason="widget audit reason",
        )
        await env.settle()
        entries = [entry async for entry in cached_guild.audit_logs(limit=10)]
        updates = [entry for entry in entries if entry.action is discord.AuditLogAction.guild_update]
        assert updates
        update = updates[0]
        assert update.target.id == guild.id
        assert update.reason == "widget audit reason"
        assert update.before.widget_enabled is False
        assert update.after.widget_enabled is True
        assert update.before.widget_channel is None
        assert update.after.widget_channel.id == channel.id

        await _patch_widget(bot, guild.id, {"channel_id": None}, reason="clear widget channel")
        await env.settle()
        entries = [entry async for entry in cached_guild.audit_logs(limit=10)]
        updates = [entry for entry in entries if entry.action is discord.AuditLogAction.guild_update]
        update = updates[0]
        assert update.reason == "clear widget channel"
        assert update.before.widget_channel.id == channel.id
        assert update.after.widget_channel is None


async def test_pycord_guild_widget_settings_isolated_between_guilds_and_worlds():
    first_bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(first_bot) as first:
        first_guild = first.create_guild()
        first_channel = first_guild.create_text_channel("first widget")
        second_guild = first.create_guild("Second")
        second_channel = second_guild.create_text_channel("second widget")
        await first.settle()

        await _patch_widget(
            first_bot,
            first_guild.id,
            {"enabled": True, "channel_id": first_channel.id},
        )
        assert await _widget_settings(first_bot, first_guild.id) == {
            "enabled": True,
            "channel_id": str(first_channel.id),
        }
        assert await _widget_settings(first_bot, second_guild.id) == {
            "enabled": False,
            "channel_id": None,
        }

        await _patch_widget(
            first_bot,
            second_guild.id,
            {"channel_id": second_channel.id},
        )
        assert await _widget_settings(first_bot, first_guild.id) == {
            "enabled": True,
            "channel_id": str(first_channel.id),
        }
        assert await _widget_settings(first_bot, second_guild.id) == {
            "enabled": False,
            "channel_id": str(second_channel.id),
        }

    second_bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(second_bot) as second:
        world_guild = second.create_guild()
        world_channel = world_guild.create_text_channel("world widget")
        await second.settle()
        assert await _widget_settings(second_bot, world_guild.id) == {
            "enabled": False,
            "channel_id": None,
        }
        await _patch_widget(
            second_bot,
            world_guild.id,
            {"enabled": True, "channel_id": world_channel.id},
        )
        assert await _widget_settings(second_bot, world_guild.id) == {
            "enabled": True,
            "channel_id": str(world_channel.id),
        }
