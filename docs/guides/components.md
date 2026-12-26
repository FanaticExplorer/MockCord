---
title: "Components and modals"
description: "Test Pycord buttons, selects, modals, Components V2 layouts, view timeouts, and persistent views with MockCord."
---

# Components and modals

Buttons, select menus, and modals go through Pycord's real `View` and modal dispatch. MockCord lets a user perform only actions the client allows: you cannot click a missing or disabled button, choose an invalid option, or interact with a message you cannot see. Attempting one raises `SetupError` against the test setup.

## Components V2 layouts

`discord.ui.DesignerView`, Pycord's Components V2 authoring surface, is supported on send, edit, interaction responses, and incoming webhooks. V2 layouts are validated as Discord would validate them:

- at most 40 components;
- legal nesting;
- unique `custom_id` values of 1 to 100 characters;
- stable positive component IDs;
- a Components V2 message must set the `components_v2` flag, and cannot also carry content, embeds, polls, or stickers.

Component text displays contribute to message mentions. Media gallery and file components preserve arbitrary remote URLs without fetching them. `attachment://filename` references resolve against files uploaded in the same request. The offline CDN supplies deterministic URL, size, and content-type metadata but does not inspect remote media dimensions or contents.

Buttons and selects nested in a layout still reach their real Pycord callbacks. To assert on a layout without confusing TextDisplay text with legacy message content, pass `component_text=` or `component_custom_id=` to `assert_message`, `assert_sent`, or `assert_responded`.

```python
mockcord.assert_responded(
    result,
    component_text="Choose a subscription",
    component_custom_id="subscribe:monthly",
)
```

## Clicking buttons

Supply either the visible `label` or a `custom_id` to `actor.click(message, ...)`:

```python
result = await alice.slash(channel, "purge")
prompt = result.response.message
confirm = await alice.click(prompt, label="Confirm")
assert confirm.response.content == "Purged."
```

The click runs the `View` button callback and returns an `InteractionResult`. You can assert on its response, visibility, deferral, followups, and modal state.

A click fails with `SetupError` when:

- no component matches, or more than one matches;
- the button is disabled;
- the message is ephemeral and not visible to this user;
- the component is a link or premium button rather than a callback button.

Provide exactly one button by `label` or `custom_id` when labels repeat.

## Selecting values

To choose an option from a string or entity menu, call `actor.select(message, values, *, custom_id=...)`:

```python
picked = await alice.select(message, ["green"], custom_id="color")
assert picked.response.content == "You picked green"
```

String select values must be declared options. The number of values must be within the menu's `min_values` and `max_values`, and duplicates are rejected.

For entity selects, pass the handles a user could pick:

```python
await alice.select(result.response.message, [alice, bob], custom_id="who")    # UserSelect
await alice.select(result.response.message, [helper_role], custom_id="role")  # RoleSelect
await alice.select(result.response.message, [general], custom_id="chan")      # ChannelSelect
await alice.select(result.response.message, [alice, helper_role], custom_id="both")  # Mentionable
```

Allowed values depend on the select type:

| Select | Handle kinds |
| --- | --- |
| User | `UserHandle`, `MemberActor` |
| Role | `RoleHandle` |
| Channel | `ChannelHandle` |
| Mentionable | `UserHandle`, `MemberActor`, `RoleHandle` |

MockCord builds `resolved` data so the callback receives real Pycord user, member, role, and channel objects. The wrong handle kind, a duplicate value, or a value count outside the menu limits raises `SetupError`.

### UserSelect in direct messages

In a simulated DM interaction callback, `discord.ui.UserSelect.values` resolves to `discord.User` objects from the interaction's resolved user data, preserving selected ID order. Outside simulated interaction callbacks, Pycord's behavior is unchanged.

`interaction.data["values"]` still contains selected user IDs, and `interaction.data["resolved"]["users"]` maps those IDs to raw user payload dictionaries.

## Submitting modals

A modal reply is available as `result.modal`. To submit it, pass the result and a mapping of field `custom_id`s to `actor.submit_modal(shown, values)`:

```python
shown = await alice.slash(channel, "feedback")
assert shown.modal is not None

submitted = await alice.submit_modal(shown, {"name": "Alice", "comment": "Great bot"})
assert submitted.response.content == "Thanks Alice!"
```

Submitting sends a real `MODAL_SUBMIT` interaction, which runs the modal's callback. Before that, MockCord verifies required fields, option membership, selection limits, text lengths, and file rules.

**Complete runnable example.** The [notes-bot project's button and modal test](example-scenarios.md#test-button-opens-modal-and-submit-returns-response) is one test in the complete notes-bot project. It starts with a button on a `View`, opens a modal from its callback, submits the modal, and asserts the ephemeral response. The [project setup](example-scenarios.md#run-the-project) supplies the bot factory, pytest fixture, and configuration the test needs.

Modern modal controls use the same mapping:

| Control | Value |
| --- | --- |
| `InputText`, `RadioGroup` | string |
| `StringSelect`, `CheckboxGroup` | sequence of strings |
| Entity selects | existing handles for that select type |
| `Checkbox` | boolean |
| `FileUpload` | `(filename, bytes)`, or a sequence of those for multi-file controls |

Optional controls may be omitted. For a message component that opens the modal, `interaction.message` remains available and `interaction.response.edit_message()` updates the origin message. If `submit_modal` receives values for an unknown `custom_id`, it raises a `SetupError` naming the field.

## Button confirm flow

**Partial example.** It assumes a `/purge` command that posts Confirm and Cancel buttons. The final click checks that the bot disabled Confirm after Cancel, which is a common behavior to test; adapt the assertion to your bot.

```python
import discord
import pytest
import mockcord


async def test_confirm_flow(mockcord_env):
    guild = mockcord_env.create_guild()
    channel = guild.create_text_channel("general")
    alice = guild.add_member(mockcord_env.create_user("alice"))

    started = await alice.slash(channel, "purge")
    prompt = started.response.message
    assert "Are you sure?" in prompt.content

    cancelled = await alice.click(prompt, label="Cancel")
    assert cancelled.response.content == "Cancelled."

    # If your bot disables Confirm after Cancel:
    # with pytest.raises(mockcord.SetupError):
    #     await alice.click(prompt, label="Confirm")
```

## Component timeouts

`View(timeout=...)` calls `on_timeout` at the deadline. Advance the virtual clock to trigger it:

```python
await alice.slash(channel, "offer")    # posts a View(timeout=60)
await mockcord_env.advance_time(60)
assert channel.last_message.components == []
```

This assumes the view's timeout handler disabled the buttons. A `View` sent with no dispatchable items does not register for dispatch; its expiry keeps real-time behavior.

## Persistent views across a restart

Views registered with `timeout=None` and fixed `custom_id`s are meant to survive a restart. `env.restart_bot(new_bot)` drains and detaches the current client, attaches the replacement, and replays current world state so its cache fills again:

```python
result = await alice.slash(channel, "panel")
panel = result.response.message

await env.restart_bot(create_bot())

clicked = await alice.click(panel, custom_id="panel:refresh")
assert clicked.response.content == "Refreshed"
```

Supply a newly constructed client: attaching the same instance again can repeat view registration and extension loading. Messages, channels, roles, and the virtual clock carry over.

## Direct-message component and modal flows

For interactions in a user's bot DM, use the `UserHandle`:

```python
opened = await alice.user.click(dm_message, custom_id="feedback:open")
submitted = await alice.user.submit_modal(opened, {"comment": "Great bot"})
selected = await alice.user.select(dm_menu, ["green"], custom_id="color")
```

DM callbacks see SDK interactions whose `interaction.guild` is `None`. In a guild, keep using `alice.click(...)`, `alice.select(...)`, and `alice.submit_modal(...)`. A `UserHandle` cannot operate guild messages, while a `MemberActor` cannot operate DM components; `member.send_dm(...)` sends a DM, but DM interactions go through `member.user`.

These are MockCord handle scopes, not limits on what the same person can do in Discord.

## Settlement and external input

Settlement recognizes completion waits for views and modals. If a component flow must wait on some other source, declare that dependency inside the bot task with `await env.external_wait(awaitable, reason="...")`; otherwise it times out. To keep bot code independent of MockCord, patch that one wait from the test or use `view.wait()`. See [A command waits for its own prompt](../cookbook.md#pattern-a-command-waits-for-a-view-prompt).

## Next

- [Slash commands and interactions](interactions.md)
- [Time control](time-control.md)
- [Recipes](../cookbook.md)
