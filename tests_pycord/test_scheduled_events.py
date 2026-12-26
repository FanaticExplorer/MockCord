import asyncio
from datetime import UTC, datetime, timedelta

import discord
import pytest

import mockcord


async def test_pycord_external_scheduled_event_lifecycle():
    intents = discord.Intents.default()
    intents.scheduled_events = True
    bot = discord.Bot(intents=intents)
    start = datetime(2027, 1, 1, 18, tzinfo=UTC)
    async with mockcord.run(bot) as env:
        handle = env.create_guild()
        guild = bot.get_guild(handle.id)
        event = await guild.create_scheduled_event(
            name="Meetup",
            start_time=start,
            end_time=start + timedelta(hours=1),
            location="Online",
        )
        await env.settle()
        assert event.id in env.backend.get_guild(handle.id).scheduled_events
        fetched = await guild.fetch_scheduled_events()
        assert [item.name for item in fetched] == ["Meetup"]
        actor = handle.add_member(env.create_user("subscriber"))
        await actor.subscribe_event(event)
        other_guild = env.create_guild("Other")
        other_actor = other_guild.add_member(env.create_user("other subscriber"))
        with pytest.raises(mockcord.SetupError, match="this guild"):
            await other_actor.subscribe_event(event)
        assert actor.id in env.backend.get_guild(handle.id).scheduled_events[event.id].user_ids
        await event.edit(status=discord.ScheduledEventStatus.active)
        await env.settle()
        assert env.backend.get_guild(handle.id).scheduled_events[event.id].status == 2
        await event.delete()
        await env.settle()
        assert event.id not in env.backend.get_guild(handle.id).scheduled_events


async def test_pycord_scheduled_event_requires_manage_events():
    intents = discord.Intents.default()
    intents.scheduled_events = True
    bot = discord.Bot(intents=intents)
    async with mockcord.run(bot) as env:
        handle = env.create_guild()
        guild = bot.get_guild(handle.id)
        mask = ~discord.Permissions(manage_events=True).value
        for role in env.backend.get_guild(handle.id).roles.values():
            role.permissions &= mask
        with pytest.raises(discord.Forbidden):
            await guild.create_scheduled_event(
                name="Nope",
                start_time=datetime(2027, 1, 1, tzinfo=UTC),
                location="Online",
            )


async def test_pycord_scheduled_subscriber_pagination():
    intents = discord.Intents.default()
    intents.members = True
    intents.scheduled_events = True
    bot = discord.Bot(intents=intents)
    start = datetime(2027, 1, 1, 18, tzinfo=UTC)
    async with mockcord.run(bot) as env:
        handle = env.create_guild()
        handle.create_text_channel("events")
        actors = [handle.add_member(env.create_user(f"subscriber-{index:03}")) for index in range(101)]
        guild = bot.get_guild(handle.id)
        event = await guild.create_scheduled_event(
            name="Pagination",
            start_time=start,
            end_time=start + timedelta(hours=1),
            location="Online",
        )
        for actor in actors:
            await actor.subscribe_event(event.id)
        await env.settle()

        users = await asyncio.wait_for(event.subscribers(limit=None).flatten(), timeout=3)
        user_ids = [user.id for user in users]
        expected = sorted(actor.id for actor in actors)
        assert set(user_ids) == set(expected)
        assert len(user_ids) == len(set(user_ids)) == 101

        members = await asyncio.wait_for(event.subscribers(limit=None, as_member=True).flatten(), timeout=3)
        member_ids = [member.id for member in members]
        assert set(member_ids) == set(expected)
        assert len(member_ids) == len(set(member_ids)) == 101

        boundary = expected[49]
        after = await asyncio.wait_for(
            event.subscribers(limit=None, after=discord.Object(id=boundary)).flatten(), timeout=3
        )
        assert {user.id for user in after} == {i for i in expected if i > boundary}
        before = await asyncio.wait_for(
            event.subscribers(limit=None, before=discord.Object(id=expected[50])).flatten(), timeout=3
        )
        boundary = expected[50]
        assert {user.id for user in before} == {i for i in expected if i < boundary}

        # Walk a bounded window in oldest-first order. Stop explicitly if a
        # broken cursor repeats pages without yielding control to the loop.
        window = []
        async for user in event.subscribers(
            limit=None,
            before=discord.Object(id=expected[80]),
            after=discord.Object(id=expected[20]),
        ):
            window.append(user.id)
            if len(window) > 110:
                break
        assert set(window) == set(expected[21:80])
        assert len(window) == len(set(window)) == 59
