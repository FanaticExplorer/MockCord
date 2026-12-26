import discord
import pytest

import mockcord


@pytest.mark.parametrize("webhook", [True, False])
async def test_external_interaction_reaches_gateway_and_reads(env, channel, alice, webhook):
    received = []

    @env.bot.listen("on_message")
    async def capture(message):
        received.append(message)

    if webhook:
        author = env.guild.create_webhook(channel, "DISBOARD")
        send = author.send
    else:
        author = env.create_user("External Bot", bot=True)
        env.guild.add_member(author)

        async def send(**kwargs):
            return await author.send_as_bot(channel, **kwargs)

    message = await send(
        embed=discord.Embed(description="Bump done!"),
        interaction_user=alice,
        interaction_name="bump",
    )
    fetched = await env.bot.get_channel(channel.id).fetch_message(message.id)
    history = channel.last_message
    for observed in (message, received[-1], fetched, history):
        assert observed.id == message.id
        assert observed.author.id == author.id
        assert observed.author.bot
        assert observed.webhook_id == (author.id if webhook else None)
        assert observed.type is discord.MessageType.application_command
        assert observed.interaction_metadata.user.id == alice.id
        assert observed.interaction_metadata.type is discord.InteractionType.application_command
        with pytest.warns(DeprecationWarning):
            legacy = observed.interaction
        assert legacy.name == "bump"
        assert legacy.user.id == alice.id
        assert legacy.id == observed.interaction_metadata.id
    assert len(received) == 1


async def test_modern_metadata_does_not_invent_legacy_name(env, channel, alice):
    hook = env.guild.create_webhook(channel)
    message = await hook.send("modern", interaction_user=alice.user)
    assert message.interaction_metadata.user.id == alice.id
    assert not hasattr(message.interaction_metadata, "name")
    with pytest.warns(DeprecationWarning):
        assert message.interaction is None

    plain = await hook.send("plain")
    assert plain.interaction_metadata is None
    with pytest.warns(DeprecationWarning):
        assert plain.interaction is None


async def test_external_fixture_rejects_invalid_inputs_before_sending(env, channel, alice):
    hook = env.guild.create_webhook(channel)
    foreign_env = mockcord.Env(discord.Bot())
    foreign = foreign_env.create_user("foreign")
    for kwargs in (
        {"interaction_user": foreign},
        {"interaction_user": object()},
        {"interaction_name": "bump"},
        {"interaction_user": alice, "interaction_name": ""},
    ):
        with pytest.raises(mockcord.SetupError):
            await hook.send("bad", **kwargs)
    with pytest.raises(mockcord.SetupError):
        await alice.user.send_as_bot(channel, "not a bot")
    outsider = env.create_user("outsider", bot=True)
    with pytest.raises(mockcord.SetupError):
        await outsider.send_as_bot(channel, "not a member")
    assert channel.last_message is None


async def test_bot_fixture_can_seed_where_member_cannot_send(env, alice):
    channel = env.guild.create_text_channel(
        "read-only", overwrites={env.guild.default_role: discord.PermissionOverwrite(send_messages=False)}
    )
    bot = env.create_user("External Bot", bot=True)
    member = env.guild.add_member(bot)
    with pytest.raises(mockcord.BackendError) as denied:
        await member.send(channel, "denied")
    assert denied.value.code == 50013
    assert channel.last_message is None

    seeded = await bot.send_as_bot(channel, "fixture", interaction_user=alice)
    assert seeded.author.id == bot.id
    assert seeded.interaction_metadata.user.id == alice.id


async def test_invalid_message_does_not_allocate_interaction_id(env, channel, alice, monkeypatch):
    hook = env.guild.create_webhook(channel)
    allocations = []
    snowflake = env.backend.snowflake

    def track_snowflake():
        allocations.append(True)
        return snowflake()

    monkeypatch.setattr(env.backend, "snowflake", track_snowflake)
    with pytest.raises(mockcord.BackendError):
        await hook.send("x" * 2001, interaction_user=alice)
    assert not allocations
    assert channel.last_message is None
