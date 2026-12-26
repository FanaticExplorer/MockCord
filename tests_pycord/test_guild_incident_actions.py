from datetime import timedelta

import discord
import pytest
from discord.http import Route

import mockcord

INCIDENT_ROUTE = "/guilds/{guild_id}/incident-actions"


async def _get_guild(bot, guild_id):
    return await bot.http.request(Route("GET", "/guilds/{guild_id}", guild_id=guild_id))


async def _put_incident_actions(bot, guild_id, payload, *, reason=None):
    return await bot.http.request(
        Route("PUT", INCIDENT_ROUTE, guild_id=guild_id), json=payload, reason=reason
    )


def _deny_manage_guild(env, guild_id):
    mask = ~discord.Permissions(manage_guild=True).value
    for role in env.backend.get_guild(guild_id).roles.values():
        role.permissions &= mask


async def test_pycord_guild_incident_actions_initial_and_partial_round_trip():
    bot = discord.Bot(intents=discord.Intents.default())
    guild_updates = []

    @bot.listen("on_guild_update")
    async def on_guild_update(before, after):
        guild_updates.append(after.incidents_data)

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        await env.settle()
        cached = bot.get_guild(guild.id)

        assert cached.incidents_data is not None
        assert cached.incidents_data.invites_disabled_until is None
        assert cached.incidents_data.dms_disabled_until is None
        assert cached.incidents_data.dm_spam_detected_at is None
        assert cached.incidents_data.raid_detected_at is None
        assert (await _get_guild(bot, guild.id))["incidents_data"] == {
            "invites_disabled_until": None,
            "dms_disabled_until": None,
        }

        invites = env.now() + timedelta(hours=2)
        dms = env.now() + timedelta(hours=4)
        result = await cached.modify_incident_actions(invites_disabled_until=invites)
        await env.settle()
        assert result.invites_disabled_until == invites
        assert result.dms_disabled_until is None
        cached = bot.get_guild(guild.id)
        assert cached.incidents_data.invites_disabled_until == invites
        assert guild_updates[-1].invites_disabled_until == invites

        result = await cached.modify_incident_actions(dms_disabled_until=dms)
        await env.settle()
        assert result.invites_disabled_until == invites
        assert result.dms_disabled_until == dms
        assert await _put_incident_actions(bot, guild.id, {}) == {
            "invites_disabled_until": invites.isoformat(),
            "dms_disabled_until": dms.isoformat(),
        }

        result = await bot.get_guild(guild.id).modify_incident_actions(invites_disabled_until=None)
        await env.settle()
        assert result.invites_disabled_until is None
        assert result.dms_disabled_until == dms
        assert (await _get_guild(bot, guild.id))["incidents_data"]["dms_disabled_until"] == (dms.isoformat())

        updates = [
            payload
            for kind, name, payload in env.backend.transcript
            if kind == "GATEWAY" and name == "GUILD_UPDATE"
        ]
        assert updates
        assert updates[-1]["incidents_data"]["invites_disabled_until"] is None
        assert updates[-1]["incidents_data"]["dms_disabled_until"] == dms.isoformat()
        assert guild_updates


async def test_pycord_guild_incident_actions_validation_leaves_state_unchanged():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        await env.settle()
        invites = env.now() + timedelta(hours=1)
        dms = env.now() + timedelta(hours=2)
        await _put_incident_actions(
            bot,
            guild.id,
            {
                "invites_disabled_until": invites.isoformat(),
                "dms_disabled_until": dms.isoformat(),
            },
        )
        original = await _put_incident_actions(bot, guild.id, {})

        invalid_payloads = (
            {"invites_disabled_until": 1},
            {"invites_disabled_until": True},
            {"dms_disabled_until": []},
            {"invites_disabled_until": {}},
            {"invites_disabled_until": "not-a-timestamp"},
            {"dms_disabled_until": "2026-01-01T00:00:00"},
            {"invites_disabled_until": (env.now() + timedelta(hours=25)).isoformat()},
            {"dms_disabled_until": (env.now() + timedelta(days=2)).isoformat()},
            {"invites_disabled_until": None, "dms_disabled_until": "bad"},
        )
        for payload in invalid_payloads:
            with pytest.raises(discord.HTTPException) as error:
                await _put_incident_actions(bot, guild.id, payload)
            assert error.value.status == 400
            assert error.value.code == 50035
            assert await _put_incident_actions(bot, guild.id, {}) == original

        with pytest.raises(mockcord.UnsupportedField) as error:
            await _put_incident_actions(
                bot,
                guild.id,
                {"invites_disabled_until": invites.isoformat(), "unexpected": True},
            )
        assert error.value.fields == ["unexpected"]
        assert await _put_incident_actions(bot, guild.id, {}) == original


async def test_pycord_guild_incident_actions_require_manage_guild_and_known_guild():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        await env.settle()
        invites = env.now() + timedelta(hours=1)
        await _put_incident_actions(bot, guild.id, {"invites_disabled_until": invites.isoformat()})
        original = await _put_incident_actions(bot, guild.id, {})
        audit_count = len(env.backend.get_guild(guild.id).audit_log_entries)

        _deny_manage_guild(env, guild.id)
        with pytest.raises(discord.Forbidden) as error:
            await bot.get_guild(guild.id).modify_incident_actions(invites_disabled_until=None)
        assert error.value.code == 50013
        with pytest.raises(discord.Forbidden) as error:
            await _put_incident_actions(bot, guild.id, {"dms_disabled_until": None})
        assert error.value.code == 50013
        assert env.backend.get_guild(guild.id).incidents_data.invites_disabled_until == (invites.isoformat())
        assert len(env.backend.get_guild(guild.id).audit_log_entries) == audit_count

        with pytest.raises(discord.NotFound) as error:
            await _put_incident_actions(bot, 999999999999999999, {"dms_disabled_until": None})
        assert error.value.code == 10004
        assert original["invites_disabled_until"] == invites.isoformat()


async def test_pycord_guild_incident_actions_audit_reason_and_changes():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        await env.settle()
        invites = env.now() + timedelta(hours=1)
        dms = env.now() + timedelta(hours=2)
        cached = bot.get_guild(guild.id)
        await cached.modify_incident_actions(
            invites_disabled_until=invites,
            dms_disabled_until=dms,
            reason="incident audit reason",
        )
        await env.settle()
        entries = [entry async for entry in bot.get_guild(guild.id).audit_logs(limit=10)]
        updates = [entry for entry in entries if entry.action is discord.AuditLogAction.guild_update]
        assert updates
        update = updates[0]
        assert update.target.id == guild.id
        assert update.reason == "incident audit reason"
        assert update.before.invites_disabled_until is None
        assert update.after.invites_disabled_until == invites.isoformat()
        assert update.before.dms_disabled_until is None
        assert update.after.dms_disabled_until == dms.isoformat()

        await bot.get_guild(guild.id).modify_incident_actions(
            invites_disabled_until=None, reason="clear invites"
        )
        await env.settle()
        entries = [entry async for entry in bot.get_guild(guild.id).audit_logs(limit=10)]
        updates = [entry for entry in entries if entry.action is discord.AuditLogAction.guild_update]
        update = updates[0]
        assert update.reason == "clear invites"
        assert update.before.invites_disabled_until == invites.isoformat()
        assert update.after.invites_disabled_until is None


async def test_pycord_guild_incident_actions_isolated_between_guilds_and_worlds():
    first_bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(first_bot) as first:
        first_guild = first.create_guild()
        second_guild = first.create_guild("Second")
        await first.settle()
        invites = first.now() + timedelta(hours=1)
        await _put_incident_actions(
            first_bot, first_guild.id, {"invites_disabled_until": invites.isoformat()}
        )
        assert (await _get_guild(first_bot, first_guild.id))["incidents_data"][
            "invites_disabled_until"
        ] == invites.isoformat()
        assert (await _get_guild(first_bot, second_guild.id))["incidents_data"] == {
            "invites_disabled_until": None,
            "dms_disabled_until": None,
        }

        dms = first.now() + timedelta(hours=2)
        await _put_incident_actions(first_bot, second_guild.id, {"dms_disabled_until": dms.isoformat()})
        assert (await _get_guild(first_bot, first_guild.id))["incidents_data"]["dms_disabled_until"] is None
        assert (await _get_guild(first_bot, second_guild.id))["incidents_data"][
            "dms_disabled_until"
        ] == dms.isoformat()

    second_bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(second_bot) as second:
        world_guild = second.create_guild()
        await second.settle()
        assert (await _get_guild(second_bot, world_guild.id))["incidents_data"] == {
            "invites_disabled_until": None,
            "dms_disabled_until": None,
        }
