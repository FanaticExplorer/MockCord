---
title: "Core concepts"
description: "Understand MockCord's environment, builders, actors, queries, results, settlement, and diagnostics before writing tests."
---

# Core concepts

A MockCord test has four parts: an **environment**, **builders**, **actors**, and **queries**. The environment owns the bot and the simulated Discord. Builders arrange the world. Actors make a user do something. Queries inspect the result.

## The environment

An `Env` attaches one bot to one virtual Discord. You usually receive it from the `mockcord_env` fixture or from `mockcord.run(...)`:

```python
async def test_something(mockcord_env):
    env = mockcord_env
    guild = env.create_guild()
```

The environment owns:

- the in-memory Discord state;
- the bot lifecycle and cache;
- background work created by the bot;
- the virtual clock;
- error capture, the transcript, and the HTTP request log.

Only one live `Env` is supported on a given asyncio event loop. Create and shut down the context before starting another on the same loop.

### Starting without pytest

```python
import mockcord


async def run_bot(bot):
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))

        await alice.send(channel, "!ping")
        assert channel.last_message.content == "Pong!"
```

`mockcord.run` performs a fake login, sends the startup lifecycle, waits for the bot to become ready, and yields the `Env`. On exit it shuts the bot down and, unless `check_errors=False`, re-raises errors the test did not inspect. See [Fixtures and configuration](guides/fixtures.md).

### Options

Both `mockcord.run(bot, **options)` and `Env(bot, **options)` accept:

| Option | Default | Purpose |
| --- | --- | --- |
| `strict_sync` | `True` | Reject invocation of commands that exist in the bot's tree but were never synced. |
| `check_errors` | `True` | Re-raise uninspected bot errors at teardown. |
| `approved_intents` | `None` | Simulate developer-portal privileged-intent approval. `None` approves everything. |
| `shard_count` | client configuration | Supply the shard count for an `AutoShardedClient` that does not configure one. |
| `settle_timeout` | `5.0` seconds | Default time limit for joining bot work. |
| `start_time` | `2026-01-01T00:00:00Z` | Initial virtual UTC instant. |

The `@pytest.mark.mockcord(...)` marker passes the same options for one test. See [Fixtures and configuration](guides/fixtures.md#configuration-options).

## Builders: arrange the world

Builders are synchronous and do not run Discord permission checks. They write directly to the simulated state, because the test is setting up the scenario.

```python
guild = env.create_guild("My Server")
general = guild.create_text_channel("general")
mods = guild.create_role("Mods", permissions=discord.Permissions(ban_members=True))
alice = guild.add_member(env.create_user("alice"), roles=[mods])
```

Builders return handles such as `GuildHandle`, `ChannelHandle`, `RoleHandle`, `UserHandle`, `WebhookHandle`, `SKUHandle`, `EntitlementHandle`, and `SubscriptionHandle`. Handles are lightweight references for the test; actors and queries accept them. They are not Pycord model objects.

Common builders:

| Builder | Creates |
| --- | --- |
| `env.create_user(name, *, bot=False, system=False, global_name=None, discriminator="0", public_flags=None, avatar=None)` | A user independent of any guild. |
| `env.create_guild(name="Test Guild", *, id=None, shard_id=None, owner=None, description=None, verification_level=None, notifications=None, content_filter=None, preferred_locale=None, afk_timeout=None, features=None, premium_tier=None)` | A guild and its default channels, roles, and bot member. |
| `guild.create_text_channel(name, *, overwrites=None, topic=None, category=None)` | A text channel. |
| `guild.create_voice_channel`, `create_stage_channel`, `create_news_channel`, `create_category`, `create_forum_channel` | Other channel kinds. |
| `guild.create_role(name, *, permissions=None, **fields)` | A role. |
| `guild.add_member(user, *, roles=(), nick=None, avatar=None)` | A `MemberActor` in the guild, dispatching the join event. |
| `guild.seed_presence(member, *, status)` | Explicit presence fixture without a gateway event. |
| `guild.seed_integration(name, *, type=..., account_id=..., account_name=..., ...)` | Explicit integration fixture. |
| `guild.create_webhook(channel, name, *, integration=...)` | A fixture webhook. |
| `env.create_sku`, `env.seed_entitlement`, `await env.grant_entitlement`, `env.seed_subscription` | Premium catalog and access fixtures. |

The first guild is available as `env.guild`. Handles and fixtures belong to the environment that created them; using a handle from another environment raises `SetupError`.

### Entity scope matters

A `MemberActor` represents a person in one guild. Its guild actors operate on that guild's channels and messages. The user's bot DM is represented by the `UserHandle`: use `member.user.send_dm(...)`, `member.user.slash(...)`, and `member.user.click(...)` for DM flows. `member.send_dm(...)` remains a convenience for sending a DM, but it does not make guild-scoped interactions work in a DM.

## Actors: act as a user

Actors are async and apply the rules a real user faces. The environment checks permissions, visibility, component state, command visibility, and setup constraints before dispatching an event.

```python
await alice.send(channel, "!ping")
await alice.slash(channel, "ban", user=target)
await alice.click(message, label="Confirm")
```

If a user could not do the action, the actor raises `SetupError`. Examples: sending in a channel the user cannot view, clicking a disabled button, invoking an unsynced or hidden command, or using a message from another environment. This separates a broken test setup from a bug in the bot.

Every actor operation is guarded. While a builder, actor, lifecycle, or time-control operation is active, another overlapping public operation is rejected before it mutates state. Actions performed by the bot against the API during its own callback are not test operations and are allowed.

### Actor verbs

| Area | Verbs |
| --- | --- |
| Text | `send`, `forward`, `edit`, `delete`, `set_pinned`, `typing`, `send_dm` |
| Reactions | `react`, `unreact`, `set_reaction` |
| Polls | `vote`, `remove_vote`, `set_poll_votes` |
| App commands | `slash`, `context_menu`, `autocomplete` |
| Components | `click`, `select`, `submit_modal` |
| Guild state | `join_voice`, `leave_voice`, `set_voice`, `set_status` |
| Scheduled events | `subscribe_event`, `unsubscribe_event` |

`MemberActor` covers guild-scoped actions. `UserHandle` covers the user's DM channel and global bot-DM commands, plus editing/deleting their own DM messages and DM reaction/poll state. See the individual guides for full signatures.

### Actors wait for the bot

An actor call returns after the bot's runnable work caused by that action has finished. MockCord tracks tasks created by gateway dispatch, including work on thread and process executors, and joins it. That is why the reply is already available in the next assertion and why tests do not need `asyncio.sleep` or polling loops.

Some work is deliberately allowed to remain parked:

- `Client.wait_for(...)` listener waits and their timeout timers;
- `View` and `Modal` completion or expiry;
- `discord.ext.tasks` loop intervals;
- recognized composed waits such as `gather`, `shield`, `wait`, and `TaskGroup`;
- waits explicitly declared with `env.external_wait(...)`;
- verified far-future sleeps whose wake-up is tied to a live event-loop timer.

A normal wait that MockCord does not recognize remains active and causes a `TimeoutError` with diagnostics when settlement times out. Declare intentional external input in the bot-owned task that performs the wait:

```python
await env.external_wait(stop.wait(), reason="wait for the next message")
```

Declarations are task-scoped. Do not wrap an entire application or framework lifecycle in `external_wait`: unrelated initialization and cleanup tasks also run there, and their timers would become virtual. Patch or adapt only the specific wait in your test, or keep long-lived waits out of dispatched handlers.

If settlement times out or is cancelled, the action may already have changed state. Release the dependency and use a later actor operation or `env.settle()` to join the resumed work; do not replay the original action.

## Queries: inspect the result

Queries return real Pycord objects when possible, read from the bot's own cache. That makes the cache itself part of what the test verifies.

```python
channel.last_message          # discord.Message | None
channel.history()             # list[discord.Message], oldest first
channel.history(viewer=mod)   # ephemeral-aware view for that user
channel.pinned_messages()     # list[discord.Message]
guild.get_ban(target)         # ban record | None
guild.audit_log()             # AuditLogEntry objects, oldest first
guild.voice_states()          # voice states keyed by user id
env.errors                    # exceptions captured from the bot
env.http_requests             # structured REST request records
```

Use ordinary `assert` and Pycord attributes. The `assert_sent`, `assert_responded`, `assert_message`, `assert_error`, and `assert_no_errors` helpers add messages that show what the bot actually did.

### Interaction results

Interaction-producing actor verbs return an `InteractionResult`:

```python
result = await alice.slash(channel, "ban", user=target, reason="spam")

result.acknowledged
result.deferred
result.ephemeral
result.response                 # ResponseMessage | None
result.followups                # list[ResponseMessage]
result.modal                    # dict | None
result.autocomplete_choices     # list[dict] | None
```

The result is a live handle: reading it again reflects later original-response edits and followups. Each mutable payload read is a detached snapshot. Editing a returned snapshot does not change Discord state, and later bot edits do not change a snapshot you already read. The bot's callbacks still see their canonical state.

## Errors and setup failures

MockCord distinguishes three failure sources:

- **`SetupError`**: the test or a simulated user attempted something impossible in the virtual world. Fix the fixture or the action.
- **Bot errors**: exceptions raised by command handlers, event listeners, view callbacks, or bot-owned tasks are captured in `env.errors`. They do not stop the bot. Uninspected errors fail the test at teardown by default.
- **`RouteNotImplemented` / `UnsupportedField`**: the bot used Discord behavior MockCord does not implement. These are not `discord.HTTPException` subclasses, so broad bot error handling should not hide them.

The [diagnostics guide](guides/diagnostics.md) covers error inspection, transcripts, the HTTP log, permission explanations, and fault injection.

## Next

- [Fixtures and configuration](guides/fixtures.md)
- [Messages and prefix commands](guides/messages.md)
- [Slash commands and interactions](guides/testing-slash-commands.md)
- [Error diagnostics](guides/diagnostics.md)
