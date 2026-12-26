"""Run the notes-bot flows without pytest."""

import asyncio

from bot import create_bot
from discord.ext import commands

import mockcord


async def main() -> None:
    async with mockcord.run(create_bot()) as env:
        channel = env.create_guild().create_text_channel("notes")
        alice = env.guild.add_member(env.create_user("alice"))

        panel = await alice.slash(channel, "notes_panel")
        assert panel.response is not None
        assert panel.response.content == "Your notes panel"
        opened = await alice.click(panel.response.message, custom_id="notes:add")
        assert opened.modal is not None
        submitted = await alice.submit_modal(opened, {"note": "buy milk"})
        mockcord.assert_responded(submitted, content="Saved note: buy milk", ephemeral=True)
        print("Modal response:", submitted.response.content)

        status = await alice.slash(channel, "note_status")
        mockcord.assert_responded(status, content="You have 1 saved note(s).", ephemeral=True)
        print("Private status:", status.response.content)

        await alice.send(channel, "!claim")
        mockcord.assert_sent(channel, content="Daily note claimed.")
        print("First claim:", channel.last_message.content)
        await alice.send(channel, "!claim")
        mockcord.assert_sent(channel, contains="Slow down.")
        print("Cooldown response:", channel.last_message.content)
        cooldown = mockcord.assert_error(env, commands.CommandOnCooldown)
        print("Cooldown error:", type(cooldown).__name__)

        await env.advance_time(60)
        await alice.send(channel, "!claim")
        mockcord.assert_sent(channel, content="Daily note claimed.")
        print("After 60 virtual seconds:", channel.last_message.content)


if __name__ == "__main__":
    asyncio.run(main())
