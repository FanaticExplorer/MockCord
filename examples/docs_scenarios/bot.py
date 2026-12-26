"""A small notes bot used by the complete documentation scenario project."""

from collections.abc import Callable

import discord
from discord.ext import commands

COOLDOWN_SECONDS = 60


class AddNoteModal(discord.ui.Modal):
    """Collect one note and save it for the user who submitted the modal."""

    def __init__(self, save_note: Callable[[int, str], None]) -> None:
        super().__init__(title="Add a note")
        self.note = discord.ui.InputText(label="Note", custom_id="note")
        self.add_item(self.note)
        self._save_note = save_note

    async def callback(self, interaction: discord.Interaction) -> None:
        note = self.note.value or ""
        self._save_note(interaction.user.id, note)
        await interaction.response.send_message(f"Saved note: {note}", ephemeral=True)


class NotesPanel(discord.ui.View):
    """A short-lived panel whose button opens the add-note modal."""

    def __init__(self, save_note: Callable[[int, str], None]) -> None:
        super().__init__(timeout=COOLDOWN_SECONDS)
        self._save_note = save_note

    @discord.ui.button(label="Add note", custom_id="notes:add", style=discord.ButtonStyle.primary)
    async def add_note(self, button: discord.ui.Button, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(AddNoteModal(self._save_note))


def create_bot() -> commands.Bot:
    """Build a fresh Pycord bot without connecting to Discord."""
    intents = discord.Intents.default()
    intents.message_content = True
    bot = commands.Bot(command_prefix="!", intents=intents)
    notes: dict[int, list[str]] = {}

    def save_note(user_id: int, note: str) -> None:
        notes.setdefault(user_id, []).append(note)

    @bot.slash_command(description="Open the notes panel")
    async def notes_panel(ctx: discord.ApplicationContext) -> None:
        await ctx.respond("Your notes panel", view=NotesPanel(save_note))

    @bot.slash_command(description="Show your note count privately")
    async def note_status(ctx: discord.ApplicationContext) -> None:
        count = len(notes.get(ctx.author.id, []))
        await ctx.respond(f"You have {count} saved note(s).", ephemeral=True)

    @bot.slash_command(description="Greet someone")
    async def greet(ctx: discord.ApplicationContext, name: str) -> None:
        await ctx.respond(f"Hello, {name}!")

    @bot.slash_command(description="Post a moderator note")
    @commands.has_role("Moderator")
    async def moderator_note(ctx: discord.ApplicationContext) -> None:
        await ctx.respond("Moderator access granted.", ephemeral=True)

    @moderator_note.error
    async def moderator_note_error(ctx: discord.ApplicationContext, error: Exception) -> None:
        if isinstance(error, commands.MissingRole):
            await ctx.respond(f"You need the {error.missing_role} role.", ephemeral=True)
            return
        raise error

    @bot.slash_command(description="Post an announcement")
    async def announce(ctx: discord.ApplicationContext, message: str) -> None:
        await ctx.channel.send(message)
        await ctx.respond("Announcement posted.")

    @bot.command()
    @commands.cooldown(1, COOLDOWN_SECONDS, commands.BucketType.user)
    async def claim(ctx: commands.Context) -> None:
        await ctx.send("Daily note claimed.")

    @claim.error
    async def claim_error(ctx: commands.Context, error: Exception) -> None:
        if isinstance(error, commands.CommandOnCooldown):
            await ctx.send(f"Slow down. Try again in {error.retry_after:.0f} seconds.")
            return
        raise error

    return bot


if __name__ == "__main__":
    import os

    create_bot().run(os.environ["DISCORD_TOKEN"])
