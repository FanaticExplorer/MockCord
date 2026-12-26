import asyncio
from datetime import timedelta

import discord
from discord.ext import commands

import mockcord


async def test_pycord_command_cooldown_resets_after_virtual_advance():
    intents = discord.Intents.default()
    intents.message_content = True
    bot = commands.Bot(command_prefix="!", intents=intents)

    @bot.command()
    @commands.cooldown(1, 60, commands.BucketType.user)
    async def daily(ctx):
        await ctx.send("Claimed")

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await alice.send(channel, "!daily")
        assert channel.last_message.content == "Claimed"
        await alice.send(channel, "!daily")
        assert any(isinstance(error, commands.CommandOnCooldown) for error in env.errors)
        await env.advance_time(60)
        await alice.send(channel, "!daily")
        assert channel.last_message.content == "Claimed"


async def test_pycord_asyncio_sleep_uses_virtual_clock():
    bot = discord.Bot(intents=discord.Intents.default())
    fired = []
    tasks = []

    @bot.slash_command(description="Schedule short work")
    async def schedule(ctx):
        async def delayed():
            await asyncio.sleep(10)
            fired.append(env.now())

        tasks.append(asyncio.create_task(delayed()))
        await ctx.respond("Scheduled")

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        start = env.now()
        await alice.slash(channel, "schedule")
        await env.advance_time(10)
        assert tasks[0].done()
        assert fired == [start + timedelta(seconds=10)]


async def test_pycord_view_timeout_runs_only_after_virtual_advance():
    bot = discord.Bot(intents=discord.Intents.default())
    timed_out = []

    class TimedView(discord.ui.View):
        def __init__(self):
            super().__init__(timeout=5)

        @discord.ui.button(label="Wait", custom_id="virtual-wait")
        async def wait(self, button, interaction):
            await interaction.response.send_message("Active")

        async def on_timeout(self):
            timed_out.append(True)

    @bot.slash_command(description="Show timed view")
    async def show(ctx):
        await ctx.respond("Wait", view=TimedView())

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        await alice.slash(channel, "show")
        await env.advance_time(4)
        assert timed_out == []
        await env.advance_time(1)
        assert timed_out == [True]
