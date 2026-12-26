---
title: "API reference"
description: "Signatures for MockCord's public Python interface, with notes about entry points, handles, actors, results, assertions, diagnostics, and errors."
---

# API reference

This page lists the names exported by the top-level `mockcord` package. The signatures are generated from the installed source. The explanations below are written for this site and do not reproduce the package's source docstrings.

The guides cover behavior in more depth: begin with [Core concepts](concepts.md) if builders, actors, and settlement are new.

## Entry point

Use `run` as an async context manager, or construct `Env` directly when fixtures or application clock seams must be wired before startup.

::: mockcord.run
    options:
      show_root_heading: true

`run(bot, **options)` attaches the client to a fresh simulated world, performs the login and READY sequence through Pycord, and yields the `Env`. On exit it shuts the world down. If the test body did not already raise and `check_errors` is on, errors the bot left unread are re-raised as an `ExceptionGroup`.

::: mockcord.Env

### Environment options

`start_time` fixes the first virtual UTC instant. It must be an aware `datetime`; offsets are converted to UTC. The default is 2026-01-01 00:00:00 UTC. Instants from 2015-01-01 00:00:00 through 2154-05-15 07:35:11.104 (exclusive) are accepted, and anything else raises `SetupError`. The same option is available through `mockcord.run` and the `mockcord` pytest marker. Choosing an origin does not move an application's wall clock; see [Time control](guides/time-control.md#choosing-the-initial-utc-instant).

`settle_timeout` sets how long an operation may spend joining bot work that can run. Its default is 5.0 seconds, and `await env.settle(timeout=...)` overrides it for one call. When a callback must wait for something outside the simulation, mark that one await with `env.external_wait(awaitable, reason="...")`; otherwise the wait is reported as a timeout. See [Actors wait for the bot](concepts.md#actors-wait-for-the-bot).

`approved_intents=None` treats every privileged intent as approved and allows REST access to message content. Passing an explicit `discord.Intents` value enforces the portal's approval decisions. Gateway gating and REST content access remain separate concerns. See [Intents](guides/intents.md#message-content-censoring).

`strict_sync` defaults to `True`, which refuses an application command that the bot never synchronized. `check_errors` controls automatic teardown checking. `shard_count` supplies the total for an auto-sharded client when Pycord would normally learn it from Discord. See [Configuration options](guides/fixtures.md#configuration-options).

### Environment methods

The generated signatures above cover the full object. The groups below summarize what the less obvious calls do and which keywords matter.

- **World setup.** `create_guild(name="Test Guild", id=..., shard_id=..., owner=..., ...)` returns a `GuildHandle`. Supply `id` to match a hardcoded ID in the bot; `owner` makes a real user the owner, while the default creates a separate synthetic owner so the bot does not bypass permission checks. `shard_id` makes the generated snowflake belong to that shard, and an explicit `id` must agree with it. Other keyword arguments seed settings such as verification level, notification level, content filter, locale, AFK timeout, features, and premium tier. `create_user(name, bot=False, system=False, global_name=..., discriminator="0", public_flags=..., avatar=...)` returns a `UserHandle`; `bot=True` makes messages appear from a bot account, and the remaining keywords fill profile fields. `create_default_sound(...)` and `create_sticker_pack(...)` add the matching global fixtures; neither collection has default entries. The `guild` property returns the first guild created.
- **SKUs and entitlements.** `create_sku(name, *, type=..., flags=..., id=..., slug=...)` adds a catalog SKU. `seed_entitlement(sku, *, user=..., guild=..., type=..., id=..., starts_at=..., ends_at=..., deleted=..., consumed=..., scheduled_end_at=...)` writes history without an event and can run before startup. `await grant_entitlement(sku, *, user=..., guild=..., type=..., id=..., starts_at=..., scheduled_end_at=...)` commits a live grant and emits CREATE; it requires a started environment. `get_entitlement(id)` returns the recoverable handle, including after a timed-out grant. `seed_subscription(sku, *, user=..., id=..., sku_ids=..., entitlement_ids=..., renewal_sku_ids=..., current_period_start=..., current_period_end=..., status=..., canceled_at=...)` writes independent reporting state and emits nothing. Details and validation rules are in [SKUs, entitlements and subscriptions](guides/monetization.md).
- **Time and settlement.** `now()` returns aware UTC. `advance_time(seconds)` moves the shared clocks through deadlines and tracked timers, settling at each instant. `settle(timeout=None, idle=0.05)` joins runnable bot work; `idle` is the polling interval. `external_wait(awaitable, *, reason)` must be called from bot-owned work and takes a non-empty reason. `time_context()` selects the virtual SDK UTC helpers for driver code without claiming bot work.
- **Errors.** Reading `env.errors` returns a shallow list and acknowledges only what was captured so far. `env.error_cursor` and `env.errors_since(cursor)` inspect without acknowledging. `raise_errors()` raises the whole captured history as an `ExceptionGroup`, if there is any.
- **Diagnostics.** `transcript()` returns the ordered text record. `inject_error(method, path, *, status=500, code=0, message=..., times=1)` fails matching REST requests; `inject_cdn_error` separately simulates attachment download failures. `explain_permissions(actor, channel)` returns ordered permission steps. `permission_checks` exposes bot permission-bit checks, `observed_permissions()` unions the flags those checks required, and `degradations` plus `assert_no_degradations()` report successful requests with reduced effects. `http_requests` exposes the request log. See [Errors and diagnostics](guides/diagnostics.md) for fault matching and lifetime.
- **Lifecycle.** `start()` and `shutdown()` manage a manually driven environment; `run()` wraps the same pair. Only one `Env` may be live per event loop. `restart_bot(bot=None)` drains the old client, detaches it, and attaches a new one; pass a freshly constructed client, since reusing the same instance can re-register views and reload extensions.

## Request observability

::: mockcord.HttpLogEntry

`env.http_requests` returns the request records in the order the bot attempted them. `params` and `reason` hold the values Pycord passed to its transport, not normalized query text or encoded headers, and uploaded file contents are not stored. `json` keeps whatever JSON-compatible value was supplied, including a top-level list; both `params` and `json` are deep copies. A refused permission fills `denial` with structured detail while the Discord error body stays unchanged, and successful calls leave that field as `None`. See [Permission diagnostics](guides/diagnostics.md#permission-diagnostics).

## Builders

Builder objects represent setup state synchronously. They are created through `env.create_*` or through another handle. See [Builders arrange the world](concepts.md#builders-arrange-the-world).

::: mockcord.GuildHandle

`GuildHandle` is the root of guild fixtures. `add_member(user, roles=..., nick=..., avatar=...)` produces a `MemberActor`. Channel builders cover text, voice, stage, news, forum, and category kinds; channels accept an optional `category`, and text channels accept `overwrites` and `topic`. `create_role(name, permissions=..., **fields)` returns a `RoleHandle`. Fixture-level arrangement also includes `seed_presence`, `seed_integration`, `create_webhook(channel, name=..., *, integration=..., integration_id=...)` (with `link_webhook` for an explicit same-guild integration link), `set_command_permissions`, `set_vanity_url`, `create_scheduled_event`, `create_sound`, `create_emoji`, `create_sticker`, and `create_system_message`. Queries include `audit_log()`, `invites()`, `get_ban(...)`, `member_ids()`, `voice_states()`, `channels`, `roles`, `default_role`, `me`, `owner`, `id`, and `name`. `remove_member` dispatches the corresponding leave event. Setup through these builders is not added to the audit log unless it uses the bot's API.

::: mockcord.ChannelHandle

A `ChannelHandle` reads the live world: `last_message`, `history(viewer=...)`, `pinned_messages()`, `threads`, `is_thread`, `name`, `id`, and `mention`. `viewer` limits history to messages that user could see, which matters for ephemeral responses. The handle itself is authoritative fixture state; bot caches may redact fields the bot cannot observe.

::: mockcord.RoleHandle

`RoleHandle` exposes the role's `id`, `name`, and `mention`. It can be passed wherever builders accept a role.

::: mockcord.UserHandle

A `UserHandle` is the person outside a guild. It exposes profile fields (`id`, `name`, `global_name`, `discriminator`, `avatar`, `bot`, `system`, `mention`), the bot DM channel (`dm_channel`), and DM-scoped versions of the actor actions: `send_dm`, `edit`, `delete`, `set_reaction`, `set_poll_votes`, `click`, `select`, `submit_modal`, `slash`, `autocomplete`, and `available_commands`. `send_dm` accepts the same content and message keywords as guild sending where applicable. DM component and modal calls use the same value contract as `MemberActor`, while guild operations must use a `MemberActor`.

::: mockcord.WebhookHandle

A `WebhookHandle` exposes `id`, `name`, `channel_id`, and `integration_id`. `send(content="", *, username=None, avatar_url=None, embed=None, embeds=(), attachments=())` posts as the webhook, with optional per-message display overrides. Attachments use `(filename, bytes)` pairs.

### SKUs, entitlements, and subscriptions

`Env.create_sku()` adds an explicit catalog row, including subscription groups, which cannot be granted. `Env.seed_entitlement()` writes historical entitlement state without emitting a CREATE. A live grant comes from `await env.grant_entitlement(...)`, which settles the bot reaction and returns a handle; `env.get_entitlement(id)` recovers a handle by ID, including after a failed settlement. `Env.seed_subscription()` stores reporting-only subscription data that creates no entitlement and emits no gateway event. See [SKUs, entitlements and subscriptions](guides/monetization.md).

::: mockcord.SKUHandle

`SKUHandle.snapshot()` returns a fresh detached `discord.SKU` for the current bot generation. The handle's `id` is the catalog ID.

::: mockcord.EntitlementHandle

`EntitlementHandle.snapshot()` returns a detached `discord.Entitlement` representing current authoritative state. `end()` stops a started non-test subscription now and emits UPDATE while keeping history. `schedule_end(at_or_none)` sets or clears a future end action; the end is not exposed through `ends_at` until it executes. `revoke()` marks the row deleted and emits DELETE without making a refund claim. `replay_create()` re-emits the original CREATE without changing the row. Async transitions require a running environment and reject before mutating otherwise.

::: mockcord.SubscriptionHandle

`SubscriptionHandle.snapshot()` returns a fresh detached `discord.Subscription`. Seeded subscriptions are reporting state, not access grants.

## Actors

A `MemberActor` acts as one guild member. Obtain one from `guild.add_member(...)`. For direct messages and bot-DM application commands, use the member's `UserHandle`. See [Actors act as a user](concepts.md#actors-act-as-a-user).

::: mockcord.MemberActor

The actor's action set follows what a person can do in a guild:

- **Messages.** `send(channel, content="", *, reply_to=None, attachments=())` returns the created `discord.Message`; attachments are `(filename, bytes)` pairs. `edit`, `delete`, `set_pinned`, and `typing` cover the other text actions. `send_dm` is a convenience that delegates to the user handle.
- **Communication.** `react` and `unreact` emit the matching reaction events; `set_reaction` reconciles state without a redundant event. `forward(message, channel)` creates an immutable native forward snapshot. `vote`, `remove_vote`, and `set_poll_votes` use 1-based poll answer numbers.
- **Voice and presence.** `join_voice(channel, self_mute=False, self_deaf=False)`, `leave_voice()`, and `set_voice(self_mute=..., self_deaf=...)` maintain connection state only. `set_status(status)` changes an explicit presence fixture and announces `PRESENCE_UPDATE` only when the outward status changes. `subscribe_event` and `unsubscribe_event` accept an ID or an object with `.id`.
- **Application commands.** `slash(channel, name, /, **options)` and `autocomplete(channel, name, option, value, /, **filled)` target guild and global commands visible to this member. `context_menu(channel, name, target)` handles user and message menus. `available_commands(channel)` lists visible leaf invocations. See [Command visibility](guides/testing-slash-commands.md#command-visibility).
- **Components.** `click(message, *, label=None, custom_id=None)`, `select(message, values, *, custom_id=None)`, and `submit_modal(shown, values)` dispatch real interaction events; component helpers accept a message or a result's response message. See [Components and modals](guides/components.md).

Properties `id`, `name`, `mention`, and `member` expose the simulated identity and live SDK member.

### Command helpers

::: mockcord.MemberActor.available_commands
    options:
      heading_level: 4

::: mockcord.UserHandle.available_commands
    options:
      heading_level: 4

::: mockcord.UserHandle.slash
    options:
      heading_level: 4

::: mockcord.UserHandle.autocomplete
    options:
      heading_level: 4

`UserHandle.slash()` and `UserHandle.autocomplete()` run global commands whose declared contexts include `BOT_DM`. The resulting interaction has no guild. `available_commands()` reports the leaf invocations visible to a member in a channel, or to a user in their bot DM. See [Bot-DM commands](guides/testing-slash-commands.md#bot-dm-commands).

## Results

Interaction and component operations return an `InteractionResult`. Which helpers produce one, and how to read its response, followups, modal, and flags, is covered under [Inspecting the result](guides/interactions.md#inspecting-the-result).

::: mockcord.InteractionResult

`acknowledged` says whether the callback produced an initial response; `deferred` distinguishes a loading original or deferred component update; `ephemeral` reflects the response's visibility. `response` is the initial response message or `None`, and `followups` holds independent followups only. `modal` is the raw modal payload when one was shown, and `autocomplete_choices` contains the choices returned by an autocomplete callback. Reads are live for state but return detached nested payloads for mutable message fields.

::: mockcord.ResponseMessage

`ResponseMessage` is a detached view of one message payload, with `id`, `channel_id`, `content`, `embeds`, `components`, `attachments`, `flags`, `ephemeral`, and the full `discord.Message` as `message`. `attachments` contains the same SDK attachment objects a normal message would carry.

## Assertions

These functions do not depend on a test runner, and their failure messages describe the bot's observed behavior. `assert_sent` reads a channel's latest visible message (optionally for a `viewer`); `assert_responded` reads an interaction's initial response; `assert_message` checks a supplied message or response. The content checks accept `content`, `contains`, `embed_title`, `component_text`, and `component_custom_id`; the interaction and message checks also accept `ephemeral`. Omitted arguments are not checked. `assert_error` matches a captured error by type, Discord code, or text and returns it, while `assert_no_errors` checks the complete captured history. See [Assertions](guides/diagnostics.md#assertions).

::: mockcord.assert_sent

::: mockcord.assert_responded

::: mockcord.assert_message

::: mockcord.assert_error

::: mockcord.assert_no_errors

## Errors

`BackendError` carries the Discord status, numeric code, message, and optional form-error tree; `to_json()` returns that shape. `SetupError` marks a problem with the test side. `OptionError` adds the failing validation code and option name. `RouteNotImplemented` carries the method and path that has no handler. `UnsupportedField` carries the method, path, and rejected field names, plus an optional note.

::: mockcord.OptionError

An `OptionError` carries the failing rule in `.code`; `.option` holds the option name unless the code is `command-not-leaf`, in which case it is `None`. The [slash command guide](guides/testing-slash-commands.md#validate-options) lists the codes.

::: mockcord.BackendError

::: mockcord.SetupError

::: mockcord.RouteNotImplemented

::: mockcord.UnsupportedField

`RouteNotImplemented` and `UnsupportedField` are not `discord.HTTPException` subclasses. Catch them deliberately if a test wants to assert that the bot's error handling does not hide an unsupported operation. See [Unimplemented routes and fields](guides/diagnostics.md#unimplemented-routes-and-fields).

## Pytest integration

The bundled plugin is part of the supported surface. It supplies the `mockcord_env` fixture and the `mockcord` marker; the test project defines `mockcord_bot`. The fixtures and command-line options are documented under [The pytest plugin](guides/fixtures.md#the-pytest-plugin) and [Suite reports and failure sweeps](guides/diagnostics.md#suite-reports-and-failure-sweeps).
