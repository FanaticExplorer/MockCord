"""Explicit guild-scoped presence fixtures shared by gateway payloads and widgets."""

import discord
import pytest
from discord.ext import commands
from discord.http import Route

import mockcord
from mockcord.backend import serializers

WIDGET_JSON_ROUTE = "/guilds/{guild_id}/widget.json"


def _make_bot(*, presences=False, members=False):
    flags = discord.Intents.default()
    flags.presences = presences
    flags.members = members
    return commands.Bot(command_prefix="!", intents=flags)


def _gateway(env):
    return [item for item in env.backend.transcript if item[0] == "GATEWAY"]


def _emit_guild_create(env, guild):
    env.backend.emit(
        "GUILD_CREATE",
        serializers.guild_create_payload(env.backend, env.backend.guilds[guild.id]),
    )


def _seed_all_offline(guild):
    for member_id in guild.member_ids():
        guild.seed_presence(member_id, status="offline")


def _presence_map(payload):
    return {int(presence["user"]["id"]): presence for presence in payload.get("presences", [])}


async def test_guild_create_carries_only_explicit_known_presences():
    bot = _make_bot(presences=True, members=True)
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Presence Guild")
        users = {name: env.create_user(name) for name in ("alice", "bob", "carol", "dave", "erin")}
        actors = {name: guild.add_member(user) for name, user in users.items()}
        await env.settle()
        before_build = _gateway(env)
        guild.seed_presence(users["alice"], status="online")
        guild.seed_presence(users["bob"], status=discord.Status.idle)
        guild.seed_presence(users["carol"], status="invisible")
        guild.seed_presence(users["dave"], status="offline")
        guild.seed_presence(users["erin"], status=None)
        assert actors["alice"].id == users["alice"].id
        assert _gateway(env) == before_build

        _emit_guild_create(env, guild)
        await env.settle()

        payload = [item for item in _gateway(env) if item[1] == "GUILD_CREATE"][-1][2]
        by_id = _presence_map(payload)
        assert set(by_id) == {
            users["alice"].id,
            users["bob"].id,
            users["carol"].id,
            users["dave"].id,
        }
        assert users["erin"].id not in by_id
        assert by_id[users["alice"].id]["status"] == "online"
        assert by_id[users["bob"].id]["status"] == "idle"
        assert by_id[users["carol"].id]["status"] == "offline"
        assert by_id[users["dave"].id]["status"] == "offline"
        assert all(presence["activities"] == [] for presence in by_id.values())
        assert all(presence["client_status"] == {} for presence in by_id.values())
        assert all(presence["guild_id"] == str(guild.id) for presence in by_id.values())

        cached = bot.get_guild(guild.id)
        assert cached.get_member(users["alice"].id).status is discord.Status.online
        assert cached.get_member(users["bob"].id).status is discord.Status.idle
        assert cached.get_member(users["carol"].id).status is discord.Status.offline
        assert cached.get_member(users["dave"].id).status is discord.Status.offline
        assert cached.get_member(users["alice"].id).activities == ()


async def test_guild_create_without_presences_intent_omits_seeded_presences():
    bot = _make_bot(members=True)
    async with mockcord.run(bot) as env:
        guild = env.create_guild("No Presence Intent")
        alice = guild.add_member(env.create_user("alice"))
        await env.settle()
        guild.seed_presence(alice, status="online")
        raw = serializers.guild_create_payload(env.backend, env.backend.get_guild(guild.id))
        assert _presence_map(raw)[alice.id]["status"] == "online"
        _emit_guild_create(env, guild)
        await env.settle()

        cached = bot.get_guild(guild.id)
        assert cached.get_member(alice.id) is not None
        assert cached.get_member(alice.id).status is discord.Status.offline


async def test_chunk_reconciles_status_changed_after_snapshot():
    bot = _make_bot(presences=True, members=True)
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Chunk Presence")
        alice = env.create_user("alice")
        bob = env.create_user("bob")
        carol = env.create_user("carol")
        alice_actor = guild.add_member(alice)
        guild.add_member(bob)
        guild.add_member(carol)
        await env.settle()
        guild.seed_presence(alice, status="online")
        guild.seed_presence(bob, status="offline")

        await bot.ws.request_chunks(guild.id, limit=0, presences=True, nonce="snapshot")
        await alice_actor.set_status("dnd")
        await env.settle()

        chunks = [
            item[2]
            for item in _gateway(env)
            if item[1] == "GUILD_MEMBERS_CHUNK" and item[2].get("nonce") == "snapshot"
        ]
        assert chunks
        by_id = {}
        for chunk in chunks:
            by_id.update(_presence_map(chunk))
        assert by_id[alice.id]["status"] == "dnd"
        assert by_id[bob.id]["status"] == "offline"
        assert carol.id not in by_id
        cached = bot.get_guild(guild.id)
        assert cached.get_member(alice.id).status is discord.Status.dnd


async def test_chunk_without_presences_intent_omits_presences():
    bot = _make_bot(members=True)
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Chunk No Intent")
        alice = guild.add_member(env.create_user("alice"))
        await env.settle()
        guild.seed_presence(alice, status="online")
        await bot.ws.request_chunks(guild.id, limit=0, presences=True, nonce="no-intent")
        await env.settle()

        chunks = [
            item[2]
            for item in _gateway(env)
            if item[1] == "GUILD_MEMBERS_CHUNK" and item[2].get("nonce") == "no-intent"
        ]
        assert chunks
        assert all("presences" not in chunk for chunk in chunks)


async def test_live_status_emits_only_when_outward_status_changes():
    bot = _make_bot(presences=True, members=True)
    seen = []

    @bot.listen("on_presence_update")
    async def on_presence_update(before, after):
        seen.append((before.status, after.status))

    async with mockcord.run(bot) as env:
        guild = env.create_guild("Live Status")
        alice = env.create_user("alice")
        alice_actor = guild.add_member(alice)
        await env.settle()
        before = len(_gateway(env))

        await alice_actor.set_status("online")
        assert len([item for item in _gateway(env)[before:] if item[1] == "PRESENCE_UPDATE"]) == 1
        assert seen == [(discord.Status.offline, discord.Status.online)]
        assert env.backend.get_guild(guild.id).presences[alice.id].status == "online"

        await alice_actor.set_status(discord.Status.invisible)
        assert len([item for item in _gateway(env)[before:] if item[1] == "PRESENCE_UPDATE"]) == 2
        assert seen[-1][1] is discord.Status.offline
        assert env.backend.get_guild(guild.id).presences[alice.id].status == "invisible"

        await alice_actor.set_status("offline")
        assert len([item for item in _gateway(env)[before:] if item[1] == "PRESENCE_UPDATE"]) == 2
        assert len(seen) == 2
        assert env.backend.get_guild(guild.id).presences[alice.id].status == "offline"

        await alice_actor.set_status("invisible")
        assert len([item for item in _gateway(env)[before:] if item[1] == "PRESENCE_UPDATE"]) == 2
        assert env.backend.get_guild(guild.id).presences[alice.id].status == "invisible"

        await alice_actor.set_status(discord.Status.dnd)
        updates = [item for item in _gateway(env)[before:] if item[1] == "PRESENCE_UPDATE"]
        assert [update[2]["status"] for update in updates] == ["online", "offline", "dnd"]
        assert all(update[2]["guild_id"] == str(guild.id) for update in updates)
        assert all(update[2]["activities"] == [] for update in updates)
        assert all(update[2]["client_status"] == {} for update in updates)
        assert seen[-1] == (discord.Status.offline, discord.Status.dnd)

        for bad_status in (None, "streaming", 1):
            with pytest.raises(mockcord.SetupError):
                await alice_actor.set_status(bad_status)
        assert len([item for item in _gateway(env)[before:] if item[1] == "PRESENCE_UPDATE"]) == 3
        assert env.backend.get_guild(guild.id).presences[alice.id].status == "dnd"


async def test_live_status_without_presences_intent_updates_widget_not_gateway_cache():
    bot = _make_bot()
    seen = []

    @bot.listen("on_presence_update")
    async def on_presence_update(before, after):
        seen.append((before, after))

    async with mockcord.run(bot) as env:
        guild = env.create_guild("Dropped Presence")
        alice = env.create_user("alice")
        alice_actor = guild.add_member(alice)
        await env.settle()
        _seed_all_offline(guild)
        cached = bot.get_guild(guild.id)
        await cached.edit_widget(enabled=True)
        await env.settle()
        before = len(_gateway(env))

        await alice_actor.set_status("online")
        assert seen == []
        assert ("DROPPED", "PRESENCE_UPDATE", "requires the presences intent") in env.backend.transcript
        assert len(_gateway(env)) > before
        raw = await bot.http.request(Route("GET", WIDGET_JSON_ROUTE, guild_id=guild.id))
        assert raw["presence_count"] == 1
        assert raw["members"][0]["username"] == "alice"
        assert raw["members"][0]["status"] == "online"


async def test_presence_is_isolated_per_guild_and_world():
    bot = _make_bot(presences=True, members=True)
    async with mockcord.run(bot) as env:
        first = env.create_guild("First Presence")
        second = env.create_guild("Second Presence")
        alice = env.create_user("alice")
        first_actor = first.add_member(alice)
        second.add_member(alice)
        await env.settle()
        first.seed_presence(alice, status="online")
        second.seed_presence(alice, status="idle")

        await first_actor.set_status("dnd")
        assert env.backend.get_guild(first.id).presences[alice.id].status == "dnd"
        assert env.backend.get_guild(second.id).presences[alice.id].status == "idle"
        updates = [
            item[2]
            for item in _gateway(env)
            if item[1] == "PRESENCE_UPDATE" and item[2]["user"]["id"] == str(alice.id)
        ]
        assert updates[-1]["guild_id"] == str(first.id)

        _emit_guild_create(env, first)
        _emit_guild_create(env, second)
        await env.settle()
        creates = [item[2] for item in _gateway(env) if item[1] == "GUILD_CREATE"]
        first_payload = next(item for item in reversed(creates) if item["id"] == str(first.id))
        second_payload = next(item for item in reversed(creates) if item["id"] == str(second.id))
        assert _presence_map(first_payload)[alice.id]["status"] == "dnd"
        assert _presence_map(second_payload)[alice.id]["status"] == "idle"
        assert bot.get_guild(first.id).get_member(alice.id).status is discord.Status.dnd
        assert bot.get_guild(second.id).get_member(alice.id).status is discord.Status.idle

    other = _make_bot(presences=True, members=True)
    async with mockcord.run(other) as world:
        guild = world.create_guild("First Presence", id=first.id)
        assert world.backend.get_guild(guild.id).presences == {}
        payload = [item for item in _gateway(world) if item[1] == "GUILD_CREATE"][-1][2]
        assert payload["presences"] == []
        _emit_guild_create(world, guild)
        assert _gateway(world)[-1][2]["presences"] == []
