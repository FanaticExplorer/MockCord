import discord
import pytest

import mockcord


async def test_pycord_designer_view_button_select_and_modal_flow():
    bot = discord.Bot(intents=discord.Intents.default())
    seen = {}

    class Form(discord.ui.Modal):
        def __init__(self):
            super().__init__(title="Details")
            self.add_item(discord.ui.InputText(label="Name", custom_id="name"))

        async def callback(self, interaction):
            seen["name"] = self.children[0].value
            await interaction.response.send_message("saved")

    @bot.slash_command(description="Component interactions")
    async def panel(ctx):
        view = discord.ui.DesignerView()
        button = discord.ui.Button(label="Open", custom_id="open", id=11)
        select = discord.ui.Select(
            custom_id="choice",
            options=[discord.SelectOption(label="Red", value="red")],
            id=12,
        )

        async def open_form(interaction):
            await interaction.response.send_modal(Form())

        async def choose(interaction):
            seen["choice"] = interaction.data["values"]
            await interaction.response.send_message("picked")

        button.callback = open_form
        select.callback = choose
        view.add_item(
            discord.ui.Container(discord.ui.Section(discord.ui.TextDisplay("Choose"), accessory=button))
        )
        view.add_item(discord.ui.Container(discord.ui.ActionRow(select)))
        await ctx.respond(view=view)

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()

        result = await alice.slash(channel, "panel")
        picked = await alice.select(result.response.message, ["red"], custom_id="choice")
        assert picked.response.content == "picked"
        assert seen["choice"] == ["red"]

        opened = await alice.click(result.response.message, custom_id="open")
        submitted = await alice.submit_modal(opened, {"name": "Alice"})
        assert submitted.response.content == "saved"
        assert seen["name"] == "Alice"


async def test_pycord_component_actor_rejects_ambiguous_disabled_and_invalid_select():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        view = discord.ui.View()
        view.add_item(discord.ui.Button(label="Same", custom_id="a"))
        view.add_item(discord.ui.Button(label="Same", custom_id="b"))
        view.add_item(discord.ui.Button(label="Disabled", custom_id="disabled", disabled=True))
        view.add_item(
            discord.ui.Select(
                custom_id="choice",
                options=[
                    discord.SelectOption(label="Red", value="red"),
                    discord.SelectOption(label="Blue", value="blue"),
                ],
                max_values=2,
            )
        )
        message = await env.bot.get_channel(channel.id).send(view=view)
        with pytest.raises(mockcord.SetupError, match="Ambiguous"):
            await alice.click(message, label="Same")
        with pytest.raises(mockcord.SetupError, match="disabled"):
            await alice.click(message, custom_id="disabled")
        with pytest.raises(mockcord.SetupError, match="between 1 and 2"):
            await alice.select(message, [], custom_id="choice")
        with pytest.raises(mockcord.SetupError, match="duplicate values"):
            await alice.select(message, ["red", "red"], custom_id="choice")
