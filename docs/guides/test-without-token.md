---
title: "Test a Discord bot without a token or test server"
description: "Run Pycord bot tests offline with no Discord token, gateway connection, test guild, incident risk, or rate-limit workarounds."
---

# Test a Discord bot without a token or test server

MockCord substitutes an in-memory Discord for Pycord's HTTP and gateway transports. Pycord's models, parsers, commands, interactions, checks, views, and cache remain the real implementation; only the connection to Discord is missing.

## Why no token is needed

In production the path looks like this:

```text
bot code -> Pycord -> Discord HTTP and Gateway
```

A test substitutes one segment:

```text
bot code -> Pycord -> MockCord in-memory backend
```

`mockcord.run` logs the bot in without credentials and feeds Discord-shaped gateway events into Pycord's parsers. Outbound Discord HTTP and WebSocket connections are never made. You need no token, application, guild, or environment variable.

## Minimal offline test

```python
import discord
from discord.ext import commands

import mockcord


async def test_ready_without_discord():
    bot = commands.Bot(command_prefix="!", intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()

        assert bot.is_ready()
        assert bot.get_guild(guild.id) is not None
```

The MockCord source checkout also contains a bundled example suite for contributors. Those files are not part of the published package and are not displayed on this site:

```bash
# From a MockCord source checkout, with the plugin installed.
python -m pytest examples/test_bot.py -q
```

For a runnable project whose files are shown in full, use the [complete notes-bot example](example-scenarios.md).

## What this avoids

- tokens stored in a developer environment or CI job;
- tests that fail because the network failed;
- the gateway identify budget and REST rate-limit accounting;
- registering commands against a real application;
- cleanup of a shared test guild;
- automating a user account.

MockCord does not log in as a user or drive a Discord client. The tests have no external dependency and produce repeatable results.

## CI

Run your normal test command in CI. Install MockCord in the job with `pip install mockcord-pycord`, then run pytest. Do not add `DISCORD_TOKEN`; if a test asks for one, the test is not using the offline path. Contributors running the source suite can use `uv sync` followed by `uv run pytest`; pytest and pytest-asyncio are default dependencies.

## Boundaries

No offline simulator can show that Discord accepts a deployed command list or that production credentials still work. Keep those deployment checks small and separate. The broad behavioral suite that runs on every change is what MockCord is for.

Which Discord operations are implemented, and where the limits are, is recorded in the [parity matrix](../parity-matrix.md).

## Continue

- [Test a Pycord bot with pytest](testing-pycord-bots.md)
- [Fixtures and configuration](fixtures.md)
- [Architecture](../architecture.md)
- [Error diagnostics](diagnostics.md)
