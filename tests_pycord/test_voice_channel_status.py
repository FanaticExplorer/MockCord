import discord
import pytest
from discord.http import Route

import mockcord
from mockcord.backend.models import Overwrite
from mockcord.enums import OverwriteType


def _deny(env, channel_id, *names):
    deny = discord.Permissions(**dict.fromkeys(names, True)).value
    env.backend.set_overwrite(
        channel_id,
        Overwrite(target_id=env.backend.bot_user.id, type=OverwriteType.MEMBER, deny=deny),
    )


async def test_pycord_voice_channel_status_set_update_clear_and_events():
    bot = discord.Bot(intents=discord.Intents.default())
    channel_events = []
    raw_events = []

    @bot.listen("on_voice_channel_status_update")
    async def on_status(channel, old_status, new_status):
        channel_events.append((channel.id, old_status, new_status))

    @bot.listen("on_raw_voice_channel_status_update")
    async def on_raw_status(payload):
        raw_events.append((payload.id, payload.guild_id, payload.status, dict(payload.data)))

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        handle = guild.create_voice_channel("Voice")
        await env.settle()
        channel = bot.get_channel(handle.id)
        assert channel.status is None
        assert (await bot.http.get_channel(handle.id))["status"] is None

        result = await channel.set_status("Playing a game")
        assert result is None
        await env.settle()
        assert channel.status == "Playing a game"
        assert env.backend.get_channel(handle.id).status == "Playing a game"
        assert (await bot.http.get_channel(handle.id))["status"] == "Playing a game"
        assert channel_events == [(handle.id, None, "Playing a game")]
        assert raw_events[-1] == (
            handle.id,
            guild.id,
            "Playing a game",
            {"id": str(handle.id), "guild_id": str(guild.id), "status": "Playing a game"},
        )
        assert "VOICE_CHANNEL_STATUS_UPDATE" in env.transcript()

        await bot.http.set_voice_channel_status(handle.id, "Second status")
        await env.settle()
        assert channel.status == "Second status"
        assert channel_events[-1] == (handle.id, "Playing a game", "Second status")

        result = await channel.set_status(None)
        assert result is None
        await env.settle()
        assert channel.status is None
        assert env.backend.get_channel(handle.id).status is None
        assert (await bot.http.get_channel(handle.id))["status"] is None
        assert channel_events[-1] == (handle.id, "Second status", None)
        assert raw_events[-1][2] is None
        assert raw_events[-1][3] == {
            "id": str(handle.id),
            "guild_id": str(guild.id),
            "status": None,
        }


async def test_pycord_voice_channel_status_http_reason_and_audit_log():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        handle = guild.create_voice_channel("Voice")
        await env.settle()

        assert (
            await bot.http.set_voice_channel_status(handle.id, "With reason", reason="audit reason") is None
        )
        await env.settle()
        cached_guild = bot.get_guild(guild.id)
        entries = [entry async for entry in cached_guild.audit_logs(limit=10)]
        status_entries = [entry for entry in entries if entry.action.value in (192, 193)]
        assert status_entries[0].action is discord.AuditLogAction.voice_channel_status_update
        assert status_entries[0].target.id == handle.id
        assert status_entries[0].reason == "audit reason"
        assert status_entries[0].extra == {
            "channel_id": str(handle.id),
            "status": "With reason",
        }

        await bot.http.set_voice_channel_status(handle.id, None, reason="deleted reason")
        await env.settle()
        entries = [entry async for entry in cached_guild.audit_logs(limit=10)]
        status_entries = [entry for entry in entries if entry.action.value in (192, 193)]
        assert status_entries[0].action is discord.AuditLogAction.voice_channel_status_delete
        assert status_entries[0].target.id == handle.id
        assert status_entries[0].reason == "deleted reason"
        assert status_entries[0].extra == {"channel_id": str(handle.id)}


async def test_pycord_voice_channel_status_validation_and_length_limit():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        handle = guild.create_voice_channel("Voice")
        await env.settle()
        original = "s" * 500
        await bot.http.set_voice_channel_status(handle.id, original)
        assert (await bot.http.get_channel(handle.id))["status"] == original

        with pytest.raises(discord.HTTPException) as error:
            await bot.http.set_voice_channel_status(handle.id, "s" * 501)
        assert error.value.status == 400
        assert error.value.code == 50035
        assert "Must be 500 or fewer in length." in error.value.text
        assert env.backend.get_channel(handle.id).status == original

        for invalid in (123, True, ["text"], {"status": "text"}):
            with pytest.raises(discord.HTTPException) as error:
                await bot.http.set_voice_channel_status(handle.id, invalid)
            assert error.value.status == 400
            assert error.value.code == 50035
            assert env.backend.get_channel(handle.id).status == original

        with pytest.raises(discord.HTTPException) as error:
            await bot.http.request(
                Route("PUT", "/channels/{channel_id}/voice-status", channel_id=handle.id),
                json={},
            )
        assert error.value.status == 400
        assert error.value.code == 50035
        assert env.backend.get_channel(handle.id).status == original

        with pytest.raises(mockcord.UnsupportedField) as error:
            await bot.http.request(
                Route("PUT", "/channels/{channel_id}/voice-status", channel_id=handle.id),
                json={"status": "blocked", "unexpected": True},
            )
        assert error.value.fields == ["unexpected"]
        assert env.backend.get_channel(handle.id).status == original


async def test_pycord_voice_channel_status_unknown_and_wrong_type_channels():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        text = guild.create_text_channel("Text")
        stage = guild.create_stage_channel("Stage")
        await env.settle()

        with pytest.raises(discord.NotFound) as error:
            await bot.http.set_voice_channel_status(123456789012345678, "missing")
        assert error.value.code == 10003

        for channel_id in (text.id, stage.id):
            with pytest.raises(discord.HTTPException) as error:
                await bot.http.set_voice_channel_status(channel_id, "wrong type")
            assert error.value.status == 400
            assert error.value.code == 50024


async def test_pycord_voice_channel_status_disconnected_requires_permissions():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        missing_manage = guild.create_voice_channel("Missing manage")
        missing_status = guild.create_voice_channel("Missing status")
        missing_connect = guild.create_voice_channel("Missing connect")
        await env.settle()
        for handle in (missing_manage, missing_status, missing_connect):
            await bot.http.set_voice_channel_status(handle.id, "before")
        _deny(env, missing_manage.id, "manage_channels")
        _deny(env, missing_status.id, "set_voice_channel_status")
        _deny(env, missing_connect.id, "connect")

        with pytest.raises(discord.Forbidden) as error:
            await bot.http.set_voice_channel_status(missing_manage.id, "blocked")
        assert error.value.code == 50013
        assert env.backend.get_channel(missing_manage.id).status == "before"

        with pytest.raises(discord.Forbidden) as error:
            await bot.http.set_voice_channel_status(missing_status.id, "blocked")
        assert error.value.code == 50013
        assert env.backend.get_channel(missing_status.id).status == "before"

        with pytest.raises(discord.Forbidden) as error:
            await bot.http.set_voice_channel_status(missing_connect.id, "blocked")
        assert error.value.code == 50001
        assert env.backend.get_channel(missing_connect.id).status == "before"


async def test_pycord_voice_channel_status_connected_exception_is_target_specific():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        connected = guild.create_voice_channel("Connected")
        other = guild.create_voice_channel("Other")
        await env.settle()
        env.backend.set_voice_state(env.guild.id, env.bot.user.id, connected.id)
        await env.settle()
        _deny(env, connected.id, "view_channel", "connect", "manage_channels")
        _deny(env, other.id, "manage_channels")

        assert await bot.http.set_voice_channel_status(connected.id, "allowed") is None
        await env.settle()
        assert bot.get_channel(connected.id).status == "allowed"

        with pytest.raises(discord.Forbidden) as error:
            await bot.http.set_voice_channel_status(other.id, "blocked")
        assert error.value.code == 50013
        assert env.backend.get_channel(other.id).status is None

        _deny(env, connected.id, "set_voice_channel_status")
        with pytest.raises(discord.Forbidden) as error:
            await bot.http.set_voice_channel_status(connected.id, "blocked")
        assert error.value.code == 50013
        assert env.backend.get_channel(connected.id).status == "allowed"


async def test_pycord_voice_channel_status_event_requires_guilds_intent():
    intents = discord.Intents.default()
    intents.guilds = False
    bot = discord.Bot(intents=intents)
    seen = []

    @bot.listen("on_voice_channel_status_update")
    async def on_status(channel, old_status, new_status):
        seen.append((channel.id, old_status, new_status))

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        handle = guild.create_voice_channel("Voice")
        await env.settle()
        await bot.http.set_voice_channel_status(handle.id, "hidden from intents")
        await env.settle()
        assert seen == []
        assert env.backend.get_channel(handle.id).status == "hidden from intents"
        assert "DROPPED  VOICE_CHANNEL_STATUS_UPDATE" in env.transcript()


async def test_pycord_voice_channel_status_isolated_between_worlds():
    first_bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(first_bot) as first:
        first_guild = first.create_guild()
        first_channel = first_guild.create_voice_channel("Voice")
        await first.settle()
        await first_bot.http.set_voice_channel_status(first_channel.id, "first world")
        assert (await first_bot.http.get_channel(first_channel.id))["status"] == "first world"

    second_bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(second_bot) as second:
        second_guild = second.create_guild()
        second_channel = second_guild.create_voice_channel("Voice")
        await second.settle()
        assert second_bot.get_channel(second_channel.id).status is None
        assert (await second_bot.http.get_channel(second_channel.id))["status"] is None
        await second_bot.http.set_voice_channel_status(second_channel.id, "second world")
        assert (await second_bot.http.get_channel(second_channel.id))["status"] == "second world"
