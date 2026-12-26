---
title: "Permissions"
description: "MockCord applies Discord's permission algorithm to the bot and simulated users, including overwrites, hierarchy, timeouts, hidden channels, and command visibility."
---

# Permissions

Permission bugs are central to MockCord's purpose. The backend implements Discord's documented permission algorithm and applies it server-side to both the bot and simulated users, with Discord error codes. A missing overwrite or a hierarchy mistake fails the test instead of shipping.

## The algorithm

Discord's documented algorithm is evaluated in this order:

1. **Base bits** are the union of all roles the member holds. A guild owner or any holder of an `administrator` role gets every bit here and skips the remaining steps.
2. **Channel overwrites** apply to members without that bypass: `@everyone` first, then all role overwrites combined, then the overwrite for this member alone. Owners and administrators therefore bypass channel overwrites entirely, and timeout masking does not reduce their bits.
3. **Timeout masking** comes last, reducing a timed-out member to viewing channels and reading history.

## Setting up permissions

Use `discord.Permissions` for roles and `discord.PermissionOverwrite` for channel restrictions, exactly as production code would:

```python
import discord

mods = guild.create_role("Mods", permissions=discord.Permissions(ban_members=True))
mod = guild.add_member(mockcord_env.create_user("mod"), roles=[mods])

locked = guild.create_text_channel(
    "locked",
    overwrites={guild.default_role: discord.PermissionOverwrite(send_messages=False)},
)
```

Overwrite targets can be `RoleHandle`, `MemberActor`, or `UserHandle` objects, or native `discord.Role`, `discord.Member`, `discord.User`, and `discord.ClientUser` objects from the same environment's SDK state. Roles and members must belong to the target guild. Foreign SDK state and cross-guild targets are rejected before channel creation.

By default the bot gets a managed integration role with broad permissions but not `administrator`, like a typical bot invite, so channel overwrites apply to it. Each guild also gets a synthetic owner who is not the bot, because owners bypass checks and most tests do not want the bot to. Owners and holders of `administrator` bypass channel overwrites, so a test that depends on an overwrite restricting a member must not give that member either one.

## What is enforced

- **The bot acting without permission** gets `discord.Forbidden` with code `50013`; an unhandled error of that kind is collected in `env.errors`.
- **A simulated user attempting the same** gets `SetupError`, which marks a problem in the test's arrangement rather than a bot defect.
- **Role hierarchy**: a bot cannot kick, ban, or time out a member whose highest role sits at or above its own, and cannot assign or edit roles above its own or grant a permission it does not itself hold. Those attempts return `50013`. The `@everyone` role cannot be deleted.
- **Another user's message** cannot be edited; the attempt returns `50005`.
- **Timeouts** leave only viewing channels and reading history.
- **Bot reactions**: adding a new emoji needs `add_reactions`; joining an existing reaction or removing the bot's own does not. Bot REST reaction calls do not check Read Message History, while simulated users retain their own history checks.
- **Pins**: both bots and simulated users need `pin_messages` to pin or unpin; `manage_messages` alone does not help.

**Partial example.** It assumes your bot's `/ban` command catches a hierarchy refusal and replies with text containing `can't ban`, and that the bot member's highest role is below Admins. The [Quickstart](../quickstart.md) bot is different: it lets a refused ban escape as a captured error instead of replying with that text.

```python
async def test_cannot_ban_higher_role(mockcord_env):
    guild = mockcord_env.create_guild()
    channel = guild.create_text_channel("mod")
    admins = guild.create_role("Admins")
    boss = guild.add_member(mockcord_env.create_user("boss"), roles=[admins])
    mods = guild.create_role("Mods", permissions=discord.Permissions(ban_members=True))
    mod = guild.add_member(mockcord_env.create_user("mod"), roles=[mods])

    # The bot has lower hierarchy than boss, so the ban request is refused.
    result = await mod.slash(channel, "ban", user=boss)

    assert "can't ban" in result.response.content.lower()
    assert guild.get_ban(boss) is None
```

## Bot-visible channels

The bot's cache follows Discord's channel-obfuscation contract. Channels the bot cannot view have the name `___hidden___`, the obfuscated flag, neutral sensitive fields, and a synthetic `@everyone` overwrite denying `view_channel`. Guild channel listings omit those channels, and fetching one directly is denied.

Role and overwrite changes update this projection, including threads under a hidden parent. Categories remain visible when a child is visible. A connected voice channel remains visible to the bot.

Builders, actors, and backend state retain authoritative data. Read a hidden channel's fixture name and topic from its `ChannelHandle`, not from the bot cache. Interaction wire payloads remain unobfuscated, but Pycord may resolve `Interaction.channel` from its existing cache; the wire obfuscation flag is not exposed on every channel class.

Visible voice occupants are projected per connection at event admission. Moving into a hidden channel, or losing visibility while stationary, clears the SDK voice cache using a departure built only from the last authorized snapshot. Hidden-to-hidden movement discloses nothing; revealing a channel restores current authorized occupants. Canonical backend voice state is unchanged.

## Bot REST behavior

- Embedding, uploading, and polling in an ordinary message check `embed_links`, `attach_files`, and `send_polls` respectively. A reply also needs history permission and fails with `160002` without it. Fetching a message, pinning, and crossposting consult history too, but listing pins without history merely returns an empty list.
- Text sent to a voice or stage channel requires `connect`; without it the failure is `50001`. Pinning in those channels fails with `50019` even when `pin_messages` is present.
- Once a thread is archived, editing, deleting, bulk deleting, reacting, or pinning all return `50083`. A send to an unlocked archived thread validates the payload first and then unarchives it. Sending to a locked thread needs `manage_threads`; unarchiving a locked thread without that permission fails with `160005`.
- A thread's creator may rename, archive, or lock it; anyone else doing those actions needs `manage_threads`. Editing and unarchiving also require `send_messages_in_threads`, but **deletion always needs `manage_threads`, even for the creator**.
- Pinning or unpinning a forum thread needs `manage_threads` even for the creator. Edits, fetches, gateway events, and both active and archived listings expose the pinned flag. A non-forum thread cannot be pinned, and unsupported flag bits are refused before any change while unrelated bits remain intact.
- NSFW channels have no model here. Creating or editing a channel, or creating a thread, refuses an attempt to enable NSFW; leaving the field out or passing `False` has no effect.
- `AllowedMentions` determines the returned mention arrays. A missing TTS permission, a ping to an unmentionable role, an ephemeral flag on an ordinary send, and a known external custom emoji without the matching permission all produce a successful request with part of its effect removed; `env.degradations` records each case.

## Application command visibility

Before dispatching a slash command, autocomplete request, or context menu, MockCord checks whether the user could see the command in that guild and channel. This is separate from callback checks such as `@commands.has_permissions(...)`. Hidden commands raise `SetupError` instead of producing an interaction. See [Command visibility](testing-slash-commands.md#command-visibility) for scope, contexts, overrides, and reason codes.

## Client-side checks

Because Pycord parses the cached objects normally, client-side helpers receive genuine values:

```python
@commands.has_permissions(ban_members=True)
...

interaction.permissions.ban_members
member.guild_permissions.manage_messages
```

For a handler guarded by `@commands.has_permissions(...)`, the check sees genuine cached permissions; if it permits the call, backend enforcement still has to agree.

**Complete runnable denial.** The [notes-bot project's role-denial test](example-scenarios.md#test-moderator-role-is-required-for-moderator-note) guards a slash command with `@commands.has_role("Moderator")`. It checks the denial response, asserts the captured `MissingRole`, acknowledges it, and confirms that granting the role lets the command run.

## Permission diagnostics

Use `env.explain_permissions(actor, channel)` to explain effective bits without performing a failed operation:

```python
trace = mockcord_env.explain_permissions(mockcord_env.bot.user, channel)
effective = discord.Permissions(trace["effective"])
for step in trace["steps"]:
    print(step["source"], step["before"], step["after"])
```

The trace covers base roles, owner and Administrator bypasses, `@everyone`, aggregated role and member overwrites, and active timeout masking. Threads use their parent's overwrites. It explains permission bits, not every REST policy: thread state, channel access, and role hierarchy can independently refuse an action.

Bot permission refusals add `DENIAL` entries to the transcript and structured `denial` detail to the failing HTTP request record. Discord exception text and error JSON remain unchanged.

```python
observed = mockcord_env.observed_permissions()
print([name for name, used in observed if used])
```

Observed flags include refused checks and nonthrowing checks for requested send effects. They describe only paths this environment exercised, not the minimum permissions your entire bot needs. See [Permission diagnostics](diagnostics.md#permission-diagnostics) and the [suite sweep](diagnostics.md#suite-reports-and-failure-sweeps).

## Next

- [Slash commands and interactions](interactions.md)
- [Command visibility](testing-slash-commands.md#command-visibility)
- [Error diagnostics](diagnostics.md)
- [Recipes](../cookbook.md)
