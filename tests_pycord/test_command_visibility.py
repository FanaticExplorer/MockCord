import discord
import pytest

import mockcord


async def test_pycord_default_permissions_hide_and_allow_command():
    bot = discord.Bot(intents=discord.Intents.default())

    @bot.slash_command(
        description="Moderator only",
        default_member_permissions=discord.Permissions(ban_members=True),
    )
    async def moderate(ctx):
        await ctx.respond("Allowed")

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        ordinary = guild.add_member(env.create_user("ordinary"))
        role = guild.create_role("moderator", permissions=discord.Permissions(ban_members=True))
        moderator = guild.add_member(env.create_user("moderator"), roles=[role])
        await bot.sync_commands()
        with pytest.raises(mockcord.SetupError):
            await ordinary.slash(channel, "moderate")
        result = await moderator.slash(channel, "moderate")
        assert result.response.content == "Allowed"


async def test_pycord_guild_command_is_hidden_outside_its_scope():
    bot = discord.Bot(intents=discord.Intents.default())

    @bot.slash_command(description="Guild scoped")
    async def local(ctx):
        await ctx.respond("Here")

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        user = guild.add_member(env.create_user("alice"))
        await bot.sync_commands(guild_ids=[guild.id])
        # A command explicitly registered to one guild cannot run in another.
        other_guild = env.create_guild("other")
        other_channel = other_guild.create_text_channel("general")
        other_user = other_guild.add_member(user.user)
        with pytest.raises(mockcord.SetupError):
            await other_user.slash(other_channel, "local")
        result = await user.slash(channel, "local")
        assert result.response.content == "Here"
