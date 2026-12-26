import discord
import pytest
from discord.http import Route

import mockcord
from mockcord.backend.models import Overwrite
from mockcord.enums import OverwriteType

WIDGET_JSON_ROUTE = "/guilds/{guild_id}/widget.json"
WIDGET_SETTINGS_ROUTE = "/guilds/{guild_id}/widget"


async def _raw_widget(bot, guild_id):
    return await bot.http.request(Route("GET", WIDGET_JSON_ROUTE, guild_id=guild_id))


def _gateway(env):
    return [item for item in env.backend.transcript if item[0] == "GATEWAY"]


def _seed_all_offline(guild):
    for member_id in guild.member_ids():
        guild.seed_presence(member_id, status="offline")


def _deny_manage_guild(env, guild_id):
    mask = ~discord.Permissions(manage_guild=True).value
    for role in env.backend.get_guild(guild_id).roles.values():
        role.permissions &= mask


async def test_pycord_widget_json_roundtrip_channels_members_and_voice():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Widget Guild")
        alice = env.create_user("alice")
        bob = env.create_user("bob")
        carol = env.create_user("carol")
        dave = env.create_user("dave")
        erin = env.create_user("erin")
        alice_member = guild.add_member(alice)
        guild.add_member(bob)
        guild.add_member(carol)
        guild.add_member(dave)
        guild.add_member(erin)
        voice = guild.create_voice_channel("Lobby")
        stage = guild.create_stage_channel("Stage")
        hidden = guild.create_voice_channel("Hidden")
        bot_blind = guild.create_voice_channel("Bot Blind")
        guild.create_text_channel("text")
        await env.settle()
        env.backend.set_overwrite(
            hidden.id,
            Overwrite(
                target_id=guild.id,
                type=OverwriteType.ROLE,
                deny=discord.Permissions(view_channel=True).value,
            ),
        )
        env.backend.set_overwrite(
            bot_blind.id,
            Overwrite(
                target_id=env.backend.bot_user.id,
                type=OverwriteType.MEMBER,
                deny=discord.Permissions(view_channel=True).value,
            ),
        )
        _seed_all_offline(guild)
        guild.seed_presence(alice, status="online")
        guild.seed_presence(bob, status="idle")
        guild.seed_presence(carol, status="dnd")
        guild.seed_presence(dave, status="offline")
        guild.seed_presence(erin, status="invisible")
        await alice_member.join_voice(voice, self_mute=True, self_deaf=True)
        env.backend.set_voice_state(guild.id, carol.id, hidden.id)
        env.backend.set_voice_state(guild.id, dave.id, stage.id)
        await env.settle()

        cached = bot.get_guild(guild.id)
        await cached.edit_widget(enabled=True, channel=cached.get_channel(voice.id))
        await env.settle()

        raw = await _raw_widget(bot, guild.id)
        assert raw["id"] == str(guild.id)
        assert raw["name"] == "Widget Guild"
        assert [channel["id"] for channel in raw["channels"]] == [
            str(voice.id),
            str(stage.id),
            str(bot_blind.id),
        ]
        assert [channel["name"] for channel in raw["channels"]] == ["Lobby", "Stage", "Bot Blind"]
        assert raw["presence_count"] == 3
        assert [member["id"] for member in raw["members"]] == ["0", "1", "2"]
        assert [member["username"] for member in raw["members"]] == ["alice", "bob", "carol"]
        assert [member["status"] for member in raw["members"]] == ["online", "idle", "dnd"]
        assert all(member["discriminator"] == "0000" for member in raw["members"])
        assert all(member["avatar"] is None for member in raw["members"])
        assert all(member["bot"] is False for member in raw["members"])
        assert {member["id"] for member in raw["members"]}.isdisjoint(
            {str(alice.id), str(bob.id), str(carol.id), str(dave.id), str(erin.id)}
        )

        alice_payload = raw["members"][0]
        assert alice_payload["channel_id"] == str(voice.id)
        assert alice_payload["mute"] is False
        assert alice_payload["deaf"] is False
        assert alice_payload["self_mute"] is True
        assert alice_payload["self_deaf"] is True
        assert alice_payload["suppress"] is False
        assert "channel_id" not in raw["members"][1]
        assert "channel_id" not in raw["members"][2]

        widget = await cached.widget()
        fetched_widget = await bot.fetch_widget(guild.id)
        assert isinstance(widget, discord.Widget)
        assert isinstance(fetched_widget, discord.Widget)
        assert widget.id == guild.id
        assert widget.name == "Widget Guild"
        assert [channel.name for channel in widget.channels] == ["Lobby", "Stage", "Bot Blind"]
        assert [channel.position for channel in widget.channels] == [
            env.backend.get_channel(voice.id).position,
            env.backend.get_channel(stage.id).position,
            env.backend.get_channel(bot_blind.id).position,
        ]
        by_name = {member.name: member for member in widget.members}
        assert set(by_name) == {"alice", "bob", "carol"}
        assert by_name["alice"].id == 0
        assert by_name["alice"].discriminator == "0000"
        assert by_name["alice"].status is discord.Status.online
        assert by_name["alice"].connected_channel is not None
        assert by_name["alice"].connected_channel.id == voice.id
        assert by_name["alice"].connected_channel.name == "Lobby"
        assert by_name["alice"].muted is True
        assert by_name["alice"].deafened is True
        assert by_name["bob"].status is discord.Status.idle
        assert by_name["bob"].connected_channel is None
        assert by_name["bob"].muted is False
        assert by_name["bob"].deafened is False
        assert by_name["carol"].status is discord.Status.dnd
        assert by_name["carol"].connected_channel is None
        assert [member.name for member in fetched_widget.members] == ["alice", "bob", "carol"]

        assert widget.invite_url.startswith("https://discord.com/invite/")
        invite_code = widget.invite_url.rsplit("/", 1)[1]
        assert raw["instant_invite"] == widget.invite_url
        fetched_invite = await widget.fetch_invite()
        assert fetched_invite.code == invite_code
        assert fetched_invite.channel.id == voice.id
        assert fetched_invite.inviter.id == guild.owner.id
        assert fetched_invite.max_age == 0
        assert fetched_invite.max_uses == 0
        assert fetched_invite.temporary is False
        assert fetched_invite.expires_at is None
        raw_invite = await bot.http.get_invite(invite_code)
        assert raw_invite["guild_id"] == str(guild.id)
        assert raw_invite["channel_id"] == str(voice.id)
        assert [invite.code for invite in guild.invites()] == [invite_code]


async def test_pycord_widget_presence_is_explicit_not_derived_from_voice():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Presence")
        voice = guild.create_voice_channel("Voice")
        alice = env.create_user("alice")
        alice_member = guild.add_member(alice)
        await env.settle()
        await alice_member.join_voice(voice)
        await env.settle()
        cached = bot.get_guild(guild.id)
        await cached.edit_widget(enabled=True)
        await env.settle()
        _seed_all_offline(guild)

        assert alice.id in guild.voice_states()
        raw = await _raw_widget(bot, guild.id)
        assert raw["presence_count"] == 0
        assert raw["members"] == []

        before = _gateway(env)
        guild.seed_presence(alice, status="online")
        assert _gateway(env) == before
        raw = await _raw_widget(bot, guild.id)
        assert raw["presence_count"] == 1
        assert raw["members"][0]["username"] == "alice"
        assert raw["members"][0]["channel_id"] == str(voice.id)

        guild.seed_presence(alice, status="invisible")
        raw = await _raw_widget(bot, guild.id)
        assert raw["presence_count"] == 0
        assert raw["members"] == []

        guild.seed_presence(alice, status=discord.Status.dnd)
        raw = await _raw_widget(bot, guild.id)
        assert raw["presence_count"] == 1
        assert raw["members"][0]["status"] == "dnd"


async def test_pycord_widget_channels_follow_everyone_visibility():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Channels")
        visible = guild.create_voice_channel("Visible")
        stage = guild.create_stage_channel("Stage")
        hidden = guild.create_voice_channel("Hidden")
        no_overwrite = guild.create_voice_channel("No Overwrite")
        bot_blind = guild.create_voice_channel("Bot Blind")
        guild.create_text_channel("Text")
        alice = env.create_user("alice")
        guild.add_member(alice)
        await env.settle()
        view = discord.Permissions(view_channel=True).value
        guild_permissions = env.backend.get_guild(guild.id).everyone_role
        guild_permissions.permissions &= ~view
        for channel_handle in (visible, stage, bot_blind):
            env.backend.set_overwrite(
                channel_handle.id,
                Overwrite(target_id=guild.id, type=OverwriteType.ROLE, allow=view),
            )
        env.backend.set_overwrite(
            hidden.id,
            Overwrite(target_id=guild.id, type=OverwriteType.ROLE, deny=view),
        )
        env.backend.set_overwrite(
            bot_blind.id,
            Overwrite(target_id=env.backend.bot_user.id, type=OverwriteType.MEMBER, deny=view),
        )
        _seed_all_offline(guild)
        await env.settle()

        cached = bot.get_guild(guild.id)
        await cached.edit_widget(enabled=True)
        await env.settle()
        widget = await cached.widget()
        assert [channel.name for channel in widget.channels] == ["Visible", "Stage", "Bot Blind"]
        raw = await _raw_widget(bot, guild.id)
        assert [channel["name"] for channel in raw["channels"]] == ["Visible", "Stage", "Bot Blind"]
        assert str(no_overwrite.id) not in {channel["id"] for channel in raw["channels"]}
        assert str(hidden.id) not in {channel["id"] for channel in raw["channels"]}
        assert str(visible.id) in {channel["id"] for channel in raw["channels"]}


async def test_pycord_public_widget_fetch_does_not_require_manage_guild():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Public")
        voice = guild.create_voice_channel("Voice")
        alice = env.create_user("alice")
        guild.add_member(alice)
        await env.settle()
        _seed_all_offline(guild)
        guild.seed_presence(alice, status="online")
        cached = bot.get_guild(guild.id)
        await cached.edit_widget(enabled=True, channel=cached.get_channel(voice.id))
        await env.settle()

        _deny_manage_guild(env, guild.id)
        widget = await cached.widget()
        assert [member.name for member in widget.members] == ["alice"]
        raw = await _raw_widget(bot, guild.id)
        assert raw["presence_count"] == 1
        assert raw["instant_invite"] is not None

        with pytest.raises(discord.Forbidden) as settings_error:
            await bot.http.request(
                Route("GET", WIDGET_SETTINGS_ROUTE, guild_id=guild.id),
            )
        assert settings_error.value.code == 50013
        with pytest.raises(discord.Forbidden) as patch_error:
            await cached.edit_widget(enabled=False)
        assert patch_error.value.code == 50013


async def test_pycord_widget_members_cap_and_presence_count():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Cap")
        users = [env.create_user(f"user-{index:03d}") for index in range(108)]
        for user in users:
            guild.add_member(user)
        await env.settle()
        _seed_all_offline(guild)
        for index, user in enumerate(users):
            guild.seed_presence(user, status="online" if index < 105 else "offline")
        cached = bot.get_guild(guild.id)
        await cached.edit_widget(enabled=True)
        await env.settle()

        raw = await _raw_widget(bot, guild.id)
        assert raw["presence_count"] == 105
        assert len(raw["members"]) == 100
        assert [member["id"] for member in raw["members"]] == [str(index) for index in range(100)]
        assert [member["username"] for member in raw["members"]] == [
            f"user-{index:03d}" for index in range(100)
        ]
        widget = await cached.widget()
        assert len(widget.members) == 100
        assert widget.members[0].name == "user-000"
        assert widget.members[-1].name == "user-099"


async def test_pycord_widget_instant_invite_lifecycle_and_events():
    bot = discord.Bot(intents=discord.Intents.default())
    invite_events = []

    @bot.listen("on_invite_create")
    async def on_invite_create(invite):
        invite_events.append(invite.code)

    async with mockcord.run(bot) as env:
        guild = env.create_guild("Widget Invites")
        voice = guild.create_voice_channel("Voice")
        stage = guild.create_stage_channel("Stage")
        alice = env.create_user("alice")
        guild.add_member(alice)
        await env.settle()
        _seed_all_offline(guild)
        guild.seed_presence(alice, status="online")
        cached = bot.get_guild(guild.id)
        await cached.edit_widget(enabled=True)
        await env.settle()

        raw = await _raw_widget(bot, guild.id)
        assert raw["instant_invite"] is None
        assert not [item for item in _gateway(env) if item[1] == "INVITE_CREATE"]

        await cached.edit_widget(channel=cached.get_channel(voice.id))
        await env.settle()
        assert not [item for item in _gateway(env) if item[1] == "INVITE_CREATE"]

        widget = await cached.widget()
        await env.settle()
        first_url = widget.invite_url
        first_code = first_url.rsplit("/", 1)[1]
        assert first_url == f"https://discord.com/invite/{first_code}"
        create_events = [item for item in _gateway(env) if item[1] == "INVITE_CREATE"]
        assert len(create_events) == 1
        assert create_events[0][2]["code"] == first_code
        assert create_events[0][2]["channel_id"] == str(voice.id)
        assert invite_events == [first_code]
        stored = env.backend.get_invite(first_code)
        assert stored.guild_id == guild.id
        assert stored.channel_id == voice.id
        assert stored.inviter_id == guild.owner.id
        assert stored.max_age == 0
        assert stored.max_uses == 0
        assert stored.temporary is False
        assert stored.expires_at is None

        again = await cached.widget()
        await env.settle()
        assert again.invite_url == first_url
        assert len([item for item in _gateway(env) if item[1] == "INVITE_CREATE"]) == 1

        invite = await bot.fetch_invite(first_code)
        await invite.delete()
        await env.settle()
        regenerated = await cached.widget()
        await env.settle()
        second_code = regenerated.invite_url.rsplit("/", 1)[1]
        assert second_code != first_code
        assert len([item for item in _gateway(env) if item[1] == "INVITE_CREATE"]) == 2
        assert env.backend.get_invite(second_code).channel_id == voice.id

        await cached.edit_widget(channel=cached.get_channel(stage.id))
        await env.settle()
        stage_widget = await cached.widget()
        await env.settle()
        third_code = stage_widget.invite_url.rsplit("/", 1)[1]
        assert third_code != second_code
        assert env.backend.get_invite(third_code).channel_id == stage.id
        assert len([item for item in _gateway(env) if item[1] == "INVITE_CREATE"]) == 3

        await cached.edit_widget(enabled=False)
        await env.settle()
        with pytest.raises(discord.Forbidden) as error:
            await cached.widget()
        assert (error.value.status, error.value.code) == (403, 50004)
        assert len([item for item in _gateway(env) if item[1] == "INVITE_CREATE"]) == 3


async def test_pycord_widget_disabled_unknown_guild_and_unknown_presence():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Widget States")
        voice = guild.create_voice_channel("Voice")
        alice = env.create_user("alice")
        guild.add_member(alice)
        await env.settle()
        cached = bot.get_guild(guild.id)

        with pytest.raises(discord.Forbidden) as error:
            await cached.widget()
        assert (error.value.status, error.value.code) == (403, 50004)
        with pytest.raises(discord.Forbidden) as error:
            await bot.fetch_widget(guild.id)
        assert error.value.code == 50004
        with pytest.raises(discord.NotFound) as error:
            await bot.fetch_widget(999999999999999999)
        assert (error.value.status, error.value.code) == (404, 10004)

        await cached.edit_widget(enabled=True, channel=cached.get_channel(voice.id))
        await env.settle()
        before_events = _gateway(env)
        with pytest.raises(mockcord.SetupError) as error:
            await cached.widget()
        assert "no presence fixture" in str(error.value)
        assert str(alice.id) in str(error.value)
        assert guild.invites() == []
        assert _gateway(env) == before_events

        _seed_all_offline(guild)
        guild.seed_presence(alice, status=None)
        with pytest.raises(mockcord.SetupError) as error:
            await cached.widget()
        assert "explicitly unknown" in str(error.value)
        assert str(alice.id) in str(error.value)
        assert guild.invites() == []
        assert _gateway(env) == before_events

        guild.seed_presence(alice, status="online")
        widget = await cached.widget()
        await env.settle()
        assert [member.name for member in widget.members] == ["alice"]
        assert guild.invites()


async def test_pycord_seed_presence_validation_and_no_events():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Presence Fixture")
        other = env.create_guild("Other")
        alice = env.create_user("alice")
        guild.add_member(alice)
        outsider = env.create_user("outsider")
        other.add_member(outsider)
        await env.settle()
        before = _gateway(env)

        presence = guild.seed_presence(alice, status=discord.Status.idle)
        assert presence.status == "idle"
        guild.seed_presence(alice, status="online")
        guild.seed_presence(alice, status=None)
        assert env.backend.get_guild(guild.id).presences[alice.id].status is None
        assert _gateway(env) == before

        for bad_member in (env.create_user("not-member"), outsider, True):
            with pytest.raises(mockcord.SetupError):
                guild.seed_presence(bad_member, status="online")
        for bad_status in ("streaming", "away", 1):
            with pytest.raises(mockcord.SetupError):
                guild.seed_presence(alice, status=bad_status)
        assert env.backend.get_guild(guild.id).presences[alice.id].status is None
        assert _gateway(env) == before


async def test_pycord_widget_state_is_isolated_between_guilds_and_worlds():
    first_guild_id = 111111111111111111
    second_guild_id = 222222222222222222
    first_bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(first_bot) as first:
        first_guild = first.create_guild("First", id=first_guild_id)
        second_guild = first.create_guild("Second", id=second_guild_id)
        first_voice = first_guild.create_voice_channel("First Voice")
        second_voice = second_guild.create_voice_channel("Second Voice")
        alice = first.create_user("alice")
        bob = first.create_user("bob")
        first_guild.add_member(alice)
        second_guild.add_member(bob)
        await first.settle()
        _seed_all_offline(first_guild)
        _seed_all_offline(second_guild)
        first_guild.seed_presence(alice, status="online")
        second_guild.seed_presence(bob, status="idle")
        first_cached = first_bot.get_guild(first_guild.id)
        second_cached = first_bot.get_guild(second_guild.id)
        await first_cached.edit_widget(enabled=True, channel=first_cached.get_channel(first_voice.id))
        await second_cached.edit_widget(enabled=True, channel=second_cached.get_channel(second_voice.id))
        await first.settle()

        first_raw = await _raw_widget(first_bot, first_guild.id)
        second_raw = await _raw_widget(first_bot, second_guild.id)
        assert first_raw["presence_count"] == 1
        assert second_raw["presence_count"] == 1
        assert [channel["name"] for channel in first_raw["channels"]] == ["First Voice"]
        assert [channel["name"] for channel in second_raw["channels"]] == ["Second Voice"]
        assert first_raw["instant_invite"] != second_raw["instant_invite"]
        first_invite = first_raw["instant_invite"].rsplit("/", 1)[1]
        second_invite = second_raw["instant_invite"].rsplit("/", 1)[1]
        assert env_invite_channel(first, first_invite) == first_voice.id
        assert env_invite_channel(first, second_invite) == second_voice.id

        first_guild.seed_presence(alice, status="offline")
        assert (await _raw_widget(first_bot, first_guild.id))["presence_count"] == 0
        assert (await _raw_widget(first_bot, second_guild.id))["presence_count"] == 1

        await first_cached.edit_widget(enabled=False)
        await first.settle()
        with pytest.raises(discord.Forbidden):
            await first_cached.widget()
        assert (await _raw_widget(first_bot, second_guild.id))["presence_count"] == 1

    second_bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(second_bot) as second:
        world_guild = second.create_guild("First", id=first_guild_id)
        outsider = second.create_user("outsider")
        world_guild.add_member(outsider)
        await second.settle()
        cached_world = second_bot.get_guild(first_guild_id)
        with pytest.raises(discord.Forbidden):
            await cached_world.widget()
        _seed_all_offline(world_guild)
        await cached_world.edit_widget(enabled=True)
        await second.settle()
        raw = await _raw_widget(second_bot, first_guild_id)
        assert raw["presence_count"] == 0
        assert raw["members"] == []
        assert raw["instant_invite"] is None
        assert world_guild.invites() == []


def env_invite_channel(env, code):
    return env.backend.get_invite(code).channel_id
