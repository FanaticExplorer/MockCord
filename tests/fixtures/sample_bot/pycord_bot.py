"""Pycord version of the shared integration-test bot."""

import asyncio
import datetime

import discord
from discord.ext import commands

from .events import Events
from .general import General


class ConfirmView(discord.ui.View):
    @discord.ui.button(label="Confirm", style=discord.ButtonStyle.danger)
    async def confirm(self, button, interaction):
        await interaction.response.edit_message(content="Deleted all data.", view=None)


class DeferEditView(discord.ui.View):
    @discord.ui.button(label="Slow Edit", custom_id="slow_edit")
    async def slow_edit(self, button, interaction):
        await interaction.response.defer()
        await interaction.edit_original_response(content="edited in place", view=None)


class FeedbackModal(discord.ui.Modal):
    def __init__(self):
        super().__init__(title="Feedback")
        self.add_item(discord.ui.InputText(label="Name", custom_id="name"))

    async def callback(self, interaction):
        await interaction.response.send_message(f"Thanks {self.children[0].value}")


class AssignView(discord.ui.View):
    @discord.ui.user_select(custom_id="who", min_values=1, max_values=2)
    async def who(self, select, interaction):
        await interaction.response.send_message(f"Picked {', '.join(u.display_name for u in select.values)}")

    @discord.ui.role_select(custom_id="role")
    async def role(self, select, interaction):
        await interaction.response.send_message(f"Role {select.values[0].name}")

    @discord.ui.channel_select(custom_id="chan")
    async def channel(self, select, interaction):
        await interaction.response.send_message(f"Channel {select.values[0].name}")


class PersistentView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Ping", custom_id="persistent:ping")
    async def ping(self, button, interaction):
        await interaction.response.send_message("pong")


class ExpiringView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=180)

    @discord.ui.button(label="Claim", custom_id="offer:claim")
    async def claim(self, button, interaction):
        await interaction.response.edit_message(content="Offer claimed!", view=None)

    async def on_timeout(self):
        if self.message is not None:
            await self.message.edit(content="Offer expired.", view=None)


class ColorView(discord.ui.View):
    @discord.ui.select(
        custom_id="color", options=[discord.SelectOption(label=c, value=c) for c in ("red", "green", "blue")]
    )
    async def pick(self, select, interaction):
        await interaction.response.send_message(f"Picked {select.values[0]}")


def create_bot() -> commands.Bot:
    intents = discord.Intents.default()
    intents.message_content = True
    intents.members = True
    bot = commands.Bot(command_prefix="!", intents=intents)
    bot.add_cog(General())
    bot.add_cog(Events())

    @bot.user_command(name="Report Member")
    async def report(ctx, member):
        await ctx.respond(f"Reported {member.display_name}", ephemeral=True)

    @bot.slash_command(description="Slow command that defers")
    async def slow(ctx):
        await ctx.defer()
        await ctx.followup.send("Done after a while")

    @bot.slash_command(description="Pauses before replying")
    async def paced(ctx):
        await ctx.defer()
        await asyncio.sleep(0.2)
        await ctx.followup.send("paced reply")

    @bot.slash_command(description="Time-limited offer with a button")
    async def offer(ctx):
        view = ExpiringView()
        await ctx.respond("Claim within 3 minutes!", view=view)
        view.message = await ctx.interaction.original_response()

    @bot.slash_command(name="defer-edit", description="Button that defers then edits in place")
    async def defer_edit(ctx):
        await ctx.respond("click me", view=DeferEditView())

    @bot.slash_command(name="delete-data", description="Delete your data")
    async def delete_data(ctx):
        await ctx.respond("Are you sure?", view=ConfirmView())

    @bot.slash_command(description="Give feedback")
    async def feedback(ctx):
        await ctx.send_modal(FeedbackModal())

    @bot.slash_command(description="Pick members, roles or channels")
    async def assign(ctx):
        await ctx.respond("Pick:", view=AssignView())

    @bot.slash_command(description="Pick a color")
    async def color(ctx):
        await ctx.respond("Pick:", view=ColorView())

    @bot.slash_command(description="Post a persistent control panel")
    async def panel(ctx):
        await ctx.respond("Panel", view=PersistentView())

    config = bot.create_group("config", "Configuration")

    @config.command(description="Set a key")
    async def set(ctx, key: str, value: str):
        await ctx.respond(f"{key}={value}")

    async def tag_suggestions(ctx):
        tags = ["python", "pytest", "asyncio"]
        current = ctx.value
        return [] if current == "empty" else [tag for tag in tags if current in tag]

    @bot.slash_command(description="Look up a tag")
    async def tag(ctx, name: discord.Option(str, autocomplete=tag_suggestions)):
        await ctx.respond(f"Tag: {name}")

    @bot.slash_command(description="Receive an uploaded file")
    async def upload(ctx, attachment: discord.Attachment):
        await ctx.respond(f"{attachment.filename}:{(await attachment.read()).decode()}")

    @bot.slash_command(name="option-check", description="Check slash option constraints")
    async def option_check(
        ctx,
        limit: discord.Option(int, min_value=1, max_value=10),
        label: discord.Option(str, min_length=2, max_length=5),
    ):
        await ctx.respond(f"{label}:{limit}")

    @bot.slash_command(description="Manage guild settings")
    async def manage_settings(ctx):
        await ctx.respond("Settings updated")

    @bot.slash_command(description="A command available in guilds and bot DMs")
    async def dm_greeting(ctx):
        await ctx.respond("Hello from the bot", ephemeral=True)

    @bot.slash_command(
        description="Only available in guilds",
        contexts={discord.InteractionContextType.guild},
    )
    async def guild_greeting(ctx):
        await ctx.respond("Hello from the guild")

    @bot.slash_command(description="Exercise common slash option types")
    async def picker_options(
        ctx,
        text: discord.Option(str, min_length=2, max_length=20),
        count: discord.Option(int, min_value=1, max_value=5),
        ratio: discord.Option(float, min_value=0.0, max_value=1.0),
        enabled: bool,
        user: discord.User,
        channel: discord.TextChannel,
        role: discord.Role,
        mentionable: discord.User,
        color: discord.Option(str, choices=["red", "blue"]),
    ):
        await ctx.respond(
            f"{text}:{count}:{ratio}:{enabled}:{user.name}:{channel.name}:"
            f"{role.name}:{mentionable.name}:{color}"
        )

    @bot.slash_command(description="Ban a member")
    async def ban(ctx, user: discord.Member, reason: str = "no reason"):
        if not ctx.interaction.permissions.ban_members:
            await ctx.respond("You can't do that.", ephemeral=True)
            return
        await user.ban(reason=reason)
        await ctx.respond(f"Banned {user.mention}: {reason}", ephemeral=True)

    @bot.slash_command(description="Time out a member")
    async def quiet(ctx, user: discord.Member):
        await user.timeout_for(datetime.timedelta(minutes=10))
        await ctx.respond(f"Timed out {user.display_name}")

    @bot.slash_command(name="recent-bans", description="List recently banned users from the audit log")
    async def recent_bans(ctx):
        names = [
            entry.target.name
            async for entry in ctx.guild.audit_logs(limit=5, action=discord.AuditLogAction.ban)
        ]
        await ctx.respond("Recent bans: " + (", ".join(names) if names else "none"), ephemeral=True)

    # Pycord binds View instances to the running loop during construction.
    # Some synchronous builder tests create a foreign fixture bot outside an
    # event loop; persistent registration is only needed during async runs.
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        pass
    else:
        bot.add_view(PersistentView())
    return bot
