"""Example test suite using the bundled pytest plugin's `mockcord_env` fixture.

Each test follows the same shape: build a world (synchronous builders), act as a
user (async actors), then assert on what the real bot did (queries).
"""

import discord
import pytest
from discord.ext import commands

import mockcord
from mockcord import assert_sent

from .bot import create_bot


async def test_ping(mockcord_env):
    channel = mockcord_env.create_guild().create_text_channel("general")
    alice = mockcord_env.guild.add_member(mockcord_env.create_user("alice"))

    await alice.send(channel, "!ping")

    assert channel.last_message.content == "Pong!"
    assert "!ping" in mockcord_env.bot.seen_messages


async def test_message_event_without_command(mockcord_env):
    channel = mockcord_env.create_guild().create_text_channel("general")
    alice = mockcord_env.guild.add_member(mockcord_env.create_user("alice"))

    await alice.send(channel, "Hello, bot!")

    assert mockcord_env.bot.seen_messages == ["Hello, bot!"]


async def test_slash_command_with_option(mockcord_env):
    channel = mockcord_env.create_guild().create_text_channel("general")
    alice = mockcord_env.guild.add_member(mockcord_env.create_user("alice"))

    result = await alice.slash(channel, "greet", name="Alice")

    assert result.response.content == "Hello, Alice!"


async def test_deferred_slash_followup(mockcord_env):
    channel = mockcord_env.create_guild().create_text_channel("general")
    alice = mockcord_env.guild.add_member(mockcord_env.create_user("alice"))

    result = await alice.slash(channel, "report")

    assert result.acknowledged
    assert result.response.content == "Report ready."


async def test_daily_cooldown(mockcord_env):
    channel = mockcord_env.create_guild().create_text_channel("general")
    alice = mockcord_env.guild.add_member(mockcord_env.create_user("alice"))

    await alice.send(channel, "!daily")
    assert_sent(channel, embed_title="Daily Reward")

    await alice.send(channel, "!daily")  # too soon — the cooldown blocks it
    assert_sent(channel, contains="wait")

    await mockcord_env.advance_time(60 * 60 * 24)  # a day, instantly
    await alice.send(channel, "!daily")
    assert_sent(channel, embed_title="Daily Reward")


async def test_ban_requires_permission(mockcord_env):
    guild = mockcord_env.create_guild()
    channel = guild.create_text_channel("mod")
    mods = guild.create_role("Mods", permissions=discord.Permissions(ban_members=True))
    mod = guild.add_member(mockcord_env.create_user("mod"), roles=[mods])
    rando = guild.add_member(mockcord_env.create_user("rando"))
    target = guild.add_member(mockcord_env.create_user("spammer"))

    denied = await rando.slash(channel, "ban", user=target)
    assert denied.response.content == "You can't do that."
    assert guild.get_ban(target) is None

    allowed = await mod.slash(channel, "ban", user=target, reason="spam")
    assert allowed.ephemeral
    assert allowed.response.content == f"Banned {target.mention}: spam"
    assert guild.get_ban(target) is not None


async def test_feedback_modal(mockcord_env):
    channel = mockcord_env.create_guild().create_text_channel("general")
    alice = mockcord_env.guild.add_member(mockcord_env.create_user("alice"))

    shown = await alice.slash(channel, "feedback")
    submitted = await alice.submit_modal(shown, {"name": "Alice", "comment": "Great bot!"})

    assert submitted.response.content == "Thanks Alice!"
    assert submitted.response.ephemeral


async def test_purge_confirm_button(mockcord_env):
    channel = mockcord_env.create_guild().create_text_channel("general")
    alice = mockcord_env.guild.add_member(mockcord_env.create_user("alice"))

    started = await alice.slash(channel, "purge")
    prompt = started.response.message

    confirmed = await alice.click(prompt, label="Confirm")
    assert confirmed.response.content == "Purged."


async def test_purge_cancel_button(mockcord_env):
    channel = mockcord_env.create_guild().create_text_channel("general")
    alice = mockcord_env.guild.add_member(mockcord_env.create_user("alice"))

    started = await alice.slash(channel, "purge")
    cancelled = await alice.click(started.response.message, label="Cancel")

    assert cancelled.response.content == "Cancelled."


async def test_role_panel_selects_multiple_roles(mockcord_env):
    guild = mockcord_env.create_guild()
    channel = guild.create_text_channel("roles")
    guild.create_role("Gamer")
    guild.create_role("Artist")
    alice = guild.add_member(mockcord_env.create_user("alice"))

    await alice.send(channel, "!panel")
    result = await alice.select(channel.last_message, ["Gamer", "Artist"], custom_id="panel:roles")

    assert result.response.ephemeral
    assert {role.name for role in alice.member.roles} >= {"Gamer", "Artist"}


async def test_role_panel_survives_restart(mockcord_env):
    guild = mockcord_env.create_guild()
    channel = guild.create_text_channel("roles")
    guild.create_role("Gamer")
    alice = guild.add_member(mockcord_env.create_user("alice"))

    await alice.send(channel, "!panel")
    panel = channel.last_message

    await mockcord_env.restart_bot(create_bot())  # a fresh bot re-attaches the view

    await alice.select(panel, ["Gamer"], custom_id="panel:roles")
    assert any(role.name == "Gamer" for role in alice.member.roles)


async def test_role_panel_edit_modal_updates_source_message(mockcord_env):
    channel = mockcord_env.create_guild().create_text_channel("roles")
    alice = mockcord_env.guild.add_member(mockcord_env.create_user("alice"))

    await alice.send(channel, "!panel")
    panel = channel.last_message

    shown = await alice.click(panel, custom_id="panel:edit")
    submitted = await alice.submit_modal(shown, {"title": "Updated panel"})

    assert submitted.response.message.content == "Updated panel"


async def test_env_is_strict_by_default(mockcord_env):
    assert mockcord_env.strict_sync is True


@pytest.mark.mockcord(strict_sync=False)
async def test_marker_forwards_options_to_run(mockcord_env):
    # The marker's kwargs reach mockcord.run(), so per-test config needs no
    # custom fixture.
    assert mockcord_env.strict_sync is False


async def test_sharded_bot_routes_guild_to_selected_shard():
    bot = commands.AutoShardedBot(
        command_prefix="!",
        intents=discord.Intents.default(),
        shard_count=2,
    )

    async with mockcord.run(bot) as env:
        guild = env.create_guild("Shard one", shard_id=1)

        assert (guild.id >> 22) % bot.shard_count == 1
        assert bot.get_shard(1) is not None
