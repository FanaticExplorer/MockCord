import discord

import mockcord


async def test_pycord_designer_view_button_timeout_uses_virtual_time():
    bot = discord.Bot(intents=discord.Intents.default())
    timed_out = []

    @bot.slash_command(description="Show timed component v2 view")
    async def show(ctx):
        view = discord.ui.DesignerView(discord.ui.Container(discord.ui.TextDisplay("Wait")), timeout=5)
        button = discord.ui.Button(label="Wait", custom_id="designer-wait")

        async def callback(interaction):
            await interaction.response.send_message("Active")

        button.callback = callback
        view.add_item(discord.ui.Container(discord.ui.ActionRow(button)))

        async def on_timeout():
            timed_out.append(True)

        view.on_timeout = on_timeout
        await ctx.respond(view=view)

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
