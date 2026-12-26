"""A small but realistic community bot used by the example test suite.

It deliberately touches one of every interaction surface a real bot uses —
a prefix command, a cooldown, a permission-gated slash command, a modal, a
button confirm flow, and a persistent select menu — so the tests in
``test_bot.py`` show how to drive each one with MockCord.
"""

import time

import discord
from discord.ext import commands

#: Roles the persistent role panel can hand out.
PANEL_ROLES = ("Gamer", "Artist")

#: How long between daily reward claims (seconds).
DAILY_COOLDOWN = 60 * 60 * 24


class PanelModal(discord.ui.Modal):
    """Edit the panel message from the browser/actor flow."""

    def __init__(self) -> None:
        super().__init__(title="Edit panel")
        self.add_item(discord.ui.InputText(label="Panel title", custom_id="title", value="Pick your roles:"))

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.edit_message(content=self.children[0].value, view=RolePanel())


class FeedbackModal(discord.ui.Modal):
    """Collects a name and a comment, then thanks the user."""

    def __init__(self) -> None:
        super().__init__(title="Feedback")
        self.add_item(discord.ui.InputText(label="Your name", custom_id="name"))
        self.add_item(
            discord.ui.InputText(label="Comment", custom_id="comment", style=discord.InputTextStyle.paragraph)
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_message(f"Thanks {self.children[0].value}!", ephemeral=True)


class ConfirmView(discord.ui.View):
    """A throwaway confirm/cancel prompt (times out on its own)."""

    def __init__(self) -> None:
        super().__init__(timeout=60)

    @discord.ui.button(label="Confirm", style=discord.ButtonStyle.danger)
    async def confirm(self, button: discord.ui.Button, interaction: discord.Interaction) -> None:
        await interaction.response.send_message("Purged.")

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, button: discord.ui.Button, interaction: discord.Interaction) -> None:
        await interaction.response.send_message("Cancelled.")


class RolePanel(discord.ui.View):
    """A persistent self-assign role menu (``timeout=None`` so it survives restarts)."""

    def __init__(self) -> None:
        super().__init__(timeout=None)

    @discord.ui.select(
        custom_id="panel:roles",
        placeholder="Pick your roles",
        min_values=0,
        max_values=len(PANEL_ROLES),
        options=[discord.SelectOption(label=name) for name in PANEL_ROLES],
    )
    async def pick(self, select: discord.ui.Select, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        added = []
        for name in select.values:
            role = discord.utils.get(interaction.guild.roles, name=name)
            if role is not None:
                await interaction.user.add_roles(role)  # type: ignore[union-attr]
                added.append(name)
        await interaction.response.send_message(
            f"Updated roles: {', '.join(added) or 'none'}", ephemeral=True
        )

    @discord.ui.button(label="Edit panel", custom_id="panel:edit", style=discord.ButtonStyle.secondary)
    async def edit_panel(self, button: discord.ui.Button, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(PanelModal())


def create_bot() -> commands.Bot:
    intents = discord.Intents.default()
    intents.message_content = True
    intents.members = True
    bot = commands.Bot(command_prefix="!", intents=intents)

    # Keep a small record so tests can demonstrate ordinary message events.
    bot.seen_messages = []

    @bot.event
    async def on_message(message: discord.Message) -> None:
        if not message.author.bot:
            bot.seen_messages.append(message.content)
        await bot.process_commands(message)

    @bot.command()
    async def ping(ctx: commands.Context) -> None:
        await ctx.send("Pong!")

    last_claim: dict[int, float] = {}

    @bot.command()
    async def daily(ctx: commands.Context) -> None:
        now = time.monotonic()
        previous = last_claim.get(ctx.author.id)
        if previous is not None and now - previous < DAILY_COOLDOWN:
            await ctx.send("Already claimed — please wait until tomorrow.")
            return
        last_claim[ctx.author.id] = now
        embed = discord.Embed(title="Daily Reward", description="You claimed 100 coins!")
        await ctx.send(embed=embed)

    @bot.command()
    async def panel(ctx: commands.Context) -> None:
        await ctx.send("Pick your roles:", view=RolePanel())

    @bot.slash_command(description="Ban a member")
    async def ban(ctx: discord.ApplicationContext, user: discord.Member, reason: str = "no reason") -> None:
        interaction = ctx.interaction
        if not interaction.permissions.ban_members:
            await interaction.response.send_message("You can't do that.", ephemeral=True)
            return
        await user.ban(reason=reason)
        await interaction.response.send_message(f"Banned {user.mention}: {reason}", ephemeral=True)

    @bot.slash_command(description="Share feedback")
    async def feedback(ctx: discord.ApplicationContext) -> None:
        await ctx.send_modal(FeedbackModal())

    @bot.slash_command(description="Greet someone")
    async def greet(ctx: discord.ApplicationContext, name: str) -> None:
        await ctx.respond(f"Hello, {name}!")

    @bot.slash_command(description="Respond after doing some work")
    async def report(ctx: discord.ApplicationContext) -> None:
        await ctx.defer()
        await ctx.followup.send("Report ready.")

    @bot.slash_command(description="Delete recent messages")
    async def purge(ctx: discord.ApplicationContext) -> None:
        await ctx.respond("Really purge this channel?", view=ConfirmView())

    bot.add_view(RolePanel())  # re-attach the persistent view on (re)start
    return bot


if __name__ == "__main__":
    import os

    create_bot().run(os.environ["DISCORD_TOKEN"])
