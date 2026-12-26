import discord


def test_pycord_exposes_component_v2_view_primitives():
    assert hasattr(discord.ui, "Container")
    assert hasattr(discord.ui, "Section")
    assert hasattr(discord.ui, "TextDisplay")


async def test_pycord_v2_nested_button_dispatch():
    bot = discord.Bot(intents=discord.Intents.default())
    seen = []

    @bot.slash_command(description="V2 panel")
    async def panel(ctx):
        button = discord.ui.Button(label="Open", custom_id="open", id=11)

        async def callback(interaction):
            seen.append(interaction.data["id"])
            await interaction.response.send_message("opened")

        button.callback = callback
        view = discord.ui.DesignerView(
            discord.ui.Container(discord.ui.Section(discord.ui.TextDisplay("Choose"), accessory=button), id=9)
        )
        await ctx.respond(view=view)

    async with __import__("mockcord").run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        result = await alice.slash(channel, "panel")
        await alice.click(result.response.message, custom_id="open")
        assert seen == [11]
