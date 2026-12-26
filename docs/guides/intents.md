---
title: "Intents"
description: "MockCord simulates server-side gateway intents: event gating, message-content censoring, member chunking, presence fixtures, and privileged-intent approval."
---

# Intents

Gateway intents have two halves. Pycord implements the client half, including cache policy and flag validation, and that half runs because the real bot runs. MockCord implements the server half:

- An event whose intent the bot did not declare never reaches it.
- Gateway message content is withheld unless the bot declares the privileged `message_content` intent.
- In the cases where Discord would send just the bot's own member in `GUILD_CREATE`, MockCord sends that member alone; remaining members arrive through chunking.

This exposes a common intent bug: a prefix-command bot built with `Intents.default()` can pass a local test only if the test also omits `message_content`.

```python
bot = commands.Bot(command_prefix="!", intents=discord.Intents.default())

@bot.command()
async def ping(ctx):
    await ctx.send("Pong!")


async with mockcord.run(bot) as env:
    guild = env.create_guild()
    channel = guild.create_text_channel("general")
    alice = guild.add_member(env.create_user("alice"))
    await alice.send(channel, "!ping")

    # Fails: without message_content, the bot receives content="".
    assert channel.last_message.content == "Pong!"
```

The transcript records both the event and the censoring:

```text
GATEWAY  MESSAGE_CREATE  author=alice content='!ping'
CENSORED MESSAGE_CREATE  'content hidden: requires the message_content intent'
```

## Event delivery

Each gateway event is selected by the intent Discord assigns to it. The event's own guild-channel or DM destination decides which of a paired intent applies.

| Events | Intent |
| --- | --- |
| `GUILD_*`, `CHANNEL_*`, `THREAD_*`, role events | `guilds` |
| `GUILD_MEMBER_ADD/UPDATE/REMOVE` | `members` (privileged) |
| `MESSAGE_CREATE/UPDATE/DELETE` | `guild_messages` / `dm_messages` |
| `MESSAGE_REACTION_*` | `guild_reactions` / `dm_reactions` |
| `TYPING_START` | `guild_typing` / `dm_typing` |
| `PRESENCE_UPDATE` | `presences` (privileged) |
| `GUILD_SCHEDULED_EVENT_*` | `guild_scheduled_events` |
| Auto-moderation events | `auto_moderation_configuration` / `auto_moderation_execution` |
| Poll vote events | `guild_polls` / `dm_polls` |
| Audit logs and bans | `moderation` |
| Expressions and soundboard | `emojis_and_stickers` |
| Integrations | `integrations` |
| Webhooks | `webhooks` |
| Invites | `invites` |
| Voice state and effects | `voice_states` |

The transcript marks a discarded event:

```text
DROPPED  GUILD_MEMBER_ADD  'requires the members intent'
```

Events that have no intent gate always arrive, including `READY`, `INTERACTION_CREATE`, and `GUILD_MEMBERS_CHUNK`.

## Message-content censoring

Gateway delivery uses the client's requested `message_content` bit. Without it:

- `content` becomes `""`;
- `embeds`, `attachments`, and `components` become empty lists;
- `poll` is omitted.

Gateway content stays readable for DMs, messages this bot authored, direct app mentions (including text in Components V2), and ping-enabled replies to ordinary messages from the bot. A reply that pings the author of an interaction response does not qualify, and neither does a reply with mentions suppressed. A role-only or `@everyone` mention does not count as a direct app mention.

REST reads follow the application's **portal approval**, not the gateway's `message_content` bit. That decision governs fetches, all history pages, pins, and responses to message-mutating calls. Each referenced message is checked in its own right, including references beneath a message the bot may read. For token-owned webhook responses, contextual root access applies only after ownership is verified; attached references do not inherit it.

| Gateway requests content | Portal approves content | Gateway | REST |
| --- | --- | --- | --- |
| No | No | Redacted | Redacted |
| No | Yes | Redacted | Readable |
| Yes | Yes | Readable | Readable |
| Yes | No | Startup rejects with `PrivilegedIntentsRequired` | No attached session |

The grid concerns ordinary guild messages with no exemption. Build the first row like this:

```python
bot = commands.Bot(command_prefix="!", intents=discord.Intents.default())
async with mockcord.run(bot, approved_intents=discord.Intents.none()) as env:
    ...
```

Messages targeted by message context menus and the source messages of component or modal interactions stay readable inside that interaction, while references to other messages are still tested separately. Choosing a message once does not open general REST access to it afterward. Slash-command options and modal input values are not message-content fields.

Authoritative content remains in backend state, actor returns, and fixture queries. To check the bot's restricted view, inspect its callbacks or the objects fetched through its SDK client. The transcript keeps authoritative event data and is **not** a privacy-redacted export.

Forward snapshots inherit their containing message's content access: redaction removes content-bearing fields while retaining snapshot metadata.

## Member chunking

`GUILD_CREATE` inlines only the bot's own member, with one exception: when the `presences` intent is enabled, a non-large guild gets the full member list inline, matching Discord's lazy-guild behavior. The exception depends on `presences`, not on `members`. MockCord serializes its fixture guilds with `large: false`, so with `presences` enabled they take this inline path.

With the `members` intent, Pycord's chunking machinery runs and MockCord answers `REQUEST_GUILD_MEMBERS`:

- 1000 members per `GUILD_MEMBERS_CHUNK`;
- nonce echoing;
- case-insensitive username and nickname prefix queries;
- `user_ids` lookups with `not_found`;
- presences when requested and permitted.

```python
await guild.chunk()                          # requires intents.members
await guild.query_members(query="ali")       # prefix-matches usernames and nicks
await guild.query_members(user_ids=[user_id])
```

`Guild.chunk()` requires `intents.members`; Pycord raises `ClientException` without it. `Guild.fetch_members()` is a REST listing iterator and also requires `intents.members` on the client. On attach, requesting the members intent must also be permitted by `approved_intents`, or startup rejects with `PrivilegedIntentsRequired`.

`Guild.query_members()` sends a gateway chunk request. Pycord does not apply the same client-side guard to `query_members()` as it does to `chunk()`, and MockCord's fake gateway currently answers that request even when the client did not declare `members`. That is a MockCord behavior, not evidence that a members-intentless production bot receives chunks.

Without the `members` intent, `GUILD_MEMBER_*` events are dropped and Pycord does not run normal chunking. `guild.get_member(...)` returns only members already in the cache: the bot, members inlined by the small-guild `GUILD_CREATE` path above, and members brought in by an explicit `query_members()` call. Enable the intent for normal chunking and member-list fetches.

## Presence and status

Presence is explicit per-guild fixture state shared by the gateway and the public guild widget:

```python
alice = guild.add_member(env.create_user("alice"))
guild.seed_presence(alice, status="idle")    # silent setup fixture
await alice.set_status(discord.Status.dnd)   # emits PRESENCE_UPDATE when outward status changes
```

`status` is `online`, `idle`, `dnd`, `offline`, or `invisible`. `None` and an unseeded member mean explicitly unknown, not offline. Fixture seeding is silent and never derives presence from a voice connection.

With the `presences` intent, `GUILD_CREATE` and requested chunks include only explicit known fixtures. Explicit `offline` entries are included; unknown entries are omitted. `invisible` is stored but projects to `offline` on the gateway. Activities and per-client platform status are not modeled, so payloads carry empty `activities` and `client_status`.

`MemberActor.set_status(...)` is guarded and validates the member and status. It emits `PRESENCE_UPDATE` only when the outward status changes. Without the `presences` intent, `PRESENCE_UPDATE` is dropped, `GUILD_CREATE` carries no presences, and chunks omit them even if requested; backend and widget state still change. Chunk presences are refreshed from live state at delivery, so a later status change is not overwritten by an older chunk, and departed members are not restored.

`Client.change_presence` (gateway Update Presence, op 3) is accepted by the fake transport and dropped. It does not change the bot's presence fixture or emit an event. Use the fixture and actor APIs for status.

The public widget is stricter than the gateway: fetching it requires every current member, including the bot and owner, to have a non-unknown fixture, or it raises `SetupError`. Gateway payloads do not require complete seeding. Presence state is isolated per guild and per simulated world.

See [Guild widget](moderation-and-guild.md#guild-widget) for the public widget output rules.

## Privileged intents and the developer portal

Discord refuses the connection with close code 4014 (`discord.PrivilegedIntentsRequired`) when a bot declares a privileged intent that is not enabled in the developer portal. The privileged intents are `members`, `presences`, and `message_content`.

The default `approved_intents=None` treats every toggle as enabled, including unrestricted REST content. An explicit `discord.Intents.none()` denies approval. Approval is resolved when the bot is attached and refreshed on restart; changing it while attached is not supported. To simulate an unapproved portal:

```python
bot = commands.Bot(command_prefix="!", intents=intents_with_members)

with pytest.raises(discord.PrivilegedIntentsRequired):
    async with mockcord.run(bot, approved_intents=discord.Intents.default()):
        ...
```

## Next

- [Guild widget and presence](moderation-and-guild.md#guild-widget)
- [Testing sharded bots](fixtures.md#testing-sharded-bots)
- [Parity matrix](../parity-matrix.md)
