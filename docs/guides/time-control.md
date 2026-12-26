---
title: "Time control"
description: "Use MockCord's virtual UTC clock and env.advance_time() to fire view timeouts, reset cooldowns, run scheduled events, and test delayed bot work without sleeping."
---

# Time control

Time-dependent behavior is difficult to test with real waiting. MockCord provides a virtual UTC and monotonic clock that a test can advance in one call. Backend timestamps, resource deadlines, and supported bot timers all move through the same clock.

## Choosing the initial UTC instant

`Env(bot, start_time=...)` and `mockcord.run(bot, start_time=...)` accept an aware `datetime`. The default is **2026-01-01 00:00:00 UTC**. Offsets normalize to UTC. Naive datetimes, non-datetimes, and unsupported instants raise `SetupError` before backend IDs or runtime hooks are created.

The allowed start range is **2015-01-01 00:00:00 inclusive through 2154-05-15 07:35:11.104 exclusive**. Construction fixes the origin, and it governs pre-start fixtures and backend timestamps. Both the origin and elapsed virtual time survive a bot restart. Nothing can move the clock backward or jump it to an arbitrary instant.

To make application code and startup lifecycle callbacks use the same instant, bind your application's clock seam before `env.start()`. A custom fixture can do that with manual lifecycle control:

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

The origin has no effect on Python's wall clock, SQL `CURRENT_TIMESTAMP` or `now()`, database defaults, or clocks owned by the application. Pass `env.now` through an existing seam instead of monkeypatching datetime, SQL, or SDK functions globally.

The standard `mockcord_env` fixture accepts `start_time` through `@pytest.mark.mockcord(start_time=...)`. For application wiring needed before startup, use a manual fixture.

## `env.advance_time(seconds)`

```python
result = await alice.slash(channel, "offer")    # for example, a View(timeout=180)
await mockcord_env.advance_time(180)
assert "expired" in channel.last_message.content
```

`advance_time` steps the shared UTC and monotonic clocks through all resource deadlines and tracked bot timers up to the target time, settling after each intermediate instant. If a resource deadline and a bot timer coincide, the resource runs first. The initial settlement and every later step share a single `settle_timeout` allowance. Durations that are negative or invalid are refused.

## What it fires

- **View timeouts**: the view's `on_timeout` callback fires and its effects occur.
- **Command cooldowns**: an entry tracked by `@commands.cooldown(...)` becomes usable again.
- **Sleep chains**: sleeps in a handler resume in order; three 60-second sleeps finish inside `advance_time(180)`.
- **Resource deadlines**: poll closing times, scheduled-event transitions, and any entitlement end that was scheduled explicitly.
- **SDK time helpers**: `discord.utils.sleep_until`, relative and calendar `discord.ext.tasks` loops, and entitlement expiry are driven by virtual time.
- **Typing refresh**: the SDK's five-second typing sleep is virtual; the first HTTP request and each later refresh still run and settle.

```python
async def test_cooldown_resets(mockcord_env):
    channel = mockcord_env.create_guild().create_text_channel("general")
    alice = mockcord_env.guild.add_member(mockcord_env.create_user("alice"))

    await alice.send(channel, "!daily")
    second = await alice.send(channel, "!daily")
    assert "wait" in channel.last_message.content.lower()

    await mockcord_env.advance_time(60 * 60 * 24)
    await alice.send(channel, "!daily")
    assert "claimed" in channel.last_message.content.lower()
```

**Complete runnable version.** The [notes-bot project's cooldown test](example-scenarios.md#test-cooldown-blocks-then-resets-after-sixty-seconds) uses `@commands.cooldown(1, 60, commands.BucketType.user)`, asserts the cooldown error, advances 60 seconds, and confirms the command runs again. It also shows the bot's own cooldown error handler.

Each intermediate instant is settled before the clock moves again. If a handler sleeps 30 seconds, posts, sleeps another 30 seconds, and posts again, one `advance_time(60)` produces both posts in order.

## Clocks and ownership

`env.now()` gives aware UTC. Intermediate instants are what backend timestamps, resource transitions, and tracked bot timers see; they never jump straight to the final target. Microseconds are retained. A zero or overdue timer is scheduled one microsecond ahead, which gives the SDK's calendar correction a tick to work with; a calendar callback may therefore observe its boundary plus one microsecond.

Bot-owned code that calls `time.monotonic()` receives the selected environment's virtual monotonic time while it runs. Unrelated loops, contexts, and executor work outside the bot scope keep the real clock. This is why a bot command such as the example `!daily` can store a `time.monotonic()` claim time and see `advance_time()` move it forward. Application code that reads wall time through another library or its own clock still needs an injected clock seam.

An `async with mockcord.run(...)` block selects virtual UTC for supported SDK helpers in the driver's context. Under pytest, the same selection applies during the test call whenever exactly one running `Env` belongs to the test, even if the fixture was exposed under another name. Drivers that call `Env.start()` and `shutdown()` manually wrap SDK reads in:

```python
with env.time_context():
    assert discord.utils.utcnow() == env.now()
```

Tasks started for the bot and work handed to executors inherit the clock owner. Loops and contexts unrelated to that bot keep real clocks. There is no fallback that picks the most recent environment, no global `datetime` patch, and no general virtualization of application time; pass `env.now` through application seams. Only one `Env` may be live on an event loop, and starting a second is rejected before hooks change.

Executor ownership follows actual execution, not the caller's `Future`. Cancelling a running job does not claim its thread stopped. Work a job enqueues before completion remains bot-owned. MockCord observes owned submissions through standard `ThreadPoolExecutor.submit` and `ProcessPoolExecutor.submit` hooks while environments are active. Unrelated submissions keep their original behavior; supplied executors are not replaced or shut down. Isolated process and interpreter pools receive only the original picklable callable, not the `Env` or its in-process state.

When shutdown runs out of time while draining native work, the gateway, shards, and webhook adapter stay installed until a later drain succeeds. Asynchronous tasks may already have been cancelled by the attempt, so this is not a rollback. Release the outstanding dependency and retry.

## Determinism

Snowflake IDs and UTC start from the configured origin. ID allocation does not advance time; it uses a sequence within the current millisecond. Exhausting the sequence fails rather than moving UTC. Explicit IDs are reserved against collisions.

Shard-pinned guild fixtures can use an earlier timestamp so they route to the requested shard without time travel. Their `created_at` can precede arrangement time, and fixture creation order need not match numeric ID order. Normal snowflake timestamps have millisecond precision, while backend UTC retains microseconds.

At the Discord epoch, allocation skips ID zero. A shard request requiring a timestamp before that epoch raises `SetupError` without reserving IDs. Allocation beyond the 64-bit snowflake timestamp range rejects instead of generating an invalid ID.

Settlement joins runnable work before and after each timer step. Deadline timers behind recognized waits, such as `wait_for` timeouts, View and Modal expiry, `ext.tasks` loop intervals, and wake-up timers scheduled inside `external_wait`, never fire on the real clock. Drive them with `advance_time()` or the awaited input. A far-future sleep is recognized only when its live loop timer resolves the awaited future.

An ordinary bot-owned `asyncio.sleep(1)` can run on its real-time fallback while an actor call or `settle()` joins bot work. The fallback advances virtual time to the timer's deadline, so the actor call may return after the delayed action has already run. An assertion that the action has not happened yet can therefore fail before the test calls `advance_time()`.

For a deterministic check of the action's before/after state, replace just the application's sleep in the test with a gate and declare the wait using `external_wait`. Release the gate and call `settle()` to finish the action. This checks the action's sequencing without testing timer expiry:

```python
gate = asyncio.Event()

async def controlled_sleep(delay):
    await env.external_wait(gate.wait(), reason="controlled cleanup delay")

# Patch the application's sleep seam to controlled_sleep before triggering the action.
# After checking the pre-action state:
gate.set()
await env.settle()
```

## Timeout and recovery

A timed-out advance keeps the transitions it already committed. Its exception notes carry the requested target and the UTC instant that was reached. Free the blocked work and advance only the remainder; do not repeat the full duration or replay the original action. A real-timer coordinator's pending timeout stays queued until a public settlement receives it. After handling it and unblocking the work, settle again.

`advance_time()` is exclusive with other public operations. Overlapping calls reject before mutation.

## Next

- [Components and modals](components.md)
- [Slash commands and interactions](interactions.md)
- [Settlement timeouts and recovery](diagnostics.md#settlement-timeouts-and-recovery)
