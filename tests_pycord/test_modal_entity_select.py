import discord
import pytest

import mockcord


async def test_pycord_designer_modal_entity_select_actor():
    bot = discord.Bot(intents=discord.Intents.default())
    seen = []

    def make_modal():
        class MemberModal(discord.ui.DesignerModal):
            def __init__(self):
                super().__init__(
                    discord.ui.Label(
                        label="Member",
                        item=discord.ui.Select(
                            select_type=discord.ComponentType.user_select,
                            custom_id="member",
                        ),
                    ),
                    title="Select",
                )

            async def callback(self, interaction):
                seen.append([member.id for member in self.children[0].item.values])
                await interaction.response.send_message("selected")

        return MemberModal()

    @bot.slash_command(description="Open entity modal")
    async def entity(ctx):
        await ctx.send_modal(make_modal())

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        bob = guild.add_member(env.create_user("bob"))
        await bot.sync_commands()

        shown = await alice.slash(channel, "entity")
        with pytest.raises(mockcord.SetupError, match=r"USER_SELECT expects"):
            await alice.submit_modal(shown, {"member": ["alice"]})
        assert seen == []
        submitted = await alice.submit_modal(shown, {"member": [bob]})
        assert submitted.response.content == "selected"
        assert seen == [[bob.id]]
