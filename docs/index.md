---
title: "MockCord: offline testing for Pycord bots"
description: "MockCord runs a real, unmodified Pycord bot against an in-memory Discord. Tests need no network, bot token, or Discord server."
---

# MockCord

MockCord is an offline test environment for [Pycord](https://github.com/Pycord-Development/pycord) bots. Your bot runs with its real command framework, models, parsers, checks, views, and cache. Only the Discord side is replaced: REST requests and gateway events are handled in memory.

```python
async def test_ping(mockcord_env):
    channel = mockcord_env.create_guild().create_text_channel("general")
    alice = mockcord_env.guild.add_member(mockcord_env.create_user("alice"))

    await alice.send(channel, "!ping")

    assert channel.last_message.content == "Pong!"
```

Tests can drive prefix commands, slash commands, context menus, autocomplete, buttons, selects, modals, reactions, polls, threads, direct messages, voice state, scheduled events, guild administration, and premium features. Actions are permission-checked, returns are real Pycord objects, and the virtual clock makes cooldowns and view timeouts immediate.

## Choose a path

### 1. Run your first test

Install MockCord into the environment your bot project uses with `pip install mockcord-pycord`. The default install includes pytest and pytest-asyncio. Then define a bot factory and run a test with the bundled `mockcord_env` fixture.

For a whole project to read or copy, use the [complete notes-bot example](guides/example-scenarios.md): one bot factory, its pytest fixture and configuration, six focused tests, and a standalone script.

[Installation](installation.md){ .md-button .md-button--primary }
[Quickstart](quickstart.md){ .md-button }

### 2. Find a task guide

The [Task guides](guides/index.md) page groups the documentation by reader task: setting up a test, writing tests for commands and interactions, controlling the simulated world, and diagnosing failures. The [Recipes](cookbook.md#find-a-recipe-by-task) page lists test patterns by the task they cover.

[Task guides](guides/index.md){ .md-button }
[Recipes](cookbook.md){ .md-button }

### 3. Look up the API

The [API reference](api.md) documents the public Python surface with generated signatures. The [Parity matrix](parity-matrix.md) records what the simulated Discord implements and where the known limits are.

[API reference](api.md){ .md-button }
[Parity matrix](parity-matrix.md){ .md-button }

## What it is good for

A unit test can prove that a command calls your service. A MockCord test also covers Pycord dispatch, converters, checks, simulated permission checks, gateway parsing, cache updates, and the resulting Discord state. Use ordinary unit tests for pure application logic and MockCord for behavior that depends on Pycord or on Discord state; the [comparison page](guides/mocks-vs-simulation.md) describes where each approach fits. The [architecture page](architecture.md) describes the transport seams and settlement model.

!!! note "Project status"
    MockCord is at version 0.1.0. Before 1.0, the public API may change between releases. See [Stability and versioning](stability.md) and [Installation](installation.md).

!!! note "Code samples"
    Most samples on this site show the test side against a bot that defines the command or listener being discussed. When a sample is complete and runnable as a standalone project, the page says so. The [Quickstart](quickstart.md) is a complete runnable walkthrough and the [complete notes-bot example](guides/example-scenarios.md) is a complete project. Contributors can find additional runnable code in the bundled `examples/` directory of the source checkout, which is not displayed on this site.
