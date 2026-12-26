---
title: "Test Pycord slash commands and interactions"
description: "Exercise Pycord slash commands, context menus, autocomplete, command visibility, deferred responses, and followups with MockCord."
---

# Test Pycord slash commands and interactions

MockCord delivers application commands as Discord-shaped `INTERACTION_CREATE` gateway events. Pycord still finds the command, converts options, runs checks, sends responses, and routes errors.

## Define and sync the command

```python
import discord
from discord.ext import commands


def create_bot() -> commands.Bot:
    bot = commands.Bot(command_prefix="!", intents=discord.Intents.default())

    @bot.slash_command(name="greet", description="Greet someone")
    async def greet(ctx, name: str = discord.Option(str, description="Person to greet")):
        await ctx.respond(f"Hello, {name}!", ephemeral=True)

    return bot
```

Most production bots call `await bot.sync_commands()` during startup, and MockCord answers that call through its fake HTTP layer. Until commands are synced, actors cannot invoke them; see [Strict command synchronization](#strict-command-synchronization).

## Invoke it as a guild member

```python
async def test_greet_slash_command(mockcord_env):
    guild = mockcord_env.create_guild()
    channel = guild.create_text_channel("general")
    alice = guild.add_member(mockcord_env.create_user("alice"))

    result = await alice.slash(channel, "greet", name="Ada")

    assert result.acknowledged
    assert result.ephemeral
    assert result.response.content == "Hello, Ada!"
```

The returned `InteractionResult` holds the initial response, independent followups, modal payload, acknowledgement and deferral flags. The [interactions guide](interactions.md) describes each lifecycle step.

## Context menus

A context menu is invoked against its target:

```python
result = await alice.context_menu(channel, "Report message", message)
user_result = await alice.context_menu(channel, "Report member", bob)
```

Message targets must belong to the invocation channel. User targets must still be guild members. Context-menu names may contain spaces and are matched as a whole, not as a subcommand path. The command must be synced and visible to the actor.

## Autocomplete

Autocomplete invocations return the choices the bot sent, without executing the command:

```python
choices = await alice.autocomplete(channel, "tag", "name", "py")
assert [choice["value"] for choice in choices] == ["python", "pytest"]
```

The `option` must be declared with autocomplete enabled. Filled options are validated like slash options, while the focused value is the text the user has typed.

## Command visibility

`MemberActor.slash()`, `.autocomplete()`, `.context_menu()`, and the DM command helpers reject commands a real user could not see. They raise `mockcord.SetupError` with a message such as:

```text
Command '/settings' is not visible to this user here — a real user could not run it (reason: default-member-permissions)
```

The visibility rules are:

- Commands registered to a guild work only in that guild. For global commands, `contexts` selects guild and bot-DM availability (`GUILD=0`, `BOT_DM=1`); without `contexts`, `dm_permission` decides bot DMs.
- Once scope and context permit the command, an `Administrator` passes permission checks. Everyone else must hold `use_application_commands`.
- A command-specific override outranks an application-level override. Create one with `guild.set_command_permissions(command, {target: True})`. The `@everyone` target is written as the guild ID, an All Channels target as `guild.id - 1`, and a thread inherits its parent's override.
- A command-level allow for a specific user or role overrides `default_member_permissions`; an application-level allow does not. If a role both allows and denies, the allow wins.
- The value `default_member_permissions="0"` restricts the command to administrators unless a command-level override names the user.
- For duplicate channel, user, or `@everyone` overrides that target the same thing, Discord does not specify which wins. MockCord chooses to hide the command in that ambiguous case. Duplicate role overrides follow allow-over-deny.

Visibility failures name a reason from this set: `scope`, `context`, `use-application-commands`, `channel-denied`, `override-denied`, or `default-member-permissions`.

Make the permission available, declare the contexts the command supports, or add an override:

```python
@bot.slash_command(
    name="settings",
    description="Manage guild settings",
    default_member_permissions=discord.Permissions(manage_guild=True),
    contexts={discord.InteractionContextType.guild, discord.InteractionContextType.bot_dm},
)
async def settings(ctx) -> None:
    ...


with pytest.raises(mockcord.SetupError, match="reason: default-member-permissions"):
    await alice.slash(channel, "settings")
```

`available_commands(channel)` and `available_commands()` list the visible leaf invocations for a member or user, for example `"config set"`.

## Validate options

`slash()` validates supplied options against the synced command definition and raises `OptionError`, a `SetupError` subclass. It checks:

- required, unknown, and duplicate options;
- Python value types, choices, and numeric ranges;
- string length limits in Unicode code points;
- channel option channel types;
- entity handle kinds;
- attachment file-type groups or extensions.

`.code` on `OptionError` tells which rule failed: `option-unknown`, `option-required`, `option-type`, `option-choice`, `option-range`, `option-length`, `option-integer-range`, `option-channel-type`, `option-file-type`, `option-entity`, or `command-not-leaf`. The option name sits in `.option` except for `command-not-leaf`.

Autocomplete values may be free-form even when choices are declared. During autocomplete, invalid already-filled values are dropped rather than raised, because a Discord client only submits values that passed its own validation.

**Complete runnable test.** The [notes-bot project's option-validation test](example-scenarios.md#test-missing-required-slash-option-raises-option-error) calls a command without its required option, asserts `OptionError.code == "option-required"` and `.option`, and checks that the invalid call sent no message.

Supply `(filename, bytes)` for an `ATTACHMENT` option; the callback sees a readable `discord.Attachment`:

```python
uploaded = await alice.slash(channel, "upload", file=("photo.png", b"image bytes"))
```

For `file_types`, use the `image`, `video`, or `audio` groups or an extension beginning with a dot. Only the filename extension is examined; MIME type and contents are ignored.

## Bot-DM commands

The two `UserHandle` helpers, `slash(name, **options)` and `autocomplete(name, option, value, **filled)`, work on global commands whose contexts include `BOT_DM`. They produce interactions with `context == 1` and `interaction.guild is None` in the callback:

```python
user = mockcord_env.create_user("alice")
await user.slash("help")
```

For an existing guild member, use `await member.user.slash("help")` or `await member.user.autocomplete("tag", "name", "py")`. A `MemberActor` is guild-scoped, so do not pass the user's DM channel to `member.slash(...)` or `member.autocomplete(...)`; keep those calls for its guild.

## Stable command IDs

As with Discord's bulk overwrite, a re-sync keeps a command's ID when its `(name, type)` pair has not changed, so permission overrides stored against that ID remain valid. A new name or type gives the command a new identity.

## Deferred responses and followups

```python
result = await alice.slash(channel, "report")

assert result.deferred
assert result.followups[-1].content == "Report complete"
```

The interaction lifecycle is enforced. A second response to the initial interaction raises Discord's `40060`; finishing a thinking original appears as `result.response`, not among independent followups. See [Slash commands and interactions](interactions.md#the-interaction-lifecycle) for details.

## Components and modals

```python
opened = await alice.slash(channel, "feedback")
submitted = await alice.submit_modal(
    opened,
    values={"feedback:text": "The search is slow"},
)

assert submitted.response.ephemeral
assert submitted.response.content == "Thanks for the feedback"
```

Component interactions go through the same actor methods:

```python
clicked = await alice.click(message, custom_id="confirm:delete")
selected = await alice.select(message, ["moderator"], custom_id="roles:choose")
```

When a component is disabled, the user is not allowed to use it, an interaction was already acknowledged, or a view has expired, the failure follows the modeled Discord rules. See [Components and modals](components.md).

**Complete runnable tests.** The notes-bot project's [modal test](example-scenarios.md#test-button-opens-modal-and-submit-returns-response) opens a modal from a button, submits it, and checks the response. Its [ephemeral visibility test](example-scenarios.md#test-ephemeral-response-is-visible-to-invoker-but-not-another-member) shows a reply whose visibility differs for the invoker and another member.

## Strict command synchronization

The default is to require sync. A command that the bot never sent to Discord raises `SetupError`, exposing a registration mistake that a permissive fake would hide.

If a focused test needs to bypass synchronization:

```python
async with mockcord.run(bot, strict_sync=False) as env:
    ...
```

Integration tests should keep the strict default.

## Continue

- [Slash commands and interactions](interactions.md)
- [Components and modals](components.md)
- [Test a Pycord bot with pytest](testing-pycord-bots.md)
- [Recipes](../cookbook.md)
