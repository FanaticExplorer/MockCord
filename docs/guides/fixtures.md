---
title: "Fixtures and configuration"
description: "Use the mockcord_bot and mockcord_env pytest fixtures or drive Env directly, and configure strict_sync, errors, intents, shards, time, and settlement."
---

# Fixtures and configuration

MockCord offers two entry styles: a pytest plugin and an explicit async context manager. Each returns the same `Env`. This page covers their fixtures, options, and lifecycle.

## The pytest plugin

Installing the package with [`pip install mockcord-pycord`](../installation.md) registers the plugin through its package entry point. It provides `mockcord_bot`, which you define, and `mockcord_env`, which tests use. pytest and pytest-asyncio are installed by default. Contributors installing from a source checkout get the same plugin through an editable install.

### `mockcord_bot`: you define this

Define a fixture that returns a fresh, unstarted bot. Build the bot inside an async fixture so Pycord constructs it on the same event loop that runs the test:

```python
# conftest.py
import pytest_asyncio

from mybot import create_bot


@pytest_asyncio.fixture
async def mockcord_bot():
    return create_bot()
```

A new bot for each test keeps caches, views, and listeners isolated. Without your `mockcord_bot` fixture, requesting `mockcord_env` causes pytest to report a usage error naming the missing definition.

### `mockcord_env`: you use this

The `mockcord_env` fixture obtains `mockcord_bot`, attaches that client to a new simulated world, drives startup, and waits for readiness:

```python
async def test_ping(mockcord_env):
    channel = mockcord_env.create_guild().create_text_channel("general")
    alice = mockcord_env.guild.add_member(mockcord_env.create_user("alice"))

    await alice.send(channel, "!ping")
    assert channel.last_message.content == "Pong!"
```

At teardown the fixture shuts the environment down and re-raises any bot errors the test did not inspect. If the test already failed, teardown does not mask that failure with an error group.

Failing tests receive a `mockcord transcript` section in the pytest report containing the ordered gateway and REST activity recorded by each `Env` used by the test.

### Async test setup

MockCord installs pytest-asyncio by default. Configure:

```toml
# pyproject.toml
[tool.pytest.ini_options]
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "function"
```

Then `async def test_...` functions run without a per-test decorator, and async fixtures use the function-scoped test loop. The direct `mockcord.run` API remains available when you want to drive the environment in your own async harness.

A synchronous `mockcord_bot` fixture can also work if it constructs the client with an explicit `loop=`, as the plugin's own tests do. Letting Pycord choose a loop during synchronous fixture setup can bind the bot to a different loop than the async test. The async fixture above avoids that.

## Without pytest

`mockcord.run` is an async context manager that yields the same `Env`:

```python
import mockcord


async def main(create_bot):
    bot = create_bot()
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))

        await alice.send(channel, "!ping")
        assert channel.last_message.content == "Pong!"
```

On exit it shuts down the bot and, unless the test already raised, re-raises uninspected bot errors. On normal exit with `check_errors=False`, no error group is raised.

Only one live `Env` is supported per event loop. Shut one down before starting another on the same loop.

**Complete runnable script.** The [notes-bot project's `run_scenarios.py`](example-scenarios.md#standalone-script) uses `asyncio.run()` and `mockcord.run()` without pytest. It drives a button and modal, reads a private response, and advances a 60-second cooldown.

## Configuration options

The keyword arguments shared by `mockcord.run(bot, **options)` and `Env(bot, **options)` are:

| Option | Default | Effect |
| --- | --- | --- |
| `strict_sync` | `True` | Unsynced application commands cannot be invoked. Set `False` to register unsynced commands from the bot's tree for an isolated test. |
| `check_errors` | `True` | Re-raise uninspected bot errors at teardown as an `ExceptionGroup`. |
| `approved_intents` | `None` | Simulate developer-portal privileged-intent approval and REST Message Content access. `None` approves all. `discord.Intents.none()` denies all privileged approval. |
| `shard_count` | client setting | Supply the shard count when an `AutoShardedClient` would normally discover it from Discord. |
| `settle_timeout` | `5.0` seconds | Default maximum time for joining runnable bot work. An individual `env.settle(timeout=...)` overrides it. |
| `start_time` | `None` (2026-01-01 UTC) | Initial aware UTC instant for the virtual clock. |

`settle_timeout` does not replace the fixed startup READY settlement budget. Restart first drains existing work with `settle_timeout`, then uses a fresh READY settlement budget and a separate guild replay budget.

`approved_intents=None` keeps existing fixtures permissive: every privileged intent is treated as approved and REST message content is readable. An explicit `discord.Intents.none()` denies approval. The setting is applied when the bot is attached and refreshed on restart; it is not a live reconfiguration API.

To wait for something the simulator cannot model, wrap that await in `await env.external_wait(awaitable, reason="...")`; an undeclared wait that blocks bot work ends in a timeout with a diagnostic. Public actor, builder, lifecycle, and time-control calls refuse to overlap and reject before changing state. Shutdown cancels tasks created for the bot but does not cancel tasks the test owns.

See [External waits and settlement](diagnostics.md#settlement-timeouts-and-recovery) for recovery behavior.

### One test, different options

Use `@pytest.mark.mockcord(...)` on a test to pass keyword arguments to the environment created for that test:

```python
import pytest


@pytest.mark.mockcord(strict_sync=False)
async def test_unsynced_command(mockcord_env):
    ...
```

The marker also accepts `start_time` and the other options above:

```python
from datetime import UTC, datetime


@pytest.mark.mockcord(start_time=datetime(2030, 4, 5, tzinfo=UTC))
async def test_future_entitlement(mockcord_env):
    assert mockcord_env.now() == datetime(2030, 4, 5, tzinfo=UTC)
```

The marker applies to `mockcord_env`. For a shared override, write a wrapper fixture using `mockcord.run`. This pattern requires pytest-asyncio 0.25 or newer to preserve the fixture's context across `yield`:

```python
import pytest_asyncio
import mockcord


@pytest_asyncio.fixture
async def lenient_env(mockcord_bot):
    async with mockcord.run(mockcord_bot, strict_sync=False) as env:
        yield env
```

### Bot syncs to a hardcoded guild ID

Some bots call `sync_commands(guild_ids=[...])` with a fixed ID. Create that guild with the same ID so the synced commands land somewhere real, and keep `strict_sync` enabled:

```python
MY_GUILD = 123456789012345678

guild = env.create_guild(id=MY_GUILD)
```

## Testing sharded bots

Configure sharding the way the production bot does:

```python
bot = commands.AutoShardedBot(command_prefix="!", intents=intents, shard_count=4)

async with mockcord.run(bot) as env:
    guild = env.create_guild("Shard two", shard_id=2)
    assert (guild.id >> 22) % bot.shard_count == 2
    assert bot.get_shard(2) is not None
```

Passing `shard_id=` to `create_guild()` makes the generated ID belong to that shard. If both `id` and `shard_id` are given, the explicit ID must agree with the shard or `ValueError` is raised.

Partial shard sets keep their normal configuration:

```python
bot = commands.AutoShardedBot(
    command_prefix="!",
    intents=intents,
    shard_count=16,
    shard_ids=[4, 5, 6, 7],
)
```

With a partial shard set, a worker receives only guild events for shards it owns. Discord routes non-guild events to shard `0`, and entitlement events follow the same rule. When the production client would discover its total from Discord, supply it to the test with `mockcord.run(bot, shard_count=16)`.

MockCord supports Pycord's single-process `AutoShardedClient` and `AutoShardedBot`. It models shard routing, readiness, chunking, presence, latency, and shard controls. It does not model multi-process IPC.

## Direct `Env` lifecycle

Use `Env` directly when you need to arrange fixtures or wire application clocks before startup:

```python
import mockcord


async def run_manual(create_bot):
    env = mockcord.Env(create_bot())
    await env.start()
    try:
        guild = env.create_guild()
        ...
    finally:
        await env.shutdown()
        if env.check_errors:
            env.raise_errors()
```

Before startup, `create_sku` and `seed_entitlement` can arrange catalog and history that the bot can read during startup. Live `grant_entitlement` and entitlement transitions require a running environment. See [SKUs and entitlements](monetization.md).

### SDK clocks in manual drivers

Selected Pycord UTC helpers use the environment clock during:

- `async with mockcord.run(...)` in the driver context;
- the actual pytest test call when there is one running `Env`;
- `with env.time_context():` around manual driver calls.

Inject `env.now` into your application's own clock seam. For manual fixtures, select an initial origin before startup:

```python
from datetime import UTC, datetime

import pytest_asyncio
import mockcord


@pytest_asyncio.fixture
async def world(create_bot):
    bot = create_bot()
    env = mockcord.Env(bot, start_time=datetime(2030, 4, 5, 12, tzinfo=UTC))
    bot.service.now = env.now
    await env.start()
    try:
        yield env
    finally:
        await env.shutdown()
```

With pytest-asyncio 0.24, custom async fixtures should use manual `start()`/`shutdown()` rather than holding a `mockcord.run` context manager across `yield`: that version resumes the fixture in a different context. The wrapper fixture shown above works with pytest-asyncio 0.25 and newer.

## Next

- [Error diagnostics](diagnostics.md)
- [Core concepts](../concepts.md)
- [API reference](../api.md)
