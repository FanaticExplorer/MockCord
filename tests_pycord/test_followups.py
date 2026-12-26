import discord

import mockcord


async def test_followup_edit_fetch_and_delete():
    bot = discord.Bot(intents=discord.Intents.default())
    application_id = None

    @bot.slash_command(description="Exercise followup lifecycle")
    async def followups(ctx):
        await ctx.respond("original")
        message = await ctx.followup.send("first", wait=True)
        assert message.webhook_id == application_id
        await message.edit(content="edited")
        fetched = await ctx.followup.fetch_message(message.id)
        assert fetched.content == "edited"
        assert fetched.webhook_id == application_id
        await message.delete()

    async with mockcord.run(bot) as env:
        application_id = env.backend.application_id
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        result = await alice.slash(channel, "followups")
        assert result.response.content == "original"
        assert result.followups == []
        assert [message.content for message in channel.history()] == ["original"]


async def test_deferred_original_can_be_edited():
    bot = discord.Bot(intents=discord.Intents.default())

    @bot.slash_command(description="Complete a deferred response")
    async def later(ctx):
        await ctx.defer()
        await ctx.edit(content="completed")

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        result = await alice.slash(channel, "later")
        assert not result.deferred
        assert result.response.content == "completed"


async def test_original_response_can_be_edited_then_deleted():
    bot = discord.Bot(intents=discord.Intents.default())

    @bot.slash_command(description="Edit and delete the original")
    async def cleanup(ctx):
        await ctx.respond("original")
        await ctx.edit(content="edited")
        await ctx.delete()

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        await alice.slash(channel, "cleanup")
        assert channel.history() == []
