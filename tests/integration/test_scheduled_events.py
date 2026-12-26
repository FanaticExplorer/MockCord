import asyncio
import datetime

import discord
import pytest

UTC = datetime.UTC
START = datetime.datetime(2027, 1, 1, 18, 0, tzinfo=UTC)
END = datetime.datetime(2027, 1, 1, 20, 0, tzinfo=UTC)


async def create_event(guild, **kwargs):
    entity_type = kwargs.pop("entity_type", 3)
    if entity_type == 2:
        kwargs["location"] = kwargs.pop("channel")
    return await guild.create_scheduled_event(**kwargs)
    kwargs["entity_type"] = discord.EntityType(kwargs["entity_type"])
    return await guild.create_scheduled_event(**kwargs)


async def test_create_external_event(env, channel):
    guild = env.bot.get_guild(env.guild.id)
    event = await create_event(
        guild,
        name="Community Meetup",
        start_time=START,
        end_time=END,
        entity_type=3,
        location="Online",
    )
    await env.settle()

    assert event.id in env.backend.get_guild(env.guild.id).scheduled_events
    fetched = await guild.fetch_scheduled_events()
    assert [e.name for e in fetched] == ["Community Meetup"]


async def test_create_event_requires_manage_events(env, channel):
    guild = env.bot.get_guild(env.guild.id)
    mask = ~discord.Permissions(manage_events=True).value
    for role in env.backend.get_guild(env.guild.id).roles.values():
        role.permissions &= mask
    with pytest.raises(discord.Forbidden):
        await create_event(
            guild,
            name="nope",
            start_time=START,
            end_time=END,
            entity_type=3,
            location="Online",
        )


async def test_subscribe_and_status_change(env, channel, alice):
    guild = env.bot.get_guild(env.guild.id)
    event = await create_event(
        guild,
        name="Standup",
        start_time=START,
        end_time=END,
        entity_type=3,
        location="HQ",
    )
    await env.settle()

    await alice.subscribe_event(event.id)
    users = await asyncio.wait_for(
        _collect(event.subscribers(limit=100)),
        timeout=1,
    )
    assert [u.id for u in users] == [alice.id]
    assert "GUILD_SCHEDULED_EVENT_USER_ADD" in env.transcript()
    members = await asyncio.wait_for(_collect(event.subscribers(limit=100, as_member=True)), timeout=1)
    assert [member.id for member in members] == [alice.id]

    status = discord.ScheduledEventStatus.active
    await event.edit(status=status)
    await env.settle()
    assert env.backend.get_guild(env.guild.id).scheduled_events[event.id].status == 2

    await event.delete()
    await env.settle()
    assert event.id not in env.backend.get_guild(env.guild.id).scheduled_events


async def _collect(iterator):
    return [item async for item in iterator]


async def test_subscriber_oldest_first_cursor_window(env, channel):
    guild = env.bot.get_guild(env.guild.id)
    event = await create_event(
        guild,
        name="Subscriber window",
        start_time=START,
        end_time=END,
        entity_type=3,
        location="Online",
    )
    actors = [env.guild.add_member(env.create_user(f"window-{i:03}")) for i in range(102)]
    for actor in actors:
        await actor.subscribe_event(event.id)
    await env.settle()

    expected = sorted(actor.id for actor in actors)
    iterator = event.subscribers(limit=None, after=discord.Object(id=expected[0]))
    result = await asyncio.wait_for(_collect_bounded(iterator), timeout=3)
    assert set(result) == set(expected[1:])
    assert len(result) == 101


async def _collect_bounded(iterator):
    result = []
    async for item in iterator:
        result.append(item.id)
        if len(result) > 110:
            break
    return result


async def test_voice_channel_event(env, channel):
    voice = env.guild.create_voice_channel("Stage Hall")
    await env.settle()
    guild = env.bot.get_guild(env.guild.id)
    vc = guild.get_channel(voice.id)
    event = await create_event(
        guild,
        name="Voice Hangout",
        start_time=START,
        entity_type=2,
        channel=vc,
    )
    await env.settle()
    assert env.backend.get_guild(env.guild.id).scheduled_events[event.id].channel_id == voice.id


async def test_event_auto_activates_on_advance_time(env):
    start = env.backend.iso_after(60)
    end = env.backend.iso_after(3600)
    event = env.guild.create_scheduled_event(
        "Soon", start_time=start, entity_type=3, location="Online", end_time=end
    )
    await env.settle()
    assert env.backend.get_guild(env.guild.id).scheduled_events[event.id].status == 1

    await env.advance_time(120)

    assert env.backend.get_guild(env.guild.id).scheduled_events[event.id].status == 2
    assert "GUILD_SCHEDULED_EVENT_UPDATE" in env.transcript()


async def test_event_auto_completes_after_end(env):
    event = env.guild.create_scheduled_event(
        "Brief",
        start_time=env.backend.iso_after(60),
        entity_type=3,
        location="Online",
        end_time=env.backend.iso_after(120),
    )
    await env.settle()

    await env.advance_time(300)

    assert env.backend.get_guild(env.guild.id).scheduled_events[event.id].status == 3
