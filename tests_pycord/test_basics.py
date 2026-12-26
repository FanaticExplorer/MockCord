from datetime import timedelta

import discord
import pytest
from discord.ext import commands, tasks

import mockcord


async def test_message_command_and_button():
    intents = discord.Intents.default()
    intents.message_content = True
    bot = commands.Bot(command_prefix="!", intents=intents)
    seen = []

    @bot.event
    async def on_message(message):
        seen.append(message.content)
        await bot.process_commands(message)

    class Confirm(discord.ui.View):
        @discord.ui.button(label="Confirm", custom_id="confirm")
        async def confirm(self, button, interaction):
            await interaction.response.send_message("Clicked!")

    @bot.command()
    async def ping(ctx):
        await ctx.send("Pong!", view=Confirm())

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await alice.send(channel, "!ping")
        assert "!ping" in seen
        assert channel.last_message.content == "Pong!"
        result = await alice.click(channel.last_message, custom_id="confirm")
        assert result.acknowledged
        assert result.response.content == "Clicked!"


async def test_pycord_guild_search_members_rest_route():
    bot = commands.Bot(command_prefix="!", intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        guild.add_member(env.create_user("Alice"))
        guild.add_member(env.create_user("Alfred"))
        guild.add_member(env.create_user("Bob"), nick="Ally")
        sdk_guild = bot.get_guild(guild.id)
        matches = await sdk_guild.search_members("al", limit=2)
        assert {member.name for member in matches} == {"Alice", "Alfred"}
        nick_matches = await sdk_guild.search_members("alL")
        assert [member.nick for member in nick_matches] == ["Ally"]


async def test_slash_command_with_option():
    bot = discord.Bot(intents=discord.Intents.default())

    @bot.slash_command(description="Greet someone")
    async def greet(ctx, name: str):
        await ctx.respond(f"Hello, {name}!")

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        result = await alice.slash(channel, "greet", name="Alice")
        assert result.acknowledged
        assert result.response.content == "Hello, Alice!"


async def test_slash_defer_and_followup():
    bot = discord.Bot(intents=discord.Intents.default())

    @bot.slash_command(description="Respond after deferring")
    async def later(ctx):
        await ctx.defer()
        await ctx.followup.send("Finished")

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        result = await alice.slash(channel, "later")
        assert result.acknowledged
        assert result.response.content == "Finished"


async def test_modal_submission():
    bot = discord.Bot(intents=discord.Intents.default())

    class Feedback(discord.ui.Modal):
        def __init__(self):
            super().__init__(title="Feedback", custom_id="feedback")
            self.add_item(discord.ui.InputText(label="Answer", custom_id="answer"))

        async def callback(self, interaction):
            await interaction.response.send_message(f"Received: {self.children[0].value}")

    @bot.slash_command(description="Open feedback")
    async def feedback(ctx):
        await ctx.send_modal(Feedback())

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        shown = await alice.slash(channel, "feedback")
        result = await alice.submit_modal(shown, {"answer": "hello"})
        assert result.acknowledged
        assert result.response.content == "Received: hello"


async def test_button_callback_error_is_captured():
    bot = commands.Bot(command_prefix="!", intents=discord.Intents.all())

    class Broken(discord.ui.View):
        @discord.ui.button(label="Break", custom_id="break")
        async def broken(self, button, interaction):
            raise ValueError("button failed")

    @bot.command()
    async def show(ctx):
        await ctx.send("Click", view=Broken())

    async with mockcord.run(bot, check_errors=False) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await alice.send(channel, "!show")
        await alice.click(channel.last_message, custom_id="break")
        assert any(isinstance(error, ValueError) and str(error) == "button failed" for error in env.errors)


async def test_slash_callback_error_is_captured():
    bot = discord.Bot(intents=discord.Intents.default())

    @bot.slash_command(description="Fail")
    async def broken(ctx):
        raise ValueError("slash failed")

    async with mockcord.run(bot, check_errors=False) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        await alice.slash(channel, "broken")
        assert any(isinstance(getattr(error, "original", None), ValueError) for error in env.errors)


async def test_slash_local_error_handler_is_respected():
    bot = discord.Bot(intents=discord.Intents.default())
    handled = []

    @bot.slash_command(description="Fail")
    async def broken(ctx):
        raise ValueError("handled")

    @broken.error
    async def on_broken_error(ctx, error):
        handled.append(error)
        await ctx.respond("Handled")

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        result = await alice.slash(channel, "broken")
        assert result.response.content == "Handled"
        assert isinstance(handled[0].original, ValueError)
        assert env.errors == handled


async def test_view_timeout_uses_virtual_time():
    bot = commands.Bot(command_prefix="!", intents=discord.Intents.all())
    timed_out = []

    class TimedView(discord.ui.View):
        def __init__(self):
            super().__init__(timeout=5)

        @discord.ui.button(label="Wait", custom_id="wait")
        async def wait(self, button, interaction):
            await interaction.response.send_message("Active")

        async def on_timeout(self):
            timed_out.append(True)

    @bot.command()
    async def show(ctx):
        await ctx.send("Wait", view=TimedView())

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await alice.send(channel, "!show")
        await env.advance_time(4)
        assert not timed_out
        await env.advance_time(1)
        assert timed_out == [True]


async def test_shards_receive_messages_for_their_guilds():
    intents = discord.Intents.default()
    intents.message_content = True
    bot = commands.AutoShardedBot(command_prefix="!", intents=intents, shard_count=2)
    received = []

    @bot.event
    async def on_message(message):
        received.append((message.guild.shard_id, message.content))

    async with mockcord.run(bot) as env:
        for shard_id in (0, 1):
            guild = env.create_guild(shard_id=shard_id)
            channel = guild.create_text_channel("general")
            alice = guild.add_member(env.create_user(f"alice{shard_id}"))
            await alice.send(channel, f"shard {shard_id}")
        assert received == [(0, "shard 0"), (1, "shard 1")]


async def test_partial_shard_worker_only_caches_owned_guilds():
    intents = discord.Intents.default()
    bot = commands.AutoShardedBot(command_prefix="!", intents=intents, shard_count=4, shard_ids=[1, 3])

    async with mockcord.run(bot) as env:
        assert set(bot.shards) == {1, 3}
        owned = env.create_guild("owned", shard_id=3)
        unowned = env.create_guild("unowned", shard_id=2)
        await env.settle()
        assert bot.get_guild(owned.id) is not None
        assert bot.get_guild(unowned.id) is None
        with pytest.raises(ValueError, match="between 0 and 3"):
            env.create_guild(shard_id=4)
        with pytest.raises(ValueError, match="does not belong"):
            env.create_guild(id=owned.id, shard_id=1)


async def test_guild_name_edit_updates_cache_and_backend():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        handle = env.create_guild("Before")
        guild = bot.get_guild(handle.id)
        assert guild is not None
        await guild.edit(name="After")
        await env.settle()
        assert bot.get_guild(handle.id).name == "After"
        assert env.backend.get_guild(handle.id).name == "After"


async def test_bot_member_nickname_edit_uses_me_route():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        handle = env.create_guild()
        guild = bot.get_guild(handle.id)
        assert guild is not None
        await guild.me.edit(nick="Helper")
        await env.settle()
        assert env.backend.get_member(handle.id, bot.user.id).nick == "Helper"


async def test_member_timeout_updates_pycord_cache():
    intents = discord.Intents.default()
    intents.members = True
    bot = discord.Bot(intents=intents)
    async with mockcord.run(bot) as env:
        guild_handle = env.create_guild()
        actor = guild_handle.add_member(env.create_user("timeout target"))
        await env.settle()
        member = bot.get_guild(guild_handle.id).get_member(actor.id)
        until = env.now() + timedelta(minutes=5)
        await member.timeout(until)
        await env.settle()
        refreshed = bot.get_guild(guild_handle.id).get_member(actor.id)
        assert refreshed.communication_disabled_until == until
        assert refreshed.timed_out


async def test_role_position_cache_tracks_create_and_delete():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        handle = env.create_guild()
        guild = bot.get_guild(handle.id)
        low = await guild.create_role(name="low")
        mid = await guild.create_role(name="mid")
        await env.settle()
        assert env.backend.get_role(handle.id, low.id).position == 2
        assert guild.get_role(low.id).position == 2
        await mid.delete()
        await env.settle()
        assert env.backend.get_role(handle.id, low.id).position == 2
        assert guild.get_role(low.id).position == 1


async def test_pycord_bulk_ban_accepts_variadic_snowflakes():
    intents = discord.Intents.default()
    intents.members = True
    bot = discord.Bot(intents=intents)
    async with mockcord.run(bot) as env:
        handle = env.create_guild()
        first = handle.add_member(env.create_user("first"))
        second = handle.add_member(env.create_user("second"))
        await env.settle()
        guild = bot.get_guild(handle.id)
        successes, failures = await guild.bulk_ban(discord.Object(id=first.id), discord.Object(id=second.id))
        assert {item.id for item in successes} == {first.id, second.id}
        assert failures == []


async def test_pycord_bulk_ban_empty_rejected():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        handle = env.create_guild()
        guild = bot.get_guild(handle.id)
        with pytest.raises(ValueError):
            await guild.bulk_ban()


async def test_modal_callback_error_is_captured():
    bot = discord.Bot(intents=discord.Intents.default())

    class BrokenModal(discord.ui.Modal):
        def __init__(self):
            super().__init__(title="Broken", custom_id="broken-modal")
            self.add_item(discord.ui.InputText(label="Answer", custom_id="answer"))

        async def callback(self, interaction):
            raise ValueError("modal failed")

    @bot.slash_command(description="Open a broken modal")
    async def broken(ctx):
        await ctx.send_modal(BrokenModal())

    async with mockcord.run(bot, check_errors=False) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        shown = await alice.slash(channel, "broken")
        await alice.submit_modal(shown, {"answer": "test"})
        assert any(isinstance(error, ValueError) and str(error) == "modal failed" for error in env.errors)


async def test_shard_disconnect_reconnect_and_shutdown():
    intents = discord.Intents.default()
    intents.message_content = True
    bot = commands.AutoShardedBot(command_prefix="!", intents=intents, shard_count=2)
    seen = []

    @bot.event
    async def on_message(message):
        seen.append(message.content)

    async with mockcord.run(bot) as env:
        guild = env.create_guild(shard_id=1)
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        shard = bot.get_shard(1)
        await alice.send(channel, "before")
        await shard.disconnect()
        assert shard.is_closed()
        await alice.send(channel, "offline")
        joined = env.create_guild("joined offline", shard_id=1)
        await env.settle()
        assert bot.get_guild(joined.id) is None
        await shard.connect()
        await env.settle()
        assert not shard.is_closed()
        assert bot.get_guild(joined.id) is not None
        await alice.send(channel, "after")
        assert seen == ["before", "after"]
    assert not env._started
    assert not bot.shards


async def test_slash_group_and_option_validation():
    bot = discord.Bot(intents=discord.Intents.default())
    group = bot.create_group("math", "Math commands")

    @group.command(description="Double a number")
    async def double(ctx, number: int):
        await ctx.respond(str(number * 2))

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        result = await alice.slash(channel, "math double", number=7)
        assert result.response.content == "14"
        with pytest.raises(mockcord.OptionError):
            await alice.slash(channel, "math double", number="not a number")


async def test_nested_slash_group_and_unknown_leaf():
    bot = discord.Bot(intents=discord.Intents.default())
    root = bot.create_group("config", "Configuration commands")
    locale = root.create_subgroup("locale", "Locale settings")

    @locale.command(description="Set locale")
    async def set(ctx, language: str):
        await ctx.respond(f"locale={language}")

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        result = await alice.slash(channel, "config locale set", language="en")
        assert result.response.content == "locale=en"
        with pytest.raises(mockcord.SetupError, match="no subcommand path"):
            await alice.slash(channel, "config locale missing", language="en")


async def test_background_loop_uses_virtual_time():
    bot = commands.Bot(command_prefix="!", intents=discord.Intents.all())
    ticks = []

    @tasks.loop(seconds=5)
    async def tick():
        ticks.append(len(ticks))

    @bot.command()
    async def start(ctx):
        tick.start()
        await ctx.send("Started")

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await alice.send(channel, "!start")
        assert channel.last_message.content == "Started"
        # Zero-delay timers are scheduled at the next representable UTC tick.
        await env.advance_time(0.000001)
        assert ticks == [0]
        await env.advance_time(9.999999)
        assert ticks == [0, 1, 2]
        tick.cancel()


async def test_modal_timeout_uses_virtual_time():
    bot = discord.Bot(intents=discord.Intents.default())
    timed_out = []

    class TimedModal(discord.ui.Modal):
        def __init__(self):
            super().__init__(title="Timed", custom_id="timed-modal", timeout=5)
            self.add_item(discord.ui.InputText(label="Answer", custom_id="answer"))

        async def on_timeout(self):
            timed_out.append(True)

    @bot.slash_command(description="Open a timed modal")
    async def timed(ctx):
        await ctx.send_modal(TimedModal())

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        await alice.slash(channel, "timed")
        await env.advance_time(4)
        assert not timed_out
        await env.advance_time(1)
        assert timed_out == [True]


async def test_modal_custom_error_handler_runs():
    bot = discord.Bot(intents=discord.Intents.default())
    handled = []

    class BrokenModal(discord.ui.Modal):
        def __init__(self):
            super().__init__(title="Broken", custom_id="handled-modal")
            self.add_item(discord.ui.InputText(label="Answer", custom_id="answer"))

        async def callback(self, interaction):
            raise ValueError("handled modal")

        async def on_error(self, error, interaction):
            handled.append(error)
            await interaction.response.send_message("Handled")

    @bot.slash_command(description="Open modal")
    async def open_modal(ctx):
        await ctx.send_modal(BrokenModal())

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        shown = await alice.slash(channel, "open_modal")
        result = await alice.submit_modal(shown, {"answer": "test"})
        assert result.response.content == "Handled"
        assert len(handled) == 1 and str(handled[0]) == "handled modal"
        assert env.errors == handled


async def test_slash_ephemeral_deferred_response():
    bot = discord.Bot(intents=discord.Intents.default())

    @bot.slash_command(description="Private response")
    async def secret(ctx):
        await ctx.defer(ephemeral=True)
        await ctx.respond("Private")

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        bob = guild.add_member(env.create_user("bob"))
        await bot.sync_commands()
        result = await alice.slash(channel, "secret")
        assert result.ephemeral
        assert result.response.content == "Private"
        assert all(message.content != "Private" for message in channel.history(viewer=bob))


async def test_restart_bot_keeps_application_error_capture():
    bot = discord.Bot(intents=discord.Intents.default())

    @bot.slash_command(description="Fail")
    async def broken(ctx):
        raise ValueError("after restart")

    async with mockcord.run(bot, check_errors=False) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        await env.restart_bot()
        await alice.slash(channel, "broken")
        assert len(env.errors) == 1
        assert str(env.errors[0].original) == "after restart"


async def test_slash_default_permissions():
    bot = discord.Bot(intents=discord.Intents.default())

    @bot.slash_command(
        description="Moderator only", default_member_permissions=discord.Permissions(ban_members=True)
    )
    async def mod(ctx):
        await ctx.respond("Allowed")

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        role = guild.create_role("moderator", permissions=discord.Permissions(ban_members=True))
        moderator = guild.add_member(env.create_user("moderator"), roles=[role])
        await bot.sync_commands()
        with pytest.raises(mockcord.SetupError, match="not visible"):
            await alice.slash(channel, "mod")
        result = await moderator.slash(channel, "mod")
        assert result.response.content == "Allowed"


async def test_unsynced_slash_command_can_be_auto_registered():
    bot = discord.Bot(intents=discord.Intents.default(), auto_sync_commands=False)

    @bot.slash_command(description="Unsynced command")
    async def greet(ctx):
        await ctx.respond("Hello")

    @bot.slash_command(description="Another unsynced command")
    async def farewell(ctx):
        await ctx.respond("Goodbye")

    async with mockcord.run(bot, strict_sync=False) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        result = await alice.slash(channel, "greet")
        assert result.response.content == "Hello"
        result = await alice.slash(channel, "farewell")
        assert result.response.content == "Goodbye"
        assert (await alice.slash(channel, "greet")).response.content == "Hello"


async def test_unsynced_slash_command_is_rejected_in_strict_mode():
    bot = discord.Bot(intents=discord.Intents.default(), auto_sync_commands=False)

    @bot.slash_command(description="Unsynced command")
    async def greet(ctx):
        await ctx.respond("Hello")

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        with pytest.raises(mockcord.SetupError, match="never synced"):
            await alice.slash(channel, "greet")


async def test_set_command_permission_overrides_with_id():
    bot = discord.Bot(intents=discord.Intents.default())

    @bot.slash_command(description="Restricted command")
    async def restricted(ctx):
        await ctx.respond("Allowed")

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        command = env.backend.find_command("restricted", guild.id, 1)
        guild.set_command_permissions(int(command["id"]), {alice: False})
        with pytest.raises(mockcord.SetupError, match="not visible"):
            await alice.slash(channel, "restricted")


async def test_slash_autocomplete():
    bot = discord.Bot(intents=discord.Intents.default())

    async def suggestions(ctx):
        return [name for name in ("python", "pytest", "asyncio") if name.startswith(ctx.value)]

    @bot.slash_command(description="Search tags")
    async def tag(ctx, name: discord.Option(str, autocomplete=suggestions)):
        await ctx.respond(name)

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        choices = await alice.autocomplete(channel, "tag", "name", "py")
        assert [choice["name"] for choice in choices] == ["python", "pytest"]


async def test_user_context_menu():
    bot = discord.Bot(intents=discord.Intents.default())

    @bot.user_command(name="Inspect User")
    async def inspect_user(ctx, user):
        await ctx.respond(f"User: {user.name}")

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        bob = guild.add_member(env.create_user("bob"))
        await bot.sync_commands()
        result = await alice.context_menu(channel, "Inspect User", bob)
        assert result.response.content == "User: bob"


async def test_select_menu():
    intents = discord.Intents.default()
    intents.message_content = True
    bot = commands.Bot(command_prefix="!", intents=intents)

    class Color(discord.ui.View):
        @discord.ui.select(custom_id="color", options=[discord.SelectOption(label="Red", value="red")])
        async def color(self, select, interaction):
            await interaction.response.send_message(f"Picked {select.values[0]}")

    @bot.command()
    async def choose(ctx):
        await ctx.send("Choose", view=Color())

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await alice.send(channel, "!choose")
        result = await alice.select(channel.last_message, ["red"], custom_id="color")
        assert result.response.content == "Picked red"


async def test_persistent_button_after_restart():
    intents = discord.Intents.default()
    intents.message_content = True
    bot = commands.Bot(command_prefix="!", intents=intents)

    class Persistent(discord.ui.View):
        def __init__(self):
            super().__init__(timeout=None)

        @discord.ui.button(label="Ping", custom_id="persistent-ping")
        async def ping(self, button, interaction):
            await interaction.response.send_message("Pong")

    @bot.command()
    async def panel(ctx):
        await ctx.send("Panel", view=Persistent())

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await alice.send(channel, "!panel")
        message = channel.last_message
        await env.restart_bot()
        bot.add_view(Persistent())
        result = await alice.click(message, custom_id="persistent-ping")
        assert result.response.content == "Pong"


async def test_scheduled_event_intent_uses_pycord_name():
    intents = discord.Intents.default()
    intents.scheduled_events = True
    bot = discord.Bot(intents=intents)

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        start = env.now()
        event = guild.create_scheduled_event(
            "Event",
            start_time=(start + timedelta(hours=1)).isoformat(),
            end_time=(start + timedelta(hours=2)).isoformat(),
            entity_type=3,
            location="Here",
        )
        await env.settle()
        assert bot.get_guild(guild.id).get_scheduled_event(event.id) is not None
