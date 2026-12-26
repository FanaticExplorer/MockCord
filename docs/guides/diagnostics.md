---
title: "Errors and diagnostics"
description: "Inspect bot errors, transcripts, HTTP records, permission decisions, fidelity degradations, and injected failures with MockCord."
---

# Errors and diagnostics

MockCord makes bot behavior observable without adding logging to the bot. This guide covers error capture, assertions, the transcript, the HTTP request log, permission diagnostics, degradations, and fault injection.

## Test failed — what now?

Start with where the failure comes from:

### Setup or arrangement error

`mockcord.SetupError` or `mockcord.OptionError` raised by an actor call means the test arranged or drove the world incorrectly. These do not appear in `env.errors`; read the exception message, and for option failures read `.code` and `.option`, then fix the arrangement.

### Failed assertion

The [assertion helpers](#assertions) print the actual response or recent channel history. The [transcript](#the-transcript) and [HTTP records](#http-request-records) show what the bot sent when an assertion checks only one field.

### Bot error at teardown

`ExceptionGroup("bot raised ...")` means the bot raised an error after the last acknowledged point and the test did not acknowledge it. This includes an exception your bot's own error handler consumed, because the handler still lets MockCord record the original. Inspect the group, fix the bot, and acknowledge an expected failure only after checking every error captured up to that point. Acknowledgement is prefix-wide, not per error; see [Acknowledgement and non-consuming reads](#acknowledgement-and-non-consuming-reads).

### Acknowledgement and non-consuming reads

Reading `env.errors` returns the full captured list and acknowledges **every error captured up to that moment**, not only the error you matched or selected. Teardown re-raises only errors captured after the last acknowledged prefix, so an earlier error is not raised again; an earlier unexpected error in that acknowledged prefix is no longer reported at teardown either. `assert_error(...)` reads and acknowledges the same way, because it reads `env.errors`. A later error still fails teardown: acknowledging is not the same as disabling error checking.

!!! warning "Inspection acknowledges the whole prefix"
    Do not read `env.errors` or call `assert_error(...)` merely to inspect results when earlier unexpected errors should still fail the test. That read acknowledges all captured errors up to that point. Use `env.error_cursor` and `env.errors_since(cursor)` first; both are non-consuming.

To inspect without acknowledging and without changing what teardown reports, use the cursor:

```python
cursor = mockcord_env.error_cursor
# ... run the action that may fail ...
for error in mockcord_env.errors_since(cursor):
    print(repr(error))
```

`env.raise_errors()` is the explicit cleanliness check: it raises an `ExceptionGroup` for the whole captured history, including errors you previously acknowledged, and acknowledges the prefix it checked. `check_errors=False` on `mockcord.run`, `Env`, or `@pytest.mark.mockcord` turns off automatic teardown checking; use it only when the test owns error inspection.

`env.transcript()`, `env.http_requests`, `env.permission_checks`, and `env.explain_permissions(...)` do not acknowledge errors. They are safe to inspect while deciding whether a failure is expected. Permission refusals appear as `DENIAL` transcript lines and as the failing request record's `denial` field; their Discord error text is unchanged.

`CommandNotFound` is deliberately not captured, because a message that matches no prefix command is not a bot fault. An empty `env.errors` therefore does not prove that a user's message ran a command; check the channel or interaction response when that distinction matters.

For first-time setup, return to the [Quickstart](../quickstart.md) and the [Task guides](index.md). The complete notes-bot project shows acknowledged expected errors in its [role-denial test](example-scenarios.md#test-moderator-role-is-required-for-moderator-note) and [cooldown test](example-scenarios.md#test-cooldown-blocks-then-resets-after-sixty-seconds), and its [injected API failure test](example-scenarios.md#test-injected-api-failure-is-captured-and-visible-in-diagnostics) shows the failure and transcript inspection together.

## Captured errors

Unhandled exceptions from command handlers, application-command callbacks, event listeners, view callbacks, and bot-owned tasks do not crash the bot. They are captured in `env.errors`:

**Partial example.** It assumes a `!broken` command whose handler lets a `discord.Forbidden` error escape, for example a command that posts without permission. For a complete runnable captured-error test, see the [injected API failure test](example-scenarios.md#test-injected-api-failure-is-captured-and-visible-in-diagnostics).

```python
await alice.send(channel, "!broken")
assert isinstance(mockcord_env.errors[-1].original, discord.Forbidden)
assert mockcord_env.errors[-1].original.code == 50013
```

Raised exceptions appear in `env.errors` in the order they happened. `CommandNotFound` is deliberately omitted, because a message that matches no command is not treated as a fault.

### Error acknowledgement and teardown

Reading `env.errors` returns a shallow list snapshot and acknowledges **all errors in the currently captured prefix**. A later error, including one captured during shutdown, still fails teardown. Previously acknowledged errors are not re-raised alongside it, including any earlier unexpected error that was in the acknowledged prefix. Exception objects and tracebacks are preserved.

Saving an empty snapshot does not acknowledge errors that arrive later. Mutating a snapshot does not change the captured history. `env.raise_errors()` checks the entire captured history, including errors already inspected.

Three common patterns:

```python
# 1. Inspect; your assertions own correctness.
assert mockcord_env.errors == []

# 2. Assert cleanliness explicitly at any point.
mockcord_env.raise_errors()

# 3. Opt out of automatic checking.
async with mockcord.run(bot, check_errors=False) as env:
    ...
```

`env.raise_errors()` raises an `ExceptionGroup` containing the whole captured history, even errors already read, and returns when nothing was captured. It acknowledges only the current prefix, so failures that arrive later still fail teardown. `check_errors=False` turns off automatic checking. If the test body is already raising, teardown does not replace that exception.

`env.error_cursor` and `env.errors_since(cursor)` provide observation without side effects: they leave the error history unconsumed and teardown checking enabled.

## Assertions

MockCord ships plain functions whose failure messages show what the bot did. They do not require pytest:

```python
from mockcord import assert_sent, assert_responded, assert_error

await alice.send(channel, "!ping")
assert_sent(channel, content="Pong!")

result = await alice.slash(channel, "hello")
assert_responded(result, contains="hi", ephemeral=True)
```

`assert_sent`, `assert_responded`, and `assert_message` check only the fields you pass:

- `content`
- `contains`
- `embed_title`
- `component_text`
- `component_custom_id`
- `ephemeral` on `assert_responded` and `assert_message`

`assert_sent` checks the channel's most recent visible message and prints recent history when it fails. `assert_responded` checks the interaction's response message and prints whether the bot deferred or opened a modal instead.

`assert_error` matches a captured error, including Pycord's wrapped `.original`:

```python
# Expected error: assert it and let acknowledgement cover it for teardown.
env.inject_error("POST", "/channels/*/messages", status=403, code=50013)
await alice.send(channel, "!post")
assert_error(env, discord.Forbidden, code=50013)
```

`assert_error` reads `env.errors`, so it acknowledges every error captured up to that point, not only the matched error. Do not pair it with a cleanliness check in the same test:

```python
# Clean run: no expected errors, so assert the whole history is empty.
await alice.send(channel, "!ping")
assert_no_errors(env)
```

`assert_no_errors` delegates to `env.raise_errors()`: it inspects the full history, including previously acknowledged errors, and raises an `ExceptionGroup` when anything is present. Calling it after `assert_error` would raise the error you just accepted. Use it only in a test where no error is expected; to check for new errors after an expected one, use `env.error_cursor` and `env.errors_since(cursor)` as shown under [Acknowledgement and non-consuming reads](#acknowledgement-and-non-consuming-reads).

## The transcript

Calling `env.transcript()` gives a chronological, readable log of gateway traffic and REST calls:

```python
print(mockcord_env.transcript())
# GATEWAY MESSAGE_CREATE            author=alice content='!ping'
# REST    POST /channels/123/...    content='Pong!'
```

Dropped gateway events and message-content censoring are included, along with permission denials:

```text
DROPPED  GUILD_MEMBER_ADD  'requires the members intent'
CENSORED MESSAGE_CREATE    'content hidden: requires the message_content intent'
DENIAL   ...
```

The pytest plugin attaches the transcript to failing tests. The transcript is a diagnostic record and may contain authoritative message content even when the bot's gateway view was redacted.

## HTTP request records

Each REST attempt, successful or not, appears in `env.http_requests` as an `HttpLogEntry`:

```python
posts = [
    entry
    for entry in mockcord_env.http_requests
    if entry.method == "POST" and "/messages" in entry.path
]
assert len(posts) == 1
assert posts[0].json["content"] == "Pong!"
```

Each record has `method`, `path`, `params`, `json`, `reason`, and `denial`. Values preserve Pycord's transport arguments:

- `params` and `reason` are not wire-normalized query strings or encoded headers.
- Uploaded files are not captured.
- `json` preserves every supplied JSON-compatible shape, including top-level arrays.
- `params` and `json` are detached deep snapshots.
- The record is appended before fault injection and route handling, so failed and unimplemented requests remain visible.

Permission refusals additionally populate `denial` with structured authorization detail. Successful requests leave it `None`. The diagnostic is separate from Discord's authentic error body.

## Permission diagnostics

Inspect the effective bits without actually making a failing request:

```python
trace = mockcord_env.explain_permissions(mockcord_env.bot.user, channel)
effective = discord.Permissions(trace["effective"])
for step in trace["steps"]:
    print(step["source"], step["before"], step["after"])
```

The result contains `actor_id`, `guild_id`, the requested `channel_id`, the inherited `permission_channel_id`, ordered `steps`, and final integer `effective` bits. Each step has `source`, `before`, `allow`, `deny`, and `after`; `after = (before & ~deny) | allow`. Roles and overwrites include their target IDs. Administrator resets to the canonical all-permissions mask, discarding unknown bits. Thread explanations resolve inherited parent overwrites.

The trace walks base roles, owner and Administrator bypasses, `@everyone`, combined role and member overwrites, and active timeouts. It models permission bits, not every REST rule: thread state, channel visibility, and role hierarchy can reject an operation on their own.

Bot permission refusals add `DENIAL` entries to the transcript and structured denial detail to the failing HTTP request. Discord exception text and error JSON remain unchanged.

`env.permission_checks` is a detached copy of the bot's permission-bit checks. Records carry the actor, guild, and channel IDs, the required and missing permission names, effective bits (or `None` when access was refused before they could be computed), the outcome, and a reason or Discord code when relevant. A channel-access refusal reached through a permission check is still recorded with `reason="missing_access"`; `missing` names `view_channel` only when that specific bit is absent, and can be empty when membership or the channel/guild relationship is the problem. A role-hierarchy refusal is not a permission-bit check and does not appear in `permission_checks`; find it in the transcript's `DENIAL` line and the request record's `denial` field. Authorization refusals raised outside the permission-check path appear only in those two places as well.

```python
observed = mockcord_env.observed_permissions()
print([name for name, used in observed if used])
```

`observed_permissions()` returns a `discord.Permissions` union of exercised flags, including denied checks and nonthrowing checks for requested send effects. In Pycord 2.8.1, `discord.Permissions` is iterable over `(name, enabled)` pairs, so the example above works. Implicit guild-channel access contributes `view_channel`. DM checks do not invent guild permission requirements. History and pin listings also record their nonthrowing `read_message_history` checks: without that permission, the listings still succeed with an empty result, and the check is refused without an invented HTTP error.

Observed flags describe only paths this environment exercised. They are not a least-privilege guarantee for the whole bot.

### Silent degradations

When a request succeeds but Discord would have reduced its effect, MockCord records the difference in `env.degradations`:

```python
for degradation in mockcord_env.degradations:
    print(degradation["kind"])
mockcord_env.assert_no_degradations()
```

Records are detached snapshots with a `kind` and operation detail. Modeled ordinary-send cases include:

- `tts_permission_dropped`: missing TTS permission.
- `unmentionable_role_ping_dropped`: unmentionable role ping.
- `normal_message_ephemeral_ignored`: ephemeral flag ignored on a normal send.
- `external_emoji_permission_stripped`: known external custom emoji without the external-emoji permission.

An explicit allowed-mentions policy suppressing a ping is intentional, not a degradation. Unknown emoji IDs are not guessed or rewritten. Successful TTS creates retain `tts=True` in the create result and event, while ordinary bot messages read later have `tts=False`.

`assert_no_degradations()` is opt-in; ordinary teardown does not fail on recorded degradations.

### Suite reports and failure sweeps

The plugin adds two options:

```bash
pytest --mockcord-observed-permissions
pytest --mockcord-sweep
```

`--mockcord-observed-permissions` aggregates exercised flags across environments and xdist workers. Missing worker reports mark coverage incomplete.

`--mockcord-sweep` runs every test once as usual, then reruns each passing test with fresh function-scoped fixtures for every permission it observed. It finds environments created through `mockcord_env`, directly, or with `mockcord.run`.

The sweep revokes real bot-exclusive roles and bot member overwrites, not HTTP fault responses. REST enforcement, interaction `app_permissions`, and cached `channel.permissions_for(guild.me)` therefore agree. A channel overwrite can revoke a channel permission while `guild.me.guild_permissions` correctly retains the guild-level grant.

Report statuses:

- **clean**: the rerun completed with no unhandled bot errors.
- **finding**: the bot raised an unhandled error or the application failed under revocation. Findings make pytest exit unsuccessfully.
- **unsupported**: the case cannot be swept faithfully, for example because of broader-scoped fixtures, reused environments, Administrator bypasses, or guild-scoped grants that cannot be removed without changing other members. Unsupported cases are not evidence that the bot handles revocation.
- **not_swept**: the baseline did not pass or no flags were observed.

Assertions made by the test driver that stop holding once permissions are removed are ignored. An assertion that fails inside application code counts as a finding, just like any other unhandled bot exception, and reports the permission and source location. A refusal the application handles is not a finding. When custom event, prefix-command, application-command, View, or Modal error handlers consume an error successfully, the sweep treats it as handled; a handler that raises or re-raises still produces a finding.

Routed errors remain in `env.errors` for normal diagnostics and its existing assertion policy. The sweep distinguishes observations from unhandled runtime failures. Env-owned callback/task errors and settlement timeouts carry bot-ownership evidence. Direct product calls can produce findings when their traceback reaches application code under pytest's root outside `testpaths`; keep helpers under those test paths.

No roles are cloned and no whole-world rollback is used. Explicit later permission edits relinquish ownership of the old suppressed bit; unrelated role and overwrite edits are retained. A baseline using only permissionless interaction callbacks may observe no flags; that is not revocation coverage.

## Injecting API failures

`env.inject_error` makes matching REST calls fail:

```python
mockcord_env.inject_error("POST", "/channels/*/messages", status=500, times=1)
```

| Parameter | Default | Meaning |
| --- | --- | --- |
| `method` | required | HTTP method to match, or `"*"` for any. |
| `path` | required | `fnmatch` pattern against the API path. |
| `status` | `500` | HTTP status to return. |
| `code` | `0` | Discord JSON error code, such as `50013`. |
| `message` | injected default | Error message. |
| `times` | `1` | Number of matching calls that fail. `None` keeps the fault active for the rest of the test. |

```python
# Fail the first two attempts, then let the call through.
mockcord_env.inject_error("POST", "/channels/*/messages", status=429, times=2)

# Make every ban call fail with a realistic 50013.
mockcord_env.inject_error("PUT", "/guilds/*/bans/*", status=403, code=50013, times=None)
```

The failing request arrives at Pycord as a genuine `discord.Forbidden` or `discord.HTTPException` carrying the requested status and code, causing the bot's own error handling to run.

### Injecting CDN failures

Attachment downloads use Pycord's CDN transport, separate from REST calls. Use
`env.inject_cdn_error` to fail matching CDN reads, including `Attachment.read()`
and `Attachment.to_file()`.

```python
mockcord_env.inject_cdn_error("*/report.txt", status=404, times=1)
with pytest.raises(discord.NotFound):
    await attachment.to_file()
```

The first matching fault wins. A nonempty string pattern is matched against the
complete URL using case-sensitive `fnmatch` rules. `status` must be an integer
from 400 through 599. `code` and `message` have the same defaults as
`inject_error`. `times` must be a positive integer or `None` for a persistent
fault. Remaining faults and counts survive `restart_bot()` for the lifetime of
the environment. CDN reads do not consume REST faults or appear in
`env.http_requests`. No network requests are made.

**Complete runnable test.** The [notes-bot project's injected API failure test](example-scenarios.md#test-injected-api-failure-is-captured-and-visible-in-diagnostics) injects a `500` for the announcement `POST`, asserts the captured `discord.HTTPException` and its status, and checks that the same request and content appear in `env.http_requests` and the transcript.

## Settlement timeouts and recovery

Actor operations, `env.settle()`, and the pre-restart drain use `settle_timeout`, which defaults to five seconds. One call can use a different limit with `env.settle(timeout=...)`. Startup READY settlement has its own fixed budget, separate from this option; restart spends a fresh READY budget and then a separate guild-replay budget. These limits govern settlement, not the lifetime of lifecycle callbacks or login.

A timeout or cancellation does not release ownership or pretend work completed. State may already have changed. Release the real dependency, then invoke a later actor action or `env.settle()` to join the resumed work. Do not rerun the original actor action to recover.

`TimeoutError` reports the operation, effective timeout, bot-owned task or callback, wait reason, and any recognized waits left parked. Unknown waits with no declaration and real timers remain active.

See [External waits and settlement](../concepts.md#actors-wait-for-the-bot) for the declaration API.

## Unimplemented routes and fields

If the bot uses a route MockCord does not implement, it raises `RouteNotImplemented` naming the route. If an edit or create sends a field MockCord does not honor, it raises `UnsupportedField`. Neither is a `discord.HTTPException`, so broad Discord error handling should not swallow them.

See the [parity matrix](../parity-matrix.md) and, for Pycord-specific gaps, the [Pycord route inventory](pycord-route-inventory.md).

## Next

- [Fixtures and configuration](fixtures.md)
- [Permissions](permissions.md)
- [Recipes](../cookbook.md)
