---
title: "Slash commands and interactions"
description: "Test Pycord slash commands, context menus, and autocomplete with MockCord: results, the interaction lifecycle, errors, ephemeral visibility, and time control."
---

# Slash commands and interactions

MockCord drives application commands through real `INTERACTION_CREATE` gateway events. Pycord's transformers, namespaces, command tree, and response lifecycle run unmodified. This page covers invoking commands and inspecting responses. For buttons, selects, and modals, see [Components and modals](components.md). For command setup and visibility rules, see [Test Pycord slash commands](testing-slash-commands.md).

## Invoking commands

```python
result = await alice.slash(channel, "ban", user=target, reason="spam")
result = await alice.slash(channel, "config set", key="lang", value="en")   # subcommand
result = await alice.context_menu(channel, "Report", target)                # context menu
```

- **Slash commands**: a slash command is invoked with `actor.slash(channel, name, **options)`, where each command option is a keyword.
- **Subcommands and groups**: for a subcommand or group, encode the path with spaces, for example `"config role add"`; MockCord follows the tree down to the leaf.
- **Context menus**: use `actor.context_menu(channel, name, target)`; a `MemberActor` target invokes a user command and a message target invokes a message command.
- **Autocomplete**: `actor.autocomplete(channel, command, option, value, **filled)` yields the choices the bot returned.

Supplied options are checked against the command definition for names, types, choices, requiredness, ranges, lengths, channel types, file types, and entity kinds. Snowflake options have resolved member, channel, role, and user data attached, so Pycord's transformers and `interaction.namespace` behave normally.

Commands must be synced and visible to the invoking user. A tree command that was never synced raises `SetupError` unless `strict_sync=False`. A command hidden by scope, context, or permissions raises `SetupError` with a reason code. See [Command visibility](testing-slash-commands.md#command-visibility).

## Inspecting the result

Interaction verbs all produce an `InteractionResult`, exposing:

```python
result.acknowledged          # did the bot respond?
result.deferred              # is an original still loading, or was a component update deferred?
result.ephemeral             # is the response visible only to the invoker?
result.response              # ResponseMessage | None
result.response.content      # text
result.response.embeds       # list[discord.Embed]
result.response.components   # detached component payload
result.response.attachments  # uploaded files as discord.Attachment objects
result.response.flags        # discord.MessageFlags
result.response.message      # the full discord.Message
result.followups             # independent followups, excluding completion of a thinking original
result.modal                 # raw modal payload, if one was shown
result.autocomplete_choices  # choices for an autocomplete interaction
```

A typical assertion:

```python
result = await mod.slash(channel, "ban", user=target, reason="spam")
assert result.acknowledged
assert result.ephemeral
assert result.response.content == f"Banned {target.mention}: spam"
```

### Live handles, detached payloads

The result object stays connected to the environment, so reading it again shows later edits to the original response and any new followups. Every read of a mutable payload produces a detached nested copy, whether it is components, embeds, a whole message, a modal, or autocomplete choices.

Mutating a snapshot has no effect on Discord state, and later backend changes do not reach a snapshot already returned. Container shapes stay the same: a missing modal or autocomplete payload stays `None`, and no choices stays `[]`.

A modal submission reads the modal stored by the backend. Changing the detached `result.modal` copy in your test does not alter what gets submitted; use the bot's normal response and edit methods to change it.

## The interaction lifecycle

Discord's interaction rules apply at each step:

- **Initial deadline**: a reply or defer must occur within three seconds of backend time. After that, acknowledging fails with `10062` (Unknown Interaction) and the continuation token becomes invalid. Use `env.advance_time()` to reach the boundary without sleeping.
- **Thinking defers (type 5)**: `await interaction.response.defer(thinking=True)` immediately creates a fetchable original carrying `flags.loading`, the requested ephemeral visibility, and a stable message ID. A public original appears in public history; a private one only in the invoker's history.
- **Completing a thinking defer**: `edit_original_response()` is the preferred call. Discord also honors its deprecated compatibility behavior in which the first `followup.send()` finishes that original. Either path removes loading while keeping the same ID and visibility. Supplying a conflicting `ephemeral=` value cannot switch an existing public message to private or the reverse.
- **Component update defers (type 6)**: with a component update, `defer()` called without `thinking=True` leaves the clicked message in place as the original. A later followup is separate and leaves it untouched.
- **Double acknowledgement**: a second response raises Discord's `40060`. If a callback fails before acknowledging, for example because an embed exceeded the size limit, the interaction remains usable and a later retry can still respond.
- **Followups**: once the original is complete, `interaction.followup.send()` creates a separate message with its own visibility. Those messages alone are listed in `result.followups`; finishing a thinking original shows up as `result.response`.
- **`@original` operations**: fetch, edit, and delete all address the one stored message. After deletion, `result.response` is `None`, and further original reads or edits fail with `10008`. A followup cannot revive a deleted pending original. Deleting an already completed original does not block independent followups.
- **Token expiry**: continuation webhooks expire after 15 minutes of backend time; an expired token fails with `10015`, while a message that is absent or deleted fails with `10008`.

```python
async def test_defer_then_followup(mockcord_env):
    channel = mockcord_env.create_guild().create_text_channel("general")
    alice = mockcord_env.guild.add_member(mockcord_env.create_user("alice"))

    result = await alice.slash(channel, "report")

    assert not result.deferred
    assert result.response.content == "Report ready."
    assert result.followups == []
```

Pycord keeps the result of `interaction.original_response()` as a cached snapshot. To see a subsequent edit, request the message again through `interaction.followup.fetch_message(original.id)`; MockCord deliberately leaves that SDK cache alone. When a response might later contain sensitive data, make the first defer private. If visibility has to change, keep the original free of sensitive data and post a new followup with the required visibility.

## Autocomplete

```python
choices = await alice.autocomplete(channel, "tag", "name", "py")
assert [choice["value"] for choice in choices] == ["python", "pytest"]
```

The helper is `autocomplete(channel, command, option, value, **other_filled_options)`. The focused option receives the final positional `value` and must declare autocomplete. Only the autocomplete callback executes, returning the choices.

For bot DMs, use `UserHandle.autocomplete(name, option, value, **filled)`.

## Ephemeral visibility

Ephemeral responses are visible only to the invoker:

```python
visible_to_invoker = channel.history(viewer=alice)
visible_to_bystander = channel.history(viewer=bob)
```

**Complete runnable test.** The [notes-bot project's ephemeral visibility test](example-scenarios.md#test-ephemeral-response-is-visible-to-invoker-but-not-another-member) sends an ephemeral slash response and asserts that the text appears in the invoker's history but not in another member's.

Operating components on another person's ephemeral message is not something a simulated user can do; MockCord raises `SetupError` in that case, matching the client. See [Components and modals](components.md).

## Time control

Cooldowns on application commands and `View` timeouts depend on elapsed time:

```python
result = await alice.slash(channel, "offer")   # for example, sends View(timeout=180)
await mockcord_env.advance_time(180)
```

The view timeout callback runs during the advance. See [Time control](time-control.md).

## Settlement and external input

Command, prefix, slash, and component dispatch all use the same ownership rule for settlement. If a callback deliberately awaits outside input, declare that await with `env.external_wait(...)` and a specific reason. An actor call returns after all runnable work it owns has finished. Conflicting public operations and undeclared waits fail rather than being skipped. For a command waiting on its own prompt, see [A command waits for its own prompt](../cookbook.md#pattern-a-command-waits-for-a-view-prompt).

## Next

- [Components and modals](components.md)
- [Permissions](permissions.md)
- [Recipes](../cookbook.md)
- [API reference](../api.md#results)
