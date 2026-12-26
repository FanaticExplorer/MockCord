---
title: "Threads, reactions and DMs"
description: "Test Pycord thread creation and messaging, reaction events, direct-message flows, and DM-scoped actor behavior with MockCord."
---

# Threads, reactions and DMs

Threads, reactions, and direct messages use the same real-machinery, permission-checked model as channel messages and interactions.

## Reactions

Reaction adds and removals by a simulated user reach the bot as both the raw and cached event variants, including the removal callbacks:

```python
message = await alice.send(channel, "vote!")

await alice.react(message, "👍")     # checks add_reactions and emits the gateway event
await bob.react(message, "👍")
await alice.unreact(message, "👍")

fetched = channel.last_message
counts = {str(reaction.emoji): reaction.count for reaction in fetched.reactions}
assert counts["👍"] == 1
```

With `await alice.set_reaction(message, "👍", reacted=True)`, the user's reaction is brought to the requested state and no event is emitted if it already matched. Choose `react` or `unreact` when the test needs an add or remove event to fire.

The bot can clear reactions:

```python
await message.clear_reactions()        # MESSAGE_REACTION_REMOVE_ALL
await message.clear_reaction("👍")     # MESSAGE_REACTION_REMOVE_EMOJI
```

A reaction listener that drives a role menu or confirmation can be tested end to end:

```python
panel = channel.last_message
await alice.react(panel, "🎮")
assert any(role.name == "Gamer" for role in alice.member.roles)
```

This assumes the bot has a listener that assigns the role after seeing the reaction.

## Threads

Threads behave like channels for messaging. The bot can create threads through Pycord's thread APIs; actor code can send inside existing threads. The [parity matrix](../parity-matrix.md) lists thread support, including standalone threads, threads from messages, public, private, announcement, and forum threads.

```python
for thread in channel.threads:
    ...

await alice.send(thread, "inside the thread")
assert thread.last_message.content == "inside the thread"
```

`channel.threads` holds the thread handles under a parent, and `thread.is_thread` is true. A send inside a thread checks `send_messages_in_threads`, not `send_messages`. An unlocked archived thread validates the payload and then unarchives itself on a send; a locked thread also needs `manage_threads`.

For thread permissions and archived-thread rules, see [Bot REST behavior](permissions.md#bot-rest-behavior).

`channel.threads` is a read-only property on a `ChannelHandle`: it lists thread handles that already exist under that parent. MockCord does not have a builder that creates a thread. Create threads through Pycord at runtime (`TextChannel.create_thread`, `ForumChannel.create_thread`, or `Message.create_thread`), then find the corresponding handle:

```python
sdk_channel = env.bot.get_channel(channel.id)
thread = await sdk_channel.create_thread(
    name="discussion",
    type=discord.ChannelType.public_thread,
)

thread_handle = next(handle for handle in channel.threads if handle.id == thread.id)
await alice.send(thread_handle, "inside the thread")
assert thread_handle.last_message.content == "inside the thread"
```

The handle is a live view of the same backend thread, so it reflects later messages and participant changes.

## Direct messages

A simulated user and the bot can exchange direct messages in either direction. When the user sends the DM, `on_message` sees `message.guild is None`:

```python
await alice.send_dm("hello bot")
reply = alice.user.dm_channel.history()
assert reply[-1].content.startswith("Hi")
```

In this example `alice` is a `MemberActor`. Calling `alice.send_dm(...)` simply delegates to `alice.user.send_dm(...)`. The guild-scoped methods on `alice` do not address DMs. Use the `UserHandle` (`alice.user`) for DM messages, commands, components, and modals, and keep `alice` for anything in the guild.

```python
# DM through the user handle
await alice.user.send_dm("hello bot")

# Guild operations use the member actor
await alice.send(channel, "hello guild")
```

`alice.user.dm_channel` is the user's DM channel with the bot. `.history()` returns the conversation as real `discord.Message` objects.

A `UserHandle` can invoke global slash commands and autocomplete in that DM when their contexts allow `BOT_DM`. These interactions have `context == 1`, and the callback receives `interaction.guild is None`. Use `user.available_commands()` to list visible slash invocations there. See [Bot-DM commands](testing-slash-commands.md#bot-dm-commands).

In the user's bot DM, `UserHandle` supports editing and deleting their own messages, desired reaction state, and poll votes:

```python
dm_message = await alice.send_dm("hello bot")
await alice.user.edit(dm_message, "edited in the DM")
await alice.user.set_reaction(dm_message, "👍", reacted=True)
await alice.user.set_poll_votes(poll_message, answers=[1])
```

`UserHandle` message actions are restricted to that user's DM channel. Calls that pass a DM channel to guild-scoped `MemberActor` methods raise `SetupError` with a message pointing to `member.user` or `member.send_dm(...)`.

Opening a DM channel always succeeds. A bot sending a DM to another bot account fails on send with `403 50007`, catchable as `discord.Forbidden`. Sending to a regular user is supported. DM messages never appear in guild channel history or pins.

## Next

- [Messages and prefix commands](messages.md)
- [Permissions](permissions.md)
- [Parity matrix](../parity-matrix.md)
