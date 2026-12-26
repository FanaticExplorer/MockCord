---
title: "Guild, voice and extended features"
description: "Test audit logs, polls, scheduled events, voice state, invites, soundboard, auto-moderation, onboarding, templates, integrations, widgets, and other guild surfaces."
---

# Guild, voice and extended features

This page covers guild features beyond basic channels and messages. Each is driven through real Pycord APIs and, where Discord defines permissions, the same permission engine as the rest of MockCord. The [parity matrix](../parity-matrix.md) is the authoritative list of supported routes and limits.

## Audit logs

API calls the bot makes for a privileged action add an audit-log entry and raise `on_audit_log_entry_create`. Setup performed directly through builders does not appear in the log. A reason supplied by the bot is stored with the entry:

```python
guild = env.bot.get_guild(env.guild.id)
await guild.get_member(target.id).ban(reason="spam")

entries = [entry async for entry in guild.audit_logs(action=discord.AuditLogAction.ban)]
assert entries[0].target.id == target.id
assert entries[0].reason == "spam"
```

`guild.audit_logs()` filters by `user=`, `action=`, `before`/`after`, and `limit`. For plain assertions, `env.guild.audit_log()` gives the recorded entries from oldest to newest.

## Polls

A message can carry a poll. Votes come from the actor interface:

```python
poll = discord.Poll(question="Lunch?", duration=datetime.timedelta(hours=1))
poll.add_answer(text="Pizza")
poll.add_answer(text="Sushi")
message = await env.bot.get_channel(channel.id).send(poll=poll)

await alice.vote(message, answer=1)
await alice.remove_vote(message, answer=1)
```

Answers are 1-based. `vote` casts or moves the user's vote; `remove_vote` retracts it. `set_poll_votes(message, answers=[...])` sets the user's exact answers. Vote operations emit `MESSAGE_POLL_VOTE_ADD` and `MESSAGE_POLL_VOTE_REMOVE`, subject to the poll intents.

A poll closes at its deadline either because the bot calls `await message.end_poll()` or because virtual time reaches it; `env.advance_time(...)` and the poll deadline schedule both handle the transition.

## Scheduled events

```python
start = env.now() + datetime.timedelta(days=1)
event = await guild.create_scheduled_event(
    name="Community Meetup",
    start_time=start,
    end_time=start + datetime.timedelta(hours=2),
    entity_type=discord.EntityType.external,
    location="Online",
)
await alice.subscribe_event(event.id)
```

`subscribe_event` and `unsubscribe_event` fire `GUILD_SCHEDULED_EVENT_USER_ADD` and `GUILD_SCHEDULED_EVENT_USER_REMOVE`. Voice and stage events take a `channel=`; external events require a location and end time. Status transitions run on virtual-time deadlines. The builder `guild.create_scheduled_event(...)` can also seed an event directly.

## Voice and stage state

Voice is represented as connection state only: which member occupies which channel, plus mute, deafness, suppression, and request-to-speak flags. No audio path is involved.

```python
voice = env.guild.create_voice_channel("General Voice")
await alice.join_voice(voice, self_mute=True)      # VOICE_STATE_UPDATE
await guild.get_member(alice.id).edit(mute=True)   # server mute
await guild.get_member(alice.id).move_to(other)
await alice.leave_voice()
```

`actor.set_voice(self_mute=..., self_deaf=...)` updates flags while connected. `guild.voice_states()` returns current states keyed by user id. Stage members can be suppressed with `Member.edit(suppress=...)`; `guild.me.request_to_speak()` models the bot raising its hand. `VOICE_STATE_UPDATE` respects the `voice_states` intent and shard routing.

Stage instances are supported through `StageChannel.create_instance`, `fetch_instance`, `StageInstance.edit`, and `StageInstance.delete`, with the corresponding gateway events. This is state only; no voice transport or audio is simulated.

## Presence

Presence is explicit per-guild state shared by the gateway and the public widget. It is never inferred from a voice connection.

```python
await alice.set_status("dnd")                     # live action, PRESENCE_UPDATE
guild.seed_presence(alice, status="invisible")    # silent setup fixture
```

Unknown members remain unknown unless seeded. `invisible` projects to `offline` on the gateway. The `presences` intent gates gateway presence payloads, chunks, and updates. The public widget additionally requires every current member to be seeded with a non-unknown status. Activities and client-platform status are not modeled. `Client.change_presence` and gateway Update Presence (op 3) are accepted and dropped. See [Presence and status](intents.md#presence-and-status) for the full rules.

## Invites

Invites support create, list, fetch, delete, and gateway events:

```python
invite = await env.bot.get_channel(channel.id).create_invite(max_uses=5)
```

Targeted invites accept a `target_users_file` CSV on create, or `Invite.edit_target_users(...)` to replace the list. `Invite.target_users.read()` returns standardized `user_id` CSV bytes, and `Invite.fetch_target_users_job_status()` reports the job:

```python
invite = await channel.create_invite(
    target_users_file=discord.File(io.BytesIO(f"{alice.id}\n".encode()), filename="targets.csv")
)
allowed = await (await env.bot.fetch_invite(invite.code)).target_users.as_user_ids()
status = await invite.fetch_target_users_job_status()
```

Target-user reads require being the inviter or having `MANAGE_GUILD` or `VIEW_AUDIT_LOG`. Updates require being the inviter or having `MANAGE_GUILD`. Targeted creation also requires `MANAGE_GUILD`.

Jobs complete synchronously inside the create or update request: status `COMPLETED`, `processed_users == total_users`, and equal `created_at`/`completed_at`. Real Discord processes the CSV asynchronously; intermediate `PROCESSING`/`FAILED` states, timing, and error codes `40114` and `40115` are not live-verified and are not produced by normal MockCord mutations. `target_user_ids`, `role_ids`, and `target_type` remain unsupported and fail loudly.

A guild vanity URL can be seeded with `guild.set_vanity_url(code)`, which creates a real invite behind the code so `Guild.vanity_invite()` resolves.

## Emojis and stickers

Guild expression CRUD and update events work:

```python
emoji = await guild.create_custom_emoji(name="party", image=png_bytes)
sticker = env.guild.create_sticker("wave", tags="wave")
```

`guild.create_emoji(name, animated=False)` and `guild.create_sticker(...)` arrange fixture expressions. Application-owned emojis use Pycord's `Client.create_application_emoji`, `fetch_application_emoji`, and `fetch_application_emojis`, with the matching routes and events.

Standard sticker packs start empty. Arrange one with:

```python
env.create_sticker_pack(
    "Fixture Pack",
    description="A local fixture pack",
    id=900001,
    sku_id=900002,
    cover_sticker_id=910001,
    banner_asset_id=900003,
    stickers=[{...}],
)
```

Pycord 2.8.1 reads `cover_sticker_id`, `banner_asset_id`, and standard-sticker `sort_value` unconditionally when parsing packs. Although Discord documents some of these as optional, fixtures must provide them for SDK round trips. `bot.fetch_premium_sticker_packs()` and `Guild.fetch_stickers()` then read the fixture.

## Soundboard

Soundboard sounds are fixture-backed. No default sounds exist unless seeded.

```python
env.create_default_sound("Airhorn", id=1)
sound = await guild.create_sound("boop", mp3_bytes, volume=0.5, emoji="🦆")
sounds = await guild.fetch_sounds()
```

Default and guild sound CRUD, `send-soundboard-sound`, permissions, gateway events, and audit actions 130–132 are supported. Audio is validated offline:

- MP3 and Ogg/Opus/Vorbis are parsed for duration, size, and format.
- The documented 512 KiB and 5.2-second limits are enforced.
- Stage-channel sends are rejected.
- Unsupported input includes free-format MP3, leading APE tags, trailing ID3v2 without a footer, and full Vorbis setup-header validation beyond the signature. Server-side duration interpretation has not been live-calibrated.

The gateway's Request Soundboard Sounds (op 31) returns `SOUNDBOARD_SOUNDS`. `env.create_default_sound(...)` and `guild.create_sound(...)` use the same fixture validation atomically; a rejected fixture leaves no partial state.

## Auto-moderation

Keyword and mention-spam rules are supported. Rules are evaluated on message send.

```python
await guild.create_automod_rule(
    name="No bad words",
    event_type=discord.AutoModRuleEventType.message_send,
    trigger=discord.AutoModTrigger(
        type=discord.AutoModRuleTriggerType.keyword,
        keyword_filter=["badword"],
    ),
    actions=[discord.AutoModRuleAction(custom_message="blocked")],
    enabled=True,
)

await alice.send(channel, "contains a badword")
assert channel.history() == []
```

Keywords follow Discord's wildcard rules. A bare `badword` matches only as a whole word; `*badword*` matches anywhere as a substring; `badword*` and `*badword` match as a prefix or suffix. Mention-spam rules use a `mention_limit`. Exempt roles and channels are honored. Rules in a guild without auto-moderation configured have no effect. Block actions drop the message and emit `AUTO_MODERATION_ACTION_EXECUTION`; alert actions emit the execution event without blocking.

## Bulk message deletion and reaction clearing

Passing 2 to 100 messages to `TextChannel.purge()` or `delete_messages()` emits one `MESSAGE_DELETE_BULK` event and adds a single bulk-delete audit entry:

```python
await channel.delete_messages(recent_messages)
```

Reaction clearing uses the normal message methods:

```python
await message.clear_reactions()
await message.clear_reaction("👍")
```

## Guilds and channels at runtime

Guilds and channels can also be created or edited by the bot while the test runs. Such calls share the backend with fixtures, so they feed `CHANNEL_CREATE` and `GUILD_UPDATE` back into Pycord's cache:

```python
guild = env.bot.get_guild(env.guild.id)
await guild.create_text_channel("runtime")
await guild.edit(name="Renamed")
members = [member async for member in guild.fetch_members(limit=None)]
```

`Guild.fetch_members()` uses Pycord's REST member-listing iterator, not gateway chunking. Pycord requires `intents.members` on the bot and raises `ClientException` without it. On attach, the simulated portal must also approve the members intent (`approved_intents`); the default approves all privileged intents. See [Member chunking](intents.md#member-chunking) for gateway chunking and the separate `query_members()` behavior.

Use builders for channels that should exist before the bot starts:

```python
env.guild.create_voice_channel("General Voice", user_limit=10)
env.guild.create_stage_channel("Town Hall")
env.guild.create_category("Community")
env.guild.create_forum_channel("help")
```

`Guild.leave`, `Client.fetch_guilds`, `Client.create_guild`, bot username edits, role reordering, and the bot's own nickname are supported. See the [parity matrix](../parity-matrix.md#implemented-routes).

## Forum posts

Threads created in a forum always have a starter message:

```python
forum = env.bot.get_channel(help_forum.id)
await forum.edit(available_tags=[discord.ForumTag(name="bug")])
thread, message = await forum.create_thread(name="It crashes", content="stack trace...")
```

`ForumChannel.create_thread` supports starter messages and `applied_tags`. Forum thread pinning requires `manage_threads`, including for the creator. See [Forum post atomicity](messages.md#forum-post-atomicity) for failure behavior.

## Webhooks

Webhook support covers creation, execution, lookup, editing, deletion by ID or token, and listing by guild:

```python
hook = await channel.create_webhook(name="Announcer")
await hook.edit(name="News")
await hook.delete()
hooks = await guild.webhooks()
```

The builder `env.guild.create_webhook(channel, "CI")` creates a fixture hook. Its `WebhookHandle.send(...)` posts a message as the webhook with `message.webhook_id` set, `author.bot` true, optional per-message `username` and `avatar_url` overrides, embeds, and attachments:

```python
hook = env.guild.create_webhook(channel, "CI")
message = await hook.send(embed=discord.Embed(title="Build passed"), username="CI Bot")
assert message.webhook_id == hook.id and message.author.bot
```

Webhook ownership is explicit: pass `integration=` to `create_webhook` or use `guild.link_webhook(webhook, integration)`. Ownership is never inferred from creator or application IDs. See [Guild integrations](#guild-integrations).

## Bot, system, and webhook message sources

A user created with `bot=True` stands for a bot or application. Its posts set `author.bot` and leave `webhook_id` unset:

```python
app = env.guild.add_member(env.create_user("ReactionRoles", bot=True))
message = await app.send(channel, "pick a role")
assert message.author.bot and message.webhook_id is None
```

`create_user` supports `system=True` for official Discord accounts, `global_name` for display names, `discriminator` for legacy tags, `public_flags` for badges, and `avatar`:

```python
verified = env.create_user(
    "GoodBot",
    bot=True,
    public_flags=discord.PublicUserFlags(verified_bot=True),
)
```

A webhook message has `author.bot` true and `message.webhook_id` set. This lets a moderation test distinguish humans, bot accounts, and webhook posts:

```python
human = await member.send(channel, "spam")
bot_message = await app.send(channel, "ok")
hook_message = await hook.send("ok")

assert human.author.bot is False
assert bot_message.author.bot is True and bot_message.webhook_id is None
assert hook_message.author.bot is True and hook_message.webhook_id == hook.id
```

`GuildHandle.create_system_message` seeds typed service messages for setup, as described in [Messages](messages.md#service-messages-and-empty-channels).

## Guild settings

The guild settings read from `discord.Guild` can be seeded at creation:

```python
guild = env.create_guild(
    "My Server",
    owner=env.create_user("Boss"),
    description="a community",
    verification_level=discord.VerificationLevel.high,
    notifications=discord.NotificationLevel.only_mentions,
    content_filter=discord.ContentFilter.all_members,
    preferred_locale="en-GB",
    afk_timeout=900,
)
```

Owners bypass permission checks. By default the test creates a synthetic owner who is not the bot. Passing `owner=` makes a specific user the owner.

## Guild incident actions

`Guild.modify_incident_actions()` (`PUT /guilds/{guild_id}/incident-actions`) stores nullable `invites_disabled_until` and `dms_disabled_until` timestamps per guild:

```python
await guild.modify_incident_actions(
    invites_disabled_until=env.now() + datetime.timedelta(hours=2),
    reason="raid response",
)
await guild.modify_incident_actions(invites_disabled_until=None)
```

Omitted fields are preserved, `None` clears an action, and timestamps must be timezone-aware ISO 8601 values no more than 24 hours in the future. The route requires `MANAGE_GUILD`, emits `GUILD_UPDATE`, and records a `GUILD_UPDATE` audit entry with the supplied reason and changed fields. The audit action and event choice are inferred from the guild-settings convention because Discord's incident-actions reference does not name a dedicated audit action.

`dm_spam_detected_at` and `raid_detected_at` remain unset: no simulation route or clock deadline produces them.

## Application settings and role connection metadata

`Application.edit()` (`PATCH /applications/@me`) updates the current application's metadata and returns the full application object. `Client.application_info()` (`GET /oauth2/applications/@me`) reads the same state.

Partial updates preserve omitted fields. Modeled fields are:

- `description`, tags, and application URLs;
- `install_params`;
- per-context `integration_types_config`;
- event-webhook URL, status, and types;
- the three limited intent flags.

`integration_types_config` updates merge individual contexts; a context set to `None` clears only that context. `icon` and `cover_image` image data are not modeled. Sending either raises `UnsupportedField` instead of discarding the image. Tags are limited to five entries of 20 characters. Event-webhook status accepts 1 (disabled) or 2 (enabled), and only documented limited intent flags may be updated.

Pycord's `terms_of_service_url` and `privacy_policy_url` edit fields are accepted and persisted even though the current PATCH parameter table omits them. No application gateway event or audit entry is emitted because the official references document neither.

Application role connection metadata records are also supported through Pycord's `fetch_role_connection_metadata_records()` and `update_application_role_connection_metadata_records(...)`. The stored list starts empty, is replaced atomically, accepts at most five records, and is isolated per world. A mismatched application ID returns Discord error `10002`.

## Guild integrations

Integrations are explicit fixture data, never derived from bot installation, webhooks, or OAuth/provider linking. A guild starts with no integrations:

```python
discord_integration = env.guild.seed_integration(
    "Helper",
    type="discord",
    account_id="acct-1",
    account_name="helper",
    application_id=900000000000000002,
    application_name="Helper App",
)
twitch = env.guild.seed_integration(
    "Twitch",
    type="twitch",
    account_id="1234567",
    account_name="streamer",
    syncing=False,
    enable_emoticons=True,
    expire_behavior=0,
    expire_grace_period=7,
    synced_at="2026-01-01T00:00:00+00:00",
    subscriber_count=3,
    revoked=False,
)

listed = await env.bot.get_guild(env.guild.id).integrations()
await listed[0].delete(reason="no longer needed")
```

`Guild.integrations()` (`GET /guilds/{guild_id}/integrations`) returns at most 50 results in fixture insertion order and requires `MANAGE_GUILD`. `Integration.delete()` (`DELETE /guilds/{guild_id}/integrations/{integration_id}`) also requires `MANAGE_GUILD`. Unknown or cross-guild integration IDs return `10005`; deleting a `guild_subscription` integration returns `50163`.

Deletion follows Discord's uninstall cascade:

- Webhooks explicitly linked to the integration are deleted and their tokens invalidated.
- A `discord` integration's explicit `application_bot` member is removed from that guild when present.
- If the associated bot is the simulator's own bot under test, only its member entry in that guild is removed.
- Unrelated webhooks, memberships in other guilds, and the global user are preserved.
- Subscriber and managed roles and unrelated resources are preserved because Discord documents no role cascade.
- Removing an associated webhook emits the channel's `WEBHOOKS_UPDATE`; removing a bot member emits `GUILD_MEMBER_REMOVE`.
- The documented `INTEGRATION_DELETE` audit entry is recorded with the supplied reason and a partial integration snapshot.

The docs list both `INTEGRATION_DELETE` and `GUILD_INTEGRATIONS_UPDATE`. MockCord emits `INTEGRATION_DELETE` then `GUILD_INTEGRATIONS_UPDATE` as simulator policy, not a live-verified order.

Fixture types `discord`, `twitch`, `youtube`, and `guild_subscription` serialize for Pycord parsing. A `discord` fixture requires `application_id` and `application_name`; stream fixtures require the fields Pycord parses. Legacy create, edit, and sync integration endpoints remain unimplemented. See the [Pycord route inventory](pycord-route-inventory.md).

## Guild templates

A guild can have one template, a frozen snapshot of its roles, channels, and settings:

```python
sdk_guild = env.bot.get_guild(env.guild.id)
created = await sdk_guild.create_template(name="Base", description="First snapshot")

assert created.code
assert created.is_dirty is False
listed = await sdk_guild.templates()
fetched = await env.bot.fetch_template(created.code)
```

`Guild.templates()`, `Guild.create_template()`, `Template.edit()`, `Template.sync()`, and `Template.delete()` are supported with `MANAGE_GUILD` except for public code fetches. Public `bot.fetch_template(code)` or a `https://discord.new/<code>` URL reads the frozen snapshot. A second create returns `30031`; unknown or cross-guild codes return `10057`. `Template.is_dirty` compares the current guild with the snapshot.

`usage_count` stays `0` because creating a guild from a template (`POST /guilds/templates/{code}`) is not implemented. Template audit-log and gateway-event behavior is undocumented, so MockCord does not fabricate those. Placeholder IDs and omitted fields follow documented snapshot policy in tests.

## Guild onboarding

Guild onboarding supports GET and PUT state with prompts, options, channels, roles, and emojis:

```python
onboarding = await sdk_guild.onboarding()
await onboarding.edit(enabled=True, ...)
```

Writes require `MANAGE_GUILD` and `MANAGE_ROLES`, plus the documented enablement constraints. Writes record an `ONBOARDING_UPDATE` audit entry with the reason and changes. Legacy `emoji` and flattened emoji fields are accepted. Duplicate client-generated option IDs are preserved, while repeated prompt IDs are reassigned.

Gateway events and prompt-specific audit behavior are undocumented, so only the onboarding update audit entry is emitted. Initial onboarding state is empty and disabled.

## Guild widget

Widget settings use `Guild.edit_widget(enabled=..., channel=...)` (`PATCH /guilds/{guild_id}/widget`). Settings GET/PATCH require `MANAGE_GUILD`. A disabled public fetch returns `403/50004`; an unknown guild returns `404/10004`. The public widget is read with `Guild.widget()`, `Client.fetch_widget(guild_id)`, or `GET /guilds/{guild_id}/widget.json`.

The public widget requires explicit presence fixtures for every current member, including the bot and owner. Otherwise it raises `SetupError` instead of inventing online or offline states. `channels` are the voice and stage channels visible to `@everyone`, not the bot's view, in guild channel order. A member's voice fields are emitted only when its voice channel is listed. Online counts `online`, `idle`, and `dnd`; `offline` and `invisible` are excluded. `members` is capped at 100, sorted by ascending real user id, while `presence_count` is uncapped. Member IDs, discriminators, and avatars are anonymized in widget output; usernames and `bot` come from the real member. Activities, `game`, and `avatar_url` are not modeled.

A widget channel produces a persistent instant invite on first fetch, reuses it, and regenerates it after deletion or a channel change. The invite is non-expiring (`max_age` and `max_uses` 0) and attributed to the guild owner as simulator policy. A deleted widget channel yields `null`.

Presence fixtures are shared with the gateway, but the widget's completeness requirement applies only to the widget. See [Presence](intents.md#presence-and-status).
