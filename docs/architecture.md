---
title: "Architecture"
description: "How MockCord replaces Pycord's transport seams with an in-memory backend, settles bot work deterministically, and keeps internal compatibility checks isolated."
---

# Architecture

MockCord places a simulated Discord behind a real, unmodified Pycord bot. It intercepts the two directions in which Pycord talks to Discord, and leaves models, command handling, and the cache to the SDK.

## Two transport seams

Two entry points carry almost all Discord-facing traffic:

1. **REST requests**: ordinary calls arrive at `HTTPClient.request(route)`; asynchronous interaction webhooks reach their own adapter's `request` method first and then follow the same route. A small set of other HTTP helpers share this layer.
2. **Gateway events**: each payload is handed to Pycord's `ConnectionState.parsers` for that event.

MockCord supplies its own implementation behind both entry points. The REST side dispatches into the in-memory backend; the gateway side injects payloads through the same parsers Pycord uses in production. Models, converters, the command tree, checks, views, and cache therefore stay untouched.

```text
test -> builders / actors -> virtual backend (one source of truth)
                                  |                     |
                 gateway payloads v                     v REST responses
                 ConnectionState.parsers      FakeHTTPClient route table
                                  |                     ^
                                  v                     |
                            your unmodified bot
```

## One backend, two projections

One mutable backend stores the simulated world, and both gateway events and REST responses are projected from it. Sending a message updates that store; the resulting REST reply and `MESSAGE_CREATE` event therefore describe the same channel state, so listeners and the cache cannot drift apart.

Backend operations perform the writes and dispatch their gateway events. The HTTP layer reads request input, checks authorization, chooses one backend operation, and serializes what comes back. An operation that touches several records validates all input before committing any model state or event, while route handlers pass through the caller, audit reason, and related HTTP context.

The backend holds guilds, channels, members, roles, messages, commands, interactions, invites, expressions, audit entries, polls, scheduled events, voice state, monetization records, and the other objects MockCord models. Builder handles write these records directly. Read helpers return real Pycord objects, either from the bot's cache or from detached payloads built out of backend state.

## Sharding

For each active shard, an `AutoShardedClient` gets its own fake gateway adapter. A router computes Discord's snowflake shard and delivers each event once. The adapters share the client's real `AutoShardedConnectionState`, so cache and readiness behavior remain Pycord's despite the absence of sockets or inter-process communication.

A worker receives guild events only for guilds on its shards. Events without a guild, along with entitlement events, follow Discord's routing to shard zero. Multi-process IPC is outside the model.

## Loud gaps

A request for a route with no handler raises `RouteNotImplemented` and names the route. A create or edit field the handler ignores raises `UnsupportedField`. Neither failure is papered over with an invented success.

Errors from the backend become the corresponding `discord.Forbidden`, `discord.NotFound`, or `discord.HTTPException` subclass with Discord's JSON code. Bot code that catches those classes therefore takes the same branches it would on a real API response.

Where possible, payload serializers are typed against Pycord's `discord.types` definitions. A future Pycord release that changes those shapes can then be caught by the type checker and by parser conformance tests.

## Deterministic settlement

Before the bot creates a task or callback, a context-local provenance scope records that the work belongs to the bot. That ownership follows descendants through parking, wake-up, timeout, restarts, and shutdown.

Settlement waits until owned tasks and callbacks become idle or park on a wait the simulator recognizes, and it includes work that has moved to executors. Recognized waits cover `Client.wait_for`, view and modal completion or expiry, `discord.ext.tasks` intervals, composite waits such as `gather`, `shield`, `wait`, and `TaskGroup`, declared `external_wait` calls, and verified sleep timers far in the future.

A public actor, builder, lifecycle, or time-control call takes an exclusive operation guard before it changes anything. If settlement fails, ownership remains with the operation, so a later call can join the resumed work without starting the original action again.

`Env` owns the lifecycle and the virtual world. The supporting work is split across internal modules:

- `_runtime.py` installs and restores hooks and tracks tasks, callbacks, executors, and external waits.
- `_settlement.py` decides which parked waits are safe and drains callbacks.
- `_clock.py` and the runtime clock hooks give bot-owned work virtual UTC and monotonic time.
- `_sdk_internals.py` holds the private Pycord touchpoints and the import-time check that they still exist.
- `_modal.py` validates modal submissions, applies actor permissions, and dispatches them.
- `backend/` holds state, models, operations, serializers, the permission engine, and access rules.
- `http/` holds the fake client, request dispatcher, and route handlers.
- `gateway.py` holds the fake gateway and shard adapters.

## Time and independence

`advance_time()` walks the shared UTC clock through resource deadlines and bot timers, stopping at intermediate instants. ID allocation leaves the clock alone. The origin is set when the environment is constructed and remains across restarts.

Bot-owned work and driver contexts use Pycord's UTC helpers against the virtual clock. MockCord does not replace the application's clock or the global `datetime` implementation; application code should read `env.now` through an existing time seam.

At most one `Env` can be live on an event loop. Hook installation is reference-counted, and the hooks are removed when the last environment detaches.

## What it never does

MockCord does not connect to Discord and has no integration mode. It never automates a real client, consumes a bot token, opens a network socket, or reports telemetry. The process remains local and deterministic.

## Next

- [Parity matrix](parity-matrix.md)
- [Performance](performance.md)
- [Test without a token](guides/test-without-token.md)
- [Error diagnostics](guides/diagnostics.md)
