import discord

import mockcord


async def test_pycord_empty_autocomplete_response_is_distinct_from_no_response():
    bot = discord.Bot(intents=discord.Intents.default())

    async def suggestions(ctx):
        return []

    @bot.slash_command(description="Search")
    async def search(ctx, query: discord.Option(str, autocomplete=suggestions)):
        await ctx.respond(query)

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        choices = await alice.autocomplete(channel, "search", "query", "missing")
        assert choices == []
        result = await alice.slash(channel, "search", query="missing")
        assert result.response.content == "missing"
        assert result.autocomplete_choices is None


async def test_pycord_message_context_menu_receives_target_message():
    bot = discord.Bot(intents=discord.Intents.default())

    @bot.message_command(name="Inspect Message")
    async def inspect_message(ctx, message):
        await ctx.respond(f"Message: {message.content}", ephemeral=True)

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        target = await alice.send(channel, "target payload")
        await bot.sync_commands()
        result = await alice.context_menu(channel, "Inspect Message", target)
        assert result.ephemeral
        assert result.response.content == "Message: target payload"
