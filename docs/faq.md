---
title: "FAQ"
description: "Answers about MockCord's offline Pycord simulation, installation, async tests, errors, sharding, rate limits, and supported versions."
---

# Frequently asked questions

## What is MockCord?

MockCord is an offline testing framework for [Pycord](https://github.com/Pycord-Development/pycord) bots. It gives the bot an in-memory Discord to run against, so tests can cover prefix commands, slash commands, buttons, modals, permissions, and events with no network, bot token, or test server. See the [overview](index.md) and [quickstart](quickstart.md).

## How do I install it?

Install MockCord into your bot project's Python environment with `pip install mockcord-pycord`. The distribution name is `mockcord-pycord`, and the import name is `mockcord`. pytest and pytest-asyncio are default dependencies. See the [installation guide](installation.md); it also covers the source checkout install for contributors.

## Does it connect to Discord? Is it against the Terms of Service?

No, and no. MockCord never opens a socket. It replaces Pycord's two transport seams, the REST client and the gateway adapter, with an in-memory backend, so nothing reaches Discord's servers. There is deliberately no integration mode. Automating a real client would violate Discord's Terms of Service, and this project exists to make that unnecessary. See [Architecture](architecture.md).

## Does MockCord collect telemetry?

No. MockCord opens no outbound connections and sends no usage or runtime telemetry. Your package host or code host may report aggregate traffic of its own, but nothing about a test run leaves the machine through MockCord.

## Is this a mock library?

It is a simulator. A mock returns canned responses; MockCord maintains consistent state. When the bot sends a message, the same backend produces the REST response and the `MESSAGE_CREATE` gateway event, so the cache and listeners see the same state. Permissions, interaction lifecycle rules, and validation limits are computed rather than faked. Application-owned services still belong behind ordinary mocks.

## Can AI coding agents use MockCord?

Yes. An agent can run deterministic behavioral tests against the real bot instead of inventing Discord mocks or asking for a bot token. Add the [agent instructions](guides/ai-coding-agents.md) to the project, then require a MockCord test for commands, interactions, permissions, views, events, cache behavior, or sharding.

## Do I have to change my bot to test it?

No. MockCord runs the real, unmodified bot. The only requirement is that you can construct it from a function so tests can build a fresh instance. Extension loading, startup lifecycle callbacks, and `sync_commands()` calls run as in production. See the [quickstart](quickstart.md).

## Why do async tests need no decorator?

MockCord installs pytest-asyncio by default. Setting `asyncio_mode = "auto"` in the test project's `pyproject.toml` removes the need for a decorator on each `async def test_...` function. Keep `asyncio_default_fixture_loop_scope = "function"` as well so async fixtures share the function-scoped loop. See [Fixtures and configuration](guides/fixtures.md#async-test-setup).

## Why must `mockcord_bot` be an async fixture?

Pycord binds a client to an event loop when it is constructed. In the common pytest-asyncio setup, an async bot fixture constructs the client on the same function-scoped loop that runs the test. A synchronous fixture that lets Pycord choose a loop can bind the bot to a different loop. The bundled example uses:

```python
import pytest_asyncio


@pytest_asyncio.fixture
async def mockcord_bot():
    return create_bot()
```

A synchronous fixture can work when it explicitly constructs the client with the intended loop, but the async fixture is the simplest configuration.

## Do I need `asyncio.sleep` to wait for the bot to reply?

No. Every actor verb waits for the bot to finish reacting before returning, so assertions do not race. MockCord joins spawned handler tasks, including executor-backed work, until they finish or provably park. If you need to move time for cooldowns or view timeouts, use [time control](guides/time-control.md), not a real sleep.

## My test fails saying a command "was never synced". Why?

MockCord enforces sync, just like Discord: a command in the bot's pending commands that was never passed to `sync_commands()` cannot be invoked. Call `await bot.sync_commands()` or pass [strict_sync=False](guides/fixtures.md#configuration-options) for isolated tests.

## How does MockCord handle same-name global and guild slash commands in Pycord?

Pycord 2.8.1 may select the global handler when its cache does not bind a guild command ID. MockCord works around this during simulated interaction dispatch by mapping the interaction's resolved command ID to the matching pending Pycord handler for that dispatch, then restoring Pycord's command cache. The interaction payload retains the distinct command ID and guild scope. See the [interaction behavior](guides/interactions.md#the-interaction-lifecycle).

## A test passes but I expected the bot to error.

A test that leaves bot errors uninspected gets them re-raised at teardown as an `ExceptionGroup`. When a failure is expected, read `env.errors` (which acknowledges the prefix present at that point) or call `assert_error(...)`; the acknowledged error is not raised again at teardown. Do not then call `env.raise_errors()` or `assert_no_errors(env)`: both check the whole captured history, including acknowledged errors, so they will fail on the expected error. Use those cleanliness checks only in a test that expects no bot errors at all. To check that no new errors arrived after accepting an expected one, use `env.error_cursor` and `env.errors_since(cursor)`. See [Captured errors](guides/diagnostics.md#captured-errors) and [Assertions](guides/diagnostics.md#assertions).

## What happens if the bot hits something MockCord does not support?

An unsupported route raises `RouteNotImplemented` naming the route. An unsupported request field raises `UnsupportedField`. Neither is silently accepted. Check the [parity matrix](parity-matrix.md) and the [Pycord route inventory](guides/pycord-route-inventory.md).

## Does MockCord simulate sharding or rate limits?

MockCord supports Pycord's single-process `AutoShardedClient` and `AutoShardedBot`, including partial `shard_ids`, readiness, routing, chunking, presence, latency, and shard controls. Multi-process IPC clusters are not simulated. See [Testing sharded bots](guides/fixtures.md#testing-sharded-bots).

MockCord omits rate-limit emulation to keep runs fast. When a test needs to cover backoff or retry logic, make the request fail with `inject_error`, including a `429` status. See the [parity matrix](parity-matrix.md).

## Which Python and Discord library versions are supported?

The package requires Python 3.11 or newer and Pycord >=2.8.1,<2.9. The CI matrix covers Python 3.11 through 3.14. See [Installation](installation.md).

Do not install `discord.py` in the same environment. Both libraries provide the `discord` package.

## Why does `env.now()` not change my application's clock?

MockCord does not replace the global `datetime` module or virtualize SQL and database clocks. It virtualizes the Pycord transport, the environment clock, timers selected for bot-owned work, and supported SDK UTC helpers. Inject `env.now` into your application's own clock seam. See [Time control](guides/time-control.md).

## Where do I report a problem?

Keep a failing test, the MockCord version, Python version, Pycord version, and the transcript. Report it through the project's issue tracker.

## Still stuck?

- Browse the [guides](guides/messages.md) and [recipes](cookbook.md).
- Check the [API reference](api.md).
- Read the [parity matrix](parity-matrix.md) for implemented routes and limits.
