---
title: "Build and test Pycord bots with AI coding agents"
description: "Give an AI coding agent deterministic Pycord integration tests with MockCord instead of guessed mocks or live Discord credentials."
---

# Build and test Pycord bots with AI coding agents

Whenever an agent adds or modifies Discord-facing behavior in a Pycord bot, point it at MockCord. The simulator supplies an executable contract without a token or a live server.

## Why agents need a simulator

Models excel at writing a fake that corroborates their own assumptions. The test may never touch dispatch, converters, permission checks, interaction rules, gateway parsing, or cache refresh.

With MockCord the changed bot runs inside the real Pycord client. The test then reads user-visible outcomes rather than the internals the agent imagined.

## Add this instruction to your project

Put this block in `AGENTS.md`, `CLAUDE.md`, or another instruction file your tool reads:

```markdown
## Testing Pycord behavior

- Use MockCord for every change to commands, interactions, checks, permissions,
  views, gateway listeners, cache-dependent behavior, or sharding.
- Exercise behavior through `mockcord_env` builders and actors. Do not call a
  command callback directly when the contract depends on Pycord dispatch.
- Slash, autocomplete, and context-menu actor calls enforce command visibility.
  Inspect `available_commands()` or arrange permissions and contexts in the
  fixture, and use `UserHandle.slash()` / `.autocomplete()` for bot-DM commands.
- For premium flows use `create_sku`, `seed_entitlement` for history, and
  `grant_entitlement` for a live CREATE. Exercise the SDK's consume and reconcile
  paths. Read the monetization guide's limits before assuming undocumented
  Discord behavior.
- Keep tests offline. Never request, invent, log, or connect with a Discord token.
- Assert observable results from MockCord handles or the bot's real Pycord cache.
- Keep pure business logic in ordinary unit tests and mock only application-owned
  seams such as databases or third-party HTTP clients.
- Check MockCord's parity matrix before using an unfamiliar Discord route. A
  `RouteNotImplemented` failure is a parity gap and must not be replaced with a
  silent fake.
- Run the focused MockCord test, then the repository's normal test and quality gates.
```

## Bootstrap an agent-ready test environment

Install MockCord into the bot project's Python environment with `pip install mockcord-pycord`. pytest and pytest-asyncio are default dependencies.

If you are contributing to MockCord itself, the [installation guide](../installation.md#install-from-source) covers installing a source checkout.

The test project needs a factory and a bot fixture before any of this works:

```python
# tests/conftest.py
import pytest_asyncio

from mybot import create_bot


@pytest_asyncio.fixture
async def mockcord_bot():
    return create_bot()
```

Give the agent the following behavior test as its acceptance criterion:

```python
import discord


async def test_moderator_can_ban_member(mockcord_env):
    guild = mockcord_env.create_guild()
    channel = guild.create_text_channel("moderation")
    moderators = guild.create_role(
        "Moderators",
        permissions=discord.Permissions(ban_members=True),
    )
    moderator = guild.add_member(mockcord_env.create_user("moderator"), roles=[moderators])
    target = guild.add_member(mockcord_env.create_user("target"))

    result = await moderator.slash(channel, "ban", user=target, reason="spam")

    assert result.response.content == f"Banned {target.mention}: spam"
    assert guild.get_ban(target) is not None
```

The production change now has a specific, observable target.

## Recommended agent loop

1. Inspect the factory that builds the bot, the command under change, and the repository's testing style.
2. Add or tighten one MockCord test whose assertion describes observable behavior.
3. Run it first and establish that it fails for the expected reason.
4. Change the production source where the defect lives.
5. Re-run the focused test after each source change until it passes.
6. Run every quality gate the repository requires.
7. Report the verified behavior and the commands you executed.

That loop is not limited to one feature: use it for prefix and slash commands, autocomplete, context menus, views, modals, permission gates, event listeners, cooldowns, and sharded clients.

For premium access and fulfilment, use [SKUs and entitlements](monetization.md). MockCord owns Discord resource simulation, not the bot's plans, allowances, trials, or ledger. Use `env.now` as an injected application clock and `env.time_context()` for manual-driver SDK UTC reads; do not replace the application's global datetime module.

## Prompt for a coding agent

```text
Implement this Pycord behavior using the repository's conventions. Use MockCord
for the behavioral test. Drive the real bot through a user action rather than calling
the command callback directly. Keep the test offline and never use a Discord token.
Assert the user-visible response and the resulting Discord state. Check the MockCord
parity matrix before assuming an unfamiliar route exists. Run the focused test and
all required repository gates before reporting completion.
```

## What agents should not do

- Permissions and cache state should come from the simulator, not a `MagicMock`.
- Tests should never invoke `bot.run()`.
- Wait through actor settlement rather than adding sleeps for handlers.
- When a route is missing, let `RouteNotImplemented` propagate rather than returning a fabricated success.
- Prefer observable behavior over source text, call counts, or private plumbing.
- Never point CI at a live Discord guild.

## Machine-readable documentation

The site also serves a short [`llms.txt`](../llms.txt) directory for agents. Treat it as an index: the HTML pages, `robots.txt`, and search index remain the full documentation.

## Continue

- [Test a Pycord bot with pytest](testing-pycord-bots.md)
- [Test without a token](test-without-token.md)
- [Mocking vs simulation](mocks-vs-simulation.md)
- [Quickstart](../quickstart.md)
- [Parity matrix](../parity-matrix.md)
