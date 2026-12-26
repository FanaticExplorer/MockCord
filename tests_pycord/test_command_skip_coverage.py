import discord
from discord.ext import commands

import mockcord


async def test_pycord_cog_owned_slash_command_invokes_bound_method():
    bot = discord.Bot(intents=discord.Intents.default())
    calls = []

    class Tools(commands.Cog):
        @discord.slash_command(description="Owned by a cog")
        async def identify(self, ctx):
            calls.append(self)
            await ctx.respond("from cog")

    cog = Tools()
    bot.add_cog(cog)

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        result = await alice.slash(channel, "identify")
        assert result.response.content == "from cog"
        assert calls == [cog]


async def test_pycord_cog_application_error_hook_handles_owned_command():
    bot = discord.Bot(intents=discord.Intents.default())
    handled = []

    class Tools(commands.Cog):
        @discord.slash_command(description="Raises in a cog")
        async def broken(self, ctx):
            raise ValueError("cog failure")

        @broken.error
        async def broken_error(self, ctx, error):
            handled.append(error)
            await ctx.respond("handled by cog")

    bot.add_cog(Tools())

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        result = await alice.slash(channel, "broken")
        assert result.response.content == "handled by cog"
        assert len(handled) == 1
        assert str(getattr(handled[0], "original", handled[0])) == "cog failure"
        assert len(env.errors) == 1
        assert str(getattr(env.errors[0], "original", env.errors[0])) == "cog failure"


async def test_pycord_same_name_global_and_guild_slash_dispatch():
    bot = discord.Bot(intents=discord.Intents.default())
    calls = []

    @bot.slash_command(name="scope-probe", description="Global handler")
    async def global_probe(ctx):
        calls.append("global")
        await ctx.respond("global")

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))

        @bot.slash_command(name="scope-probe", description="Guild handler", guild_ids=[guild.id])
        async def guild_probe(ctx):
            calls.append("guild")
            await ctx.respond("guild")

        await bot.sync_commands()
        assert len(bot.pending_application_commands) == 2
        assert len(bot._application_commands) == 2
        assert env.backend.find_command("scope-probe", guild.id)["guild_id"] == str(guild.id)
        assert (
            env.backend.find_command("scope-probe", guild.id)["id"]
            != env.backend.find_command("scope-probe", None)["id"]
        )
        global_data = env.backend.find_command("scope-probe", None)
        guild_data = env.backend.find_command("scope-probe", guild.id)
        assert {global_data["id"], guild_data["id"]} == set(bot._application_commands)
        assert all(command.guild_ids is None for command in bot._application_commands.values())
        # The simulator routes the command ID to its matching guild handler.
        result = await alice.slash(channel, "scope-probe")
        assert result.response.content == "guild"
        assert calls == ["guild"]
        assert all(command.guild_ids is None for command in bot._application_commands.values())
