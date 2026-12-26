---
title: "Test a Pycord bot with pytest"
description: "Use a bot factory and the bundled pytest fixtures to drive real Pycord commands, events, permissions, views, and cache behavior offline."
---

# Test a Pycord bot with pytest

A useful Pycord test runs the same command, event, cache, and permission paths as production. MockCord supplies the Discord side in memory. You do not need a bot token, a network connection, or a Discord test server.

## Install MockCord

From your bot project's Python environment, install MockCord. The default install includes pytest and pytest-asyncio:

```bash
pip install mockcord-pycord
```

If you are contributing to MockCord itself, the [installation guide](../installation.md#install-from-source) shows how to install a source checkout in editable mode instead.

Set pytest-asyncio to automatic mode in the project that runs the tests:

```toml
[tool.pytest.ini_options]
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "function"
```

## Make the bot constructible

Keep `bot.run(token)` outside the module path imported by tests. Return a fresh bot from a factory:

```python
# mybot.py
import discord
from discord.ext import commands


def create_bot() -> commands.Bot:
    intents = discord.Intents.default()
    intents.message_content = True
    bot = commands.Bot(command_prefix="!", intents=intents)

    @bot.command()
    async def ping(ctx: commands.Context) -> None:
        await ctx.send("Pong!")

    return bot
```

The production entry point can call `create_bot().run(token)`. Tests call `create_bot()`.

## Connect pytest

```python
# tests/conftest.py
import pytest_asyncio

from mybot import create_bot


@pytest_asyncio.fixture
async def mockcord_bot():
    return create_bot()
```

The bundled plugin supplies `mockcord_env`. It logs the bot in through Pycord's real startup path, dispatches lifecycle events, waits for ready, and shuts the environment down after the test. If you forget to define `mockcord_bot`, the fixture reports a usage error explaining what is missing.

For a folder you can copy as a whole, use the [complete notes-bot project](example-scenarios.md). It includes the bot factory, this fixture, pytest configuration, and tests for buttons, modals, permissions, diagnostics, and cooldowns.

## Exercise behavior as a user

```python
async def test_ping_command(mockcord_env):
    guild = mockcord_env.create_guild("Test Server")
    channel = guild.create_text_channel("general")
    alice = guild.add_member(mockcord_env.create_user("alice"))

    await alice.send(channel, "!ping")

    assert channel.last_message.content == "Pong!"
```

This test covers more than the command callback. Pycord parses the message, resolves the prefix, converts arguments, runs checks, invokes the command, sends an HTTP request, receives the resulting gateway event, and updates its cache.

## What belongs in a MockCord test

Use MockCord for behavior coupled to Discord:

- Prefix and application-command dispatch
- Converters, checks, and cooldowns
- Permissions, hierarchy, and channel visibility
- Interaction acknowledgement and followups
- Buttons, selects, modals, and view timeouts
- Gateway events, intents, and cache updates
- Error handlers and captured bot errors
- Shard routing

Keep pure calculations and application services in ordinary unit tests. Most projects benefit from both test styles.

## Fail loudly on missing behavior

An unsupported Discord operation raises `RouteNotImplemented`, naming the route. An unsupported request field raises `UnsupportedField`. MockCord does not return an empty success value for either. Check the [parity matrix](../parity-matrix.md) before relying on a route or event.

## Continue

- [Test without a Discord token](test-without-token.md)
- [Test slash commands and interactions](testing-slash-commands.md)
- [Choose simulation or mocks](mocks-vs-simulation.md)
- [AI coding agent workflow](ai-coding-agents.md)
- [Complete example: a notes bot](example-scenarios.md)
- [Quickstart](../quickstart.md)
