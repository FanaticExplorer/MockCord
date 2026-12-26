import discord
import pytest
from discord.http import Route

import mockcord
from mockcord.backend import serializers

WIDGET_JSON_ROUTE = "/guilds/{guild_id}/widget.json"


def _bot(*, presences=False, members=False):
    intents = discord.Intents.default()
    intents.presences = presences
    intents.members = members
    return discord.Bot(intents=intents)


def _gateway(env):
    return [item for item in env.backend.transcript if item[0] == "GATEWAY"]


def _emit_guild_create(env, guild):
    env.backend.emit(
        "GUILD_CREATE",
        serializers.guild_create_payload(env.backend, env.backend.guilds[guild.id]),
    )


def _presence_map(payload):
    return {int(p["user"]["id"]): p for p in payload.get("presences", [])}


async def test_pycord_guild_create_parses_explicit_presence_fixtures():
    bot = _bot(presences=True, members=True)
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Pycord Presence")
        alice = env.create_user("alice")
        bob = env.create_user("bob")
        carol = env.create_user("carol")
        dave = env.create_user("dave")
        for user in (alice, bob, carol, dave):
            guild.add_member(user)
        await env.settle()
        before = _gateway(env)
        guild.seed_presence(alice, status=discord.Status.online)
        guild.seed_presence(bob, status="idle")
        guild.seed_presence(carol, status="invisible")
        guild.seed_presence(dave, status="offline")
        assert _gateway(env) == before

        _emit_guild_create(env, guild)
        await env.settle()

        payload = [item for item in _gateway(env) if item[1] == "GUILD_CREATE"][-1][2]
        by_id = _presence_map(payload)
        assert set(by_id) == {alice.id, bob.id, carol.id, dave.id}
        assert by_id[carol.id]["status"] == "offline"
        assert all(presence["activities"] == [] for presence in by_id.values())
        assert all(presence["client_status"] == {} for presence in by_id.values())

        cached = bot.get_guild(guild.id)
        assert cached.get_member(alice.id).status is discord.Status.online
        assert cached.get_member(bob.id).status is discord.Status.idle
        assert cached.get_member(carol.id).status is discord.Status.offline
        assert cached.get_member(dave.id).status is discord.Status.offline
        assert cached.get_member(alice.id).activities == ()


async def test_pycord_chunk_presence_unknown_and_invisible():
    bot = _bot(presences=True, members=True)
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Pycord Chunk")
        alice = env.create_user("alice")
        bob = env.create_user("bob")
        carol = env.create_user("carol")
        guild.add_member(alice)
        guild.add_member(bob)
        guild.add_member(carol)
        await env.settle()
        guild.seed_presence(alice, status="online")
        guild.seed_presence(bob, status="invisible")

        cached = bot.get_guild(guild.id)
        previous_chunks = len([item for item in _gateway(env) if item[1] == "GUILD_MEMBERS_CHUNK"])
        members = await cached.query_members(user_ids=[alice.id, bob.id, carol.id], limit=100, presences=True)
        assert {member.id for member in members} == {alice.id, bob.id, carol.id}
        chunks = [item[2] for item in _gateway(env) if item[1] == "GUILD_MEMBERS_CHUNK"][previous_chunks:]
        assert chunks
        by_id = _presence_map(chunks[-1])
        assert by_id[alice.id]["status"] == "online"
        assert by_id[bob.id]["status"] == "offline"
        assert carol.id not in by_id
        by_member = {member.id: member for member in members}
        assert by_member[alice.id].status is discord.Status.online
        assert by_member[bob.id].status is discord.Status.offline


async def test_pycord_live_status_update_and_event():
    bot = _bot(presences=True, members=True)
    updates = []

    @bot.listen("on_presence_update")
    async def on_presence_update(before, after):
        updates.append((before.status, after.status))

    async with mockcord.run(bot) as env:
        guild = env.create_guild("Pycord Live")
        alice = env.create_user("alice")
        actor = guild.add_member(alice)
        await env.settle()
        before = len(_gateway(env))

        await actor.set_status("online")
        await actor.set_status(discord.Status.dnd)
        await actor.set_status("invisible")
        await actor.set_status("offline")
        await actor.set_status("invisible")

        payloads = [item[2] for item in _gateway(env)[before:] if item[1] == "PRESENCE_UPDATE"]
        assert [payload["status"] for payload in payloads] == ["online", "dnd", "offline"]
        assert all(payload["activities"] == [] for payload in payloads)
        assert all(payload["client_status"] == {} for payload in payloads)
        assert updates == [
            (discord.Status.offline, discord.Status.online),
            (discord.Status.online, discord.Status.dnd),
            (discord.Status.dnd, discord.Status.offline),
        ]
        assert env.backend.get_guild(guild.id).presences[alice.id].status == "invisible"
        with pytest.raises(mockcord.SetupError):
            await actor.set_status("streaming")
        assert env.backend.get_guild(guild.id).presences[alice.id].status == "invisible"


async def test_pycord_no_presences_intent_and_widget_sharing():
    bot = _bot(members=True)
    seen = []

    @bot.listen("on_presence_update")
    async def on_presence_update(before, after):
        seen.append((before, after))

    async with mockcord.run(bot) as env:
        guild = env.create_guild("Pycord Shared")
        alice = env.create_user("alice")
        bob = env.create_user("bob")
        actor = guild.add_member(alice)
        guild.add_member(bob)
        await env.settle()
        for member_id in guild.member_ids():
            guild.seed_presence(member_id, status="offline")
        guild.seed_presence(alice, status="invisible")
        guild.seed_presence(bob, status="online")
        cached = bot.get_guild(guild.id)
        await cached.edit_widget(enabled=True)
        await env.settle()

        _emit_guild_create(env, guild)
        await env.settle()
        raw_payload = serializers.guild_create_payload(env.backend, env.backend.get_guild(guild.id))
        assert _presence_map(raw_payload)[bob.id]["status"] == "online"
        assert cached.get_member(alice.id) is not None
        assert cached.get_member(alice.id).status is discord.Status.offline
        assert cached.get_member(bob.id).status is discord.Status.offline
        raw = await bot.http.request(Route("GET", WIDGET_JSON_ROUTE, guild_id=guild.id))
        assert raw["presence_count"] == 1
        assert [member["username"] for member in raw["members"]] == ["bob"]

        await actor.set_status("online")
        assert seen == []
        assert ("DROPPED", "PRESENCE_UPDATE", "requires the presences intent") in env.backend.transcript
        assert cached.get_member(alice.id).status is discord.Status.offline
        raw = await bot.http.request(Route("GET", WIDGET_JSON_ROUTE, guild_id=guild.id))
        assert raw["presence_count"] == 2
        assert [member["username"] for member in raw["members"]] == ["alice", "bob"]
        assert raw["members"][0]["status"] == "online"


async def test_pycord_presence_isolated_between_guilds_and_worlds():
    first_bot = _bot(presences=True, members=True)
    async with mockcord.run(first_bot) as first:
        first_guild = first.create_guild("First")
        second_guild = first.create_guild("Second")
        alice = first.create_user("alice")
        first_actor = first_guild.add_member(alice)
        second_guild.add_member(alice)
        await first.settle()
        first_guild.seed_presence(alice, status="online")
        second_guild.seed_presence(alice, status="idle")

        await first_actor.set_status("dnd")
        assert first.backend.get_guild(first_guild.id).presences[alice.id].status == "dnd"
        assert first.backend.get_guild(second_guild.id).presences[alice.id].status == "idle"
        _emit_guild_create(first, first_guild)
        _emit_guild_create(first, second_guild)
        await first.settle()
        creates = [item[2] for item in _gateway(first) if item[1] == "GUILD_CREATE"]
        first_payload = next(item for item in reversed(creates) if item["id"] == str(first_guild.id))
        second_payload = next(item for item in reversed(creates) if item["id"] == str(second_guild.id))
        assert _presence_map(first_payload)[alice.id]["status"] == "dnd"
        assert _presence_map(second_payload)[alice.id]["status"] == "idle"

    second_bot = _bot(presences=True, members=True)
    async with mockcord.run(second_bot) as second:
        world_guild = second.create_guild("First", id=first_guild.id)
        assert second.backend.get_guild(world_guild.id).presences == {}
        _emit_guild_create(second, world_guild)
        payload = [item for item in _gateway(second) if item[1] == "GUILD_CREATE"][-1][2]
        assert payload["presences"] == []


async def test_pycord_chunk_snapshot_cannot_restore_stale_status():
    bot = _bot(presences=True, members=True)
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Pycord Stale")
        alice = env.create_user("alice")
        actor = guild.add_member(alice)
        await env.settle()
        guild.seed_presence(alice, status="online")

        await bot.ws.request_chunks(guild.id, limit=0, presences=True, nonce="pycord-stale")
        await actor.set_status("idle")
        await env.settle()

        chunks = [
            item[2]
            for item in _gateway(env)
            if item[1] == "GUILD_MEMBERS_CHUNK" and item[2].get("nonce") == "pycord-stale"
        ]
        assert chunks
        assert _presence_map(chunks[-1])[alice.id]["status"] == "idle"
        assert bot.get_guild(guild.id).get_member(alice.id).status is discord.Status.idle
