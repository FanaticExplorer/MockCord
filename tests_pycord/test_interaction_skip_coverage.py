"""Pycord coverage for interaction and thread behavior."""

import discord

import mockcord


async def test_pycord_interaction_webhook_payload_and_owner_scope():
    bot = discord.Bot(intents=discord.Intents.default())
    seen = []

    @bot.slash_command(description="Check interaction webhook boundaries")
    async def inspect(ctx):
        await ctx.respond("owned", ephemeral=True)
        msg = await ctx.followup.send("followup", wait=True)
        seen.append((msg.content, msg.channel.id))
        await ctx.followup.delete_message(msg.id)

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        result = await alice.slash(channel, "inspect")
        assert result.response.content == "owned"
        assert result.response.flags.ephemeral
        assert seen[0][0] == "followup"
        assert seen[0][1] == channel.id


async def test_pycord_fetch_channel_returns_cached_thread():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        parent = guild.create_text_channel("general")
        cached_parent = bot.get_channel(parent.id)
        thread = await cached_parent.create_thread(name="discussion")
        fetched = await bot.fetch_channel(thread.id)
        assert isinstance(fetched, discord.Thread)
        assert fetched.id == thread.id
        assert fetched.parent_id == parent.id
