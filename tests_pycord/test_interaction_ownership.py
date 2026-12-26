import discord
import pytest

import mockcord


async def test_pycord_interaction_embeds_and_followups_are_detached():
    bot = discord.Bot(intents=discord.Intents.default())
    observed = []

    @bot.slash_command(description="Check response ownership")
    async def owned(ctx):
        embed = discord.Embed(title="original").set_footer(text="original")
        await ctx.respond(embed=embed)
        original = await ctx.interaction.original_response()
        assert original.embeds[0].footer.text == "original"
        original.embeds[0].to_dict()["footer"]["text"] = "consumer"

        edited = await ctx.interaction.edit_original_response(embed=embed)
        assert edited.embeds[0].footer.text == "original"
        edited.embeds[0].to_dict()["footer"]["text"] = "edited consumer"

        followup = await ctx.followup.send(embed=embed, wait=True)
        assert followup.embeds[0].footer.text == "original"
        followup.embeds[0].to_dict()["footer"]["text"] = "followup consumer"
        embed.set_footer(text="caller mutation")
        observed.extend([original.id, followup.id])

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        await alice.slash(channel, "owned")
        await env.settle()
        assert len(observed) == 2
        for message_id in observed:
            stored = env.backend.get_message(channel.id, message_id)
            assert stored.embeds[0]["footer"]["text"] == "original"


async def test_pycord_interaction_helpers_share_simulated_transport_lifecycle():
    bot = discord.Bot(intents=discord.Intents.default())
    observed = []

    @bot.slash_command(description="Exercise interaction helpers")
    async def helper(ctx):
        await ctx.respond("original")
        original = await ctx.interaction.original_response()
        assert original.content == "original"
        edited = await ctx.interaction.edit_original_response(content="edited")
        assert edited.content == "edited"
        followup = await ctx.followup.send("followup", wait=True)
        fetched = await ctx.followup.fetch_message(followup.id)
        assert fetched.content == "followup"
        await ctx.followup.delete_message(followup.id)
        await ctx.interaction.delete_original_response()
        with pytest.raises(discord.NotFound) as error:
            await ctx.interaction.edit_original_response(content="cannot resurrect")
        assert (error.value.status, error.value.code) == (404, 10008)
        observed.append(True)

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        await alice.slash(channel, "helper")
        await env.settle()
        assert observed == [True]
        assert channel.history() == []
