---
title: "Messages and prefix commands"
description: "Drive Pycord message parsing and prefix commands with MockCord: send, reply, attach, edit, delete, pin, forward, and assert real messages."
---

# Messages and prefix commands

A simulated user's message travels through the gateway into Pycord's real parser, cache, prefix handling, converters, and checks. The bot's reply travels back through the fake REST API and is announced to the cache like a production message. Nothing between those steps is stubbed.

## Sending as a user

Calling `actor.send(channel, content, *, reply_to=None, attachments=())` returns the genuine `discord.Message` stored in the cache:

```python
message = await alice.send(channel, "!ping")
```

A user can attach files and reply:

```python
await alice.send(
    channel,
    "look at this",
    attachments=[("notes.txt", b"hello")],
)
await alice.send(channel, "replying!", reply_to=message)
```

Attachments use `(filename, bytes)` pairs, and `attachment.read()` works against the in-memory CDN.

The other user-side message actions use the same actor:

```python
await alice.edit(message, "edited content")
await alice.delete(message)
await alice.set_pinned(message, True)
await alice.typing(channel)
```

Permissions are enforced. Sending checks `send_messages`, or `send_messages_in_threads` inside a thread. Deleting another user's message requires `manage_messages`. Pinning and unpinning require `pin_messages`; `manage_messages` alone does not grant it. A denied simulated-user action raises `SetupError`. Denied bot actions become Discord errors with real codes.

Flags Discord treats as immutable after creation are preserved by edits: an ephemeral message stays ephemeral, and `IS_COMPONENTS_V2` can be turned on but not off. `SUPPRESS_EMBEDS` may still be toggled.

## External bot and webhook messages

Use a fixture webhook or an external bot member to exercise message listeners.
Both methods deliver a normal gateway message and return a Pycord message.

```python
hook = guild.create_webhook(channel, "DISBOARD")
message = await hook.send(
    embed=discord.Embed(description="Bump done!"),
    interaction_user=alice,
    interaction_name="bump",
)

other_bot = env.create_user("External Bot", bot=True)
member = guild.add_member(other_bot)
await other_bot.send_as_bot(channel, "A response", interaction_user=alice)
```

The optional `interaction_user` accepts a same-environment user handle or member
actor and creates application-command `interaction_metadata`. By default no
legacy `Message.interaction` is present. Pass `interaction_name` with the user
to also populate the separate deprecated legacy interaction field. Pycord
exposes the command name only on that legacy field.

These are synthetic fixture options for testing consumers of interaction events.
Discord's incoming webhook API does not accept these fields. A webhook fixture
has a webhook ID and author ID matching the webhook, while an external bot
member has no webhook ID. Neither method invokes a real application command.

`send_as_bot` seeds a message directly and bypasses the external bot's send
permissions and thread-state checks. For permission-checked actions, use
`member.send(channel, ...)` instead. That action does not
add synthetic interaction metadata.

## Converters and checks

Converters resolve against the bot's populated cache:

```python
await alice.send(channel, f"!whois {alice.mention}")
```

`@commands.has_permissions(...)`, `@commands.cooldown(...)`, custom checks, and error handlers are Pycord's own machinery running over real data. Cooldowns can be advanced with [time control](time-control.md).

## Forwarding

`actor.forward(message, channel)` or Pycord's native `await message.forward(destination)` creates an immutable forward snapshot:

```python
source = await alice.send(channel, "Evidence", attachments=[("proof.txt", b"original")])
forwarded = await alice.forward(source, destination)

assert forwarded.reference.type is discord.MessageReferenceType.forward
assert forwarded.message_snapshots[0].content == "Evidence"
assert await forwarded.message_snapshots[0].attachments[0].read() == b"original"
```

Both paths store a type-1 reference and a snapshot, not a live `referenced_message`. Forwarding does not ping the original author. Source visibility and history access plus destination send and attachment permissions are enforced. SDK forwarding also requires application-level content access.

Snapshot metadata is copied when the forward is created and detached on observation. Later source edits or deletion and mutation of returned objects do not change it. Existing CDN bytes are reused. Actors and fixture history see authoritative snapshots; bot gateway and REST observations apply the normal Message Content policy.

Forwarding a message that is already a forward raises `NotImplementedError`. Discord documents a nesting limit but does not describe how nested snapshots and outer annotations combine, so MockCord neither flattens them nor invents another error. Ordinary forwards, including outer annotations supplied through the native SDK, work.

## Reactions and polls

```python
await alice.react(message, "👋")
await alice.unreact(message, "👋")
```

`set_reaction(message, emoji, reacted=...)` makes the user's reaction match the requested state without duplicating events. Use `react` and `unreact` when the test wants to emit the add or remove action itself. [Threads, reactions and DMs](threads-reactions-dms.md) covers the resulting events and DM behavior.

Poll votes use `actor.vote(message, answer=...)`, `actor.remove_vote(...)`, or `actor.set_poll_votes(...)`. See [Guild, voice and extended features](moderation-and-guild.md#polls).

## Direct messages

Direct messages work in both directions between a simulated user and the bot:

```python
await alice.send_dm("hello bot")
history = alice.user.dm_channel.history()
```

A user-to-bot DM fires `on_message` with `message.guild is None`. Use the `UserHandle` (`alice.user`) for DM commands, components, and modals. A bot cannot send a DM to another bot account: opening the DM channel succeeds, and the send fails with `403 50007`. See [Threads, reactions and DMs](threads-reactions-dms.md#direct-messages).

## Asserting what the bot did

The helpers return genuine `discord.Message` instances:

```python
assert channel.last_message.content == "Pong!"
assert channel.history()[-1].embeds[0].title == "Help"
assert channel.pinned_messages() != []
assert channel.last_message.reference.message_id == original.id
```

`channel.history()` gives visible messages starting with the oldest; `channel.last_message` gives the newest or `None`. Pass `viewer=` to make the result respect ephemeral visibility:

```python
visible_to_mod = channel.history(viewer=mod)
```

The actor helpers `assert_sent`, `assert_responded`, and `assert_message` check content, substring, embed title, component text, component custom ID, and visibility. On failure they print what the bot actually sent. See [Assertions](diagnostics.md#assertions).

## Error capture

Unhandled exceptions raised by command handlers, application-command callbacks, and event listeners land in `env.errors`:

```python
await alice.send(channel, "!broken")
assert isinstance(mockcord_env.errors[-1].original, discord.Forbidden)
assert mockcord_env.errors[-1].original.code == 50013
```

Reading `env.errors` acknowledges the captured prefix. Uninspected errors fail the test at teardown unless `check_errors=False`. See [Error diagnostics](diagnostics.md).

## Validation limits

Message creation and edits share validation across bot HTTP requests, actor helpers, and the backend.

- Message content is limited to 2000 characters.
- A message may contain at most 10 embeds.
- Embed text totals at most 6000 characters across all embeds.
- Embed limits include title 256, description 4096, 25 fields, field name 256, field value 1024, footer text 2048, and author name 256.
- Leading and trailing whitespace in each embed text field is excluded from these counts; stored text is unchanged.
- Counts use Python's Unicode `len`.

A validation rejection from bot code is raised by Pycord as `discord.HTTPException` with code `50035`; calling the backend or an actor directly raises `mockcord.BackendError` with that code where applicable.

Every new user or bot message needs at least one of content, an attachment, an embed, components, a sticker, or a poll. A message may still omit text when one of the other payloads is present. An edit can clear individual fields, including using `None`, and may leave an existing message with no content. Service messages and interaction deferrals that carry no content are handled outside this check.

Interaction message responses validate before acknowledgement; a rejected response can be retried. Updating an interaction's source message requires an actual source message, such as a component interaction or a modal opened from one.

## Service messages and empty channels

Pinning a message, creating a message thread, adding a member to a configured system channel, and channel-name changes can create typed service messages. These update `channel.last_message` and may arrive after the operation's primary event. Keep the returned message or ID, or filter history by `Message.type`, rather than assuming the final history item is always the bot's reply.

`GuildHandle.create_system_message` seeds a typed service message for offline setup:

```python
guild.create_system_message(
    channel,
    discord.MessageType.pins_add,
    author=alice,
    referenced_message=message,
)
```

Its text and identity references are generated by the backend. It does not model call or payment transport.

## Forum post atomicity

Forum posts prepare the full starter message and read uploaded files before creating a thread or storing CDN objects. A validation or upload-read failure leaves no thread, starter message, or gateway event behind. Subscribers to `THREAD_CREATE` and `MESSAGE_CREATE` then see complete thread, starter, and parent state.

Upload preparation consumes file streams. If a later upload read fails, earlier streams have already been read and must be rewound or replaced before retrying. This guarantee does not cover arbitrary subscriber exceptions after gateway publication begins.

## Next

- [Slash commands and interactions](interactions.md)
- [Components and modals](components.md)
- [Threads, reactions and DMs](threads-reactions-dms.md)
- [Recipes](../cookbook.md)
