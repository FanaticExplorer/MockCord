# --8<-- [start:imports]
import discord
import pytest
from discord.ext import commands

import mockcord

# --8<-- [end:imports]


# --8<-- [start:test_button_opens_modal_and_submit_returns_response]
async def test_button_opens_modal_and_submit_returns_response(mockcord_env):
    channel = mockcord_env.create_guild().create_text_channel("notes")
    alice = mockcord_env.guild.add_member(mockcord_env.create_user("alice"))

    panel = await alice.slash(channel, "notes_panel")
    assert panel.response is not None
    assert panel.response.content == "Your notes panel"

    opened = await alice.click(panel.response.message, custom_id="notes:add")
    assert opened.modal is not None
    assert opened.modal["title"] == "Add a note"

    submitted = await alice.submit_modal(opened, {"note": "buy milk"})
    mockcord.assert_responded(submitted, content="Saved note: buy milk", ephemeral=True)

    status = await alice.slash(channel, "note_status")
    mockcord.assert_responded(status, content="You have 1 saved note(s).", ephemeral=True)


# --8<-- [end:test_button_opens_modal_and_submit_returns_response]


# --8<-- [start:test_ephemeral_response_is_visible_to_invoker_but_not_another_member]
async def test_ephemeral_response_is_visible_to_invoker_but_not_another_member(mockcord_env):
    channel = mockcord_env.create_guild().create_text_channel("notes")
    alice = mockcord_env.guild.add_member(mockcord_env.create_user("alice"))
    bob = mockcord_env.guild.add_member(mockcord_env.create_user("bob"))

    result = await alice.slash(channel, "note_status")
    mockcord.assert_responded(result, content="You have 0 saved note(s).", ephemeral=True)

    invoker_messages = [message.content for message in channel.history(viewer=alice)]
    bystander_messages = [message.content for message in channel.history(viewer=bob)]
    assert "You have 0 saved note(s)." in invoker_messages
    assert "You have 0 saved note(s)." not in bystander_messages


# --8<-- [end:test_ephemeral_response_is_visible_to_invoker_but_not_another_member]


# --8<-- [start:test_missing_required_slash_option_raises_option_error]
async def test_missing_required_slash_option_raises_option_error(mockcord_env):
    channel = mockcord_env.create_guild().create_text_channel("notes")
    alice = mockcord_env.guild.add_member(mockcord_env.create_user("alice"))

    accepted = await alice.slash(channel, "greet", name="Ada")
    assert accepted.response.content == "Hello, Ada!"

    with pytest.raises(mockcord.OptionError) as error:
        await alice.slash(channel, "greet")

    assert error.value.code == "option-required"
    assert error.value.option == "name"
    assert [message.content for message in channel.history(viewer=alice)] == ["Hello, Ada!"]


# --8<-- [end:test_missing_required_slash_option_raises_option_error]


# --8<-- [start:test_moderator_role_is_required_for_moderator_note]
async def test_moderator_role_is_required_for_moderator_note(mockcord_env):
    guild = mockcord_env.create_guild()
    channel = guild.create_text_channel("mod")
    moderators = guild.create_role("Moderator")
    alice = guild.add_member(mockcord_env.create_user("alice"))
    moderator = guild.add_member(mockcord_env.create_user("mod"), roles=[moderators])

    denied = await alice.slash(channel, "moderator_note")
    mockcord.assert_responded(denied, content="You need the Moderator role.", ephemeral=True)
    mockcord.assert_error(mockcord_env, commands.MissingRole, contains="Moderator")

    cursor = mockcord_env.error_cursor
    allowed = await moderator.slash(channel, "moderator_note")
    mockcord.assert_responded(allowed, content="Moderator access granted.", ephemeral=True)
    assert mockcord_env.errors_since(cursor) == ()


# --8<-- [end:test_moderator_role_is_required_for_moderator_note]


# --8<-- [start:test_injected_api_failure_is_captured_and_visible_in_diagnostics]
async def test_injected_api_failure_is_captured_and_visible_in_diagnostics(mockcord_env):
    channel = mockcord_env.create_guild().create_text_channel("announcements")
    alice = mockcord_env.guild.add_member(mockcord_env.create_user("alice"))
    mockcord_env.inject_error("POST", "/channels/*/messages", status=500, times=1)

    result = await alice.slash(channel, "announce", message="Maintenance at noon")

    assert not result.acknowledged
    failure = mockcord.assert_error(mockcord_env, discord.HTTPException, code=0)
    original = getattr(failure, "original", failure)
    assert original.status == 500

    posts = [
        entry
        for entry in mockcord_env.http_requests
        if entry.method == "POST" and entry.path == f"/channels/{channel.id}/messages"
    ]
    assert len(posts) == 1
    assert posts[0].json["content"] == "Maintenance at noon"

    transcript = mockcord_env.transcript()
    assert f"POST /channels/{channel.id}/messages" in transcript
    assert "Maintenance at noon" in transcript
    assert channel.history() == []


# --8<-- [end:test_injected_api_failure_is_captured_and_visible_in_diagnostics]


# --8<-- [start:test_cooldown_blocks_then_resets_after_sixty_seconds]
async def test_cooldown_blocks_then_resets_after_sixty_seconds(mockcord_env):
    channel = mockcord_env.create_guild().create_text_channel("notes")
    alice = mockcord_env.guild.add_member(mockcord_env.create_user("alice"))

    await alice.send(channel, "!claim")
    mockcord.assert_sent(channel, content="Daily note claimed.")

    await alice.send(channel, "!claim")
    mockcord.assert_sent(channel, contains="Slow down.")
    cooldown = mockcord.assert_error(mockcord_env, commands.CommandOnCooldown)
    assert 59 <= cooldown.retry_after <= 60

    cursor = mockcord_env.error_cursor
    await mockcord_env.advance_time(60)
    await alice.send(channel, "!claim")
    mockcord.assert_sent(channel, content="Daily note claimed.")
    assert mockcord_env.errors_since(cursor) == ()


# --8<-- [end:test_cooldown_blocks_then_resets_after_sixty_seconds]
