import discord
import pytest

import mockcord


async def test_pycord_webhook_helpers_use_fake_transport():
    intents = discord.Intents.default()
    bot = discord.Bot(intents=intents)
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        sdk_channel = bot.get_channel(channel.id)
        hook = await sdk_channel.create_webhook(name="SDK boundary")
        message = await hook.send("original", wait=True)
        assert message.webhook_id == hook.id
        assert (await sdk_channel.fetch_message(message.id)).content == "original"
        edited = await hook.edit_message(message.id, content="edited")
        assert edited.content == "edited"
        await hook.delete_message(message.id)
        with pytest.raises(discord.NotFound) as error:
            await hook.fetch_message(message.id)
        assert error.value.code == 10008


async def test_pycord_global_sticker_get_and_unknown_id():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        env.create_guild()
        sticker = env.guild.create_sticker("global wave", tags="wave")
        payload = await bot.http.get_sticker(sticker.id)
        assert int(payload["id"]) == sticker.id
        assert payload["name"] == "global wave"
        with pytest.raises(discord.NotFound) as error:
            await bot.http.get_sticker(sticker.id + 99999)
        assert error.value.code == 10060


async def test_pycord_role_member_counts_include_everyone_and_assigned_roles():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        red = guild.create_role("red")
        blue = guild.create_role("blue")
        guild.add_member(env.create_user("alice"), roles=[red])
        guild.add_member(env.create_user("bob"), roles=[red, blue])
        guild.add_member(env.create_user("carol"))

        counts = await bot.http.get_roles_member_counts(guild.id)
        # Guild bootstrap adds an owner and the bot; the bot has its own managed role.
        bot_role = next(role for role in env.backend.get_guild(guild.id).roles.values() if role.managed)
        assert counts == {
            str(guild.id): 5,
            str(red.id): 2,
            str(blue.id): 1,
            str(bot_role.id): 1,
        }

        with pytest.raises(discord.NotFound) as error:
            await bot.http.get_roles_member_counts(987654321012345678)
        assert error.value.code == 10004


async def test_pycord_interaction_helpers_share_http_session():
    bot = discord.Bot(intents=discord.Intents.default())
    observed = []

    @bot.slash_command(description="SDK compatibility boundary")
    async def boundary(ctx):
        await ctx.respond("original")
        observed.append((await ctx.interaction.original_response()).content)
        edited = await ctx.interaction.edit_original_response(content="edited")
        observed.append(edited.content)
        followup = await ctx.followup.send("followup", wait=True)
        observed.append((await ctx.followup.fetch_message(followup.id)).content)
        await ctx.followup.delete_message(followup.id)
        await ctx.interaction.delete_original_response()

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        result = await alice.slash(channel, "boundary")
        assert observed == ["original", "edited", "followup"]
        assert result.response is None
