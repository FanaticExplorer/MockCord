# MockCord

![MockCord logo](design/mockcord-logo/exports/mockcord.svg)

**Test your Pycord bot offline — no token, no network, no Discord server.**

MockCord runs your bot against an in-memory Discord. Commands, slash commands, buttons, modals, permissions, and the cache stay real, so you can act as a user and assert on what your bot did.

## 📦 Installation

```bash
pip install mockcord-pycord
```

The default install includes pytest and pytest-asyncio.

## 🚀 Quick start

Create one project folder and add these files. The tests import `create_bot` from `bot.py`.

```python
# bot.py
import discord
from discord.ext import commands


def create_bot() -> commands.Bot:
    intents = discord.Intents.default()
    intents.message_content = True
    bot = commands.Bot(command_prefix="!", intents=intents)

    @bot.slash_command(description="Greet someone")
    async def greet(ctx: discord.ApplicationContext, name: str) -> None:
        await ctx.respond(f"Hello, {name}!")

    return bot
```

### unittest

```python
# test_unittest.py
import unittest

import mockcord

from bot import create_bot


class GreetTest(unittest.IsolatedAsyncioTestCase):
    async def test_greet(self) -> None:
        async with mockcord.run(create_bot()) as env:
            await env.bot.sync_commands()
            guild = env.create_guild()
            channel = guild.create_text_channel("general")
            alice = guild.add_member(env.create_user("alice"))

            result = await alice.slash(channel, "greet", name="Alice")

            self.assertEqual(result.response.content, "Hello, Alice!")
```

Run:

```bash
python -m unittest test_unittest.py
```

### pytest

```python
# test_bot.py
import pytest
import pytest_asyncio

from bot import create_bot


@pytest_asyncio.fixture
async def mockcord_bot():
    return create_bot()


@pytest.mark.asyncio
async def test_greet(mockcord_env) -> None:
    await mockcord_env.bot.sync_commands()
    guild = mockcord_env.create_guild()
    channel = guild.create_text_channel("general")
    alice = guild.add_member(mockcord_env.create_user("alice"))

    result = await alice.slash(channel, "greet", name="Alice")

    assert result.response.content == "Hello, Alice!"
```

Run:

```bash
python -m pytest test_bot.py
```

The pytest plugin supplies `mockcord_env`; the `mockcord_bot` fixture above builds a fresh bot for each test.

For more setup options and next steps, see the [Quickstart](https://mockcord.readthedocs.io/en/latest/quickstart/).

## 🧪 What you can test

| Area | Supported features |
| --- | --- |
| Commands | Prefix and slash commands, context menus, autocomplete, checks, converters, and cooldowns |
| Interactions | Ephemeral replies, deferred responses, followups, buttons, selects, modals, and persistent views |
| Messages & channels | Messages, embeds, attachments, reactions, polls, DMs, threads, and forum posts |
| Guilds & permissions | Members, roles, channel overwrites, visibility, bans, timeouts, emojis, and stickers |
| Events & moderation | Gateway events, intents, presence fixtures, invites, webhooks, AutoMod, and audit logs |
| Voice & scheduled events | Voice and stage state, scheduled events and subscriptions, and soundboard operations |
| Time & diagnostics | Advance simulated time, inject API errors, inspect requests and transcripts, and assert on captured errors |
| Restarts & sharding | Restart bots with persistent views and test supported single-process sharding behavior |
| Premium features | Test supported SKU, entitlement, and subscription state without real payments |

MockCord runs your real Pycord code; only the Discord side is simulated.

This table is a practical summary, not a claim of complete Discord parity. The [Parity matrix](https://mockcord.readthedocs.io/en/latest/parity-matrix/) lists implemented routes and known fidelity limits. Routes and request fields that are not modeled fail loudly rather than returning a plausible wrong answer.

## 📚 Documentation

- [Quickstart](https://mockcord.readthedocs.io/en/latest/quickstart/)
- [Task guides](https://mockcord.readthedocs.io/en/latest/guides/)
- [Recipes](https://mockcord.readthedocs.io/en/latest/cookbook/)
- [API reference](https://mockcord.readthedocs.io/en/latest/api/)
- [Parity matrix](https://mockcord.readthedocs.io/en/latest/parity-matrix/)

## 🙏 Credits

MockCord is based on [SimCord](https://github.com/SilentHacks/simcord) by SilentHacks. The original SimCord license notice is preserved in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

MockCord is released under the [MIT License](LICENSE).

Unofficial and not affiliated with Discord Inc. or the Pycord project.
