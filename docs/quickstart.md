---
title: "Quickstart"
description: "Install MockCord, expose a Pycord bot factory, and run complete offline interaction tests with pytest."
---

# Quickstart

This walkthrough creates a clean bot project with a bot factory, a pytest fixture, and two complete tests. Every code block marked "complete" below is meant to be saved as shown and run together.

## 1. Install and configure pytest

From the root of your bot project, install MockCord into the Python environment your tests use. The default install includes pytest and pytest-asyncio:

```bash
pip install mockcord-pycord
```

If you are contributing to MockCord itself, the [installation guide](installation.md#install-from-source) shows how to install a source checkout instead.

Create `pyproject.toml` in the bot project:

```toml
[tool.pytest.ini_options]
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "function"
```

This lets pytest-asyncio run bare `async def test_...` functions and keeps async fixtures on the function-scoped test loop.

## 2. Create the bot factory

Save this as `mybot.py`. It defines two commands used by the tests below: the prefix command `!ping` and the slash command `/ban`.

```python
# mybot.py
import discord
from discord.ext import commands


def create_bot() -> commands.Bot:
    intents = discord.Intents.default()
    intents.message_content = True
    intents.members = True
    bot = commands.Bot(command_prefix="!", intents=intents)

    @bot.command()
    async def ping(ctx: commands.Context) -> None:
        await ctx.send("Pong!")

    @bot.slash_command(description="Ban a member")
    async def ban(
        ctx: discord.ApplicationContext,
        user: discord.Member,
        reason: str = "no reason",
    ) -> None:
        interaction = ctx.interaction
        if not interaction.permissions.ban_members:
            await interaction.response.send_message("You can't do that.", ephemeral=True)
            return
        await user.ban(reason=reason)
        await interaction.response.send_message(
            f"Banned {user.mention}: {reason}",
            ephemeral=True,
        )

    return bot
```

The production entry point can still call `create_bot().run(token)`. Tests call `create_bot()` only.

## 3. Connect the fixture

Save this as `tests/conftest.py`. The bundled plugin supplies `mockcord_env`, which starts the bot against a fresh virtual Discord and shuts it down after each test.

```python
# tests/conftest.py
import pytest_asyncio

from mybot import create_bot


@pytest_asyncio.fixture
async def mockcord_bot():
    return create_bot()
```

## 4. Write the ping test

Create `tests/test_bot.py` while you work through the next sections. First, the prefix-command test:

```python
# tests/test_bot.py
import discord


async def test_ping(mockcord_env):
    channel = mockcord_env.create_guild().create_text_channel("general")
    alice = mockcord_env.guild.add_member(mockcord_env.create_user("alice"))

    await alice.send(channel, "!ping")

    assert channel.last_message.content == "Pong!"
```

`mockcord_env.guild` is the first guild created in the environment. This test does not keep the handle returned by `create_guild()`, so it uses that accessor to add the member to the same guild.

## 5. Add the permission-checked slash test

The second complete test needs the bot to sync its slash commands first:

```python
async def test_ban_requires_permission(mockcord_env):
    await mockcord_env.bot.sync_commands()

    guild = mockcord_env.create_guild()
    channel = guild.create_text_channel("mod")
    mods = guild.create_role("Mods", permissions=discord.Permissions(ban_members=True))
    mod = guild.add_member(mockcord_env.create_user("mod"), roles=[mods])
    rando = guild.add_member(mockcord_env.create_user("rando"))
    target = guild.add_member(mockcord_env.create_user("spammer"))

    denied = await rando.slash(channel, "ban", user=target)
    assert denied.response.content == "You can't do that."
    assert guild.get_ban(target) is None

    allowed = await mod.slash(channel, "ban", user=target, reason="spam")
    assert allowed.ephemeral
    assert allowed.response.content == f"Banned {target.mention}: spam"
    assert guild.get_ban(target) is not None
```

## 6. Run both tests

From the bot project root:

```bash
python -m pytest
```

Contributors working inside the MockCord source checkout can run the bundled example suite with `uv run pytest examples`. The `examples/` folder exists only in the source checkout.

The prefix test sends a message through the gateway and lets Pycord parse it and run the command. The slash test syncs the command tree, checks the user's permissions, dispatches the interaction, and reads the resulting Discord state. Actor calls settle the bot's work before returning, so no sleep is needed.

## Partial examples

Snippets elsewhere in the documentation are often partial. They assume the bot and command being discussed exist. When a snippet is complete and runnable on its own, the page says so. The [complete notes-bot project](guides/example-scenarios.md) is fully displayed here and has its own pytest configuration, six focused tests, and a standalone script. The example bot and tests in the source checkout (`examples/bot.py`, `examples/test_bot.py`) are runnable too, but those contributor files are not displayed on this site.

The [core concepts page](concepts.md) explains the builder, actor, and query model in detail. For fault-injection examples that depend on a particular bot command, see [Error diagnostics](guides/diagnostics.md).

## Where to go next

- [Core concepts](concepts.md)
- [Messages and prefix commands](guides/messages.md)
- [Slash commands and interactions](guides/testing-slash-commands.md)
- [Fixtures and configuration](guides/fixtures.md)
- [Complete example: a notes bot](guides/example-scenarios.md)
- [Recipes](cookbook.md)
