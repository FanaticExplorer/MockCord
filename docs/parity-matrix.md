---
title: "Parity matrix"
description: "What MockCord's virtual Discord implements today, its known fidelity limits, and the exact list of supported REST routes."
---

# Parity matrix

This table groups what the simulated Discord currently supports. Features outside it fail
**loudly**: a route without a handler raises `RouteNotImplemented`, and a request field the
simulator does not recognize raises `UnsupportedField` instead of disappearing. A green test
does not conceal one of those gaps.

The route list farther down is built from MockCord's route table and checked in CI.
Serializer payloads have conformance tests that run them through Pycord's model parsers. See the
[Pycord literal route inventory](guides/pycord-route-inventory.md) for the best-effort list of
Pycord `Route` literals that are not matched by an exact standalone handler.

| Area | Status | Notes |
| --- | --- | --- |
| Login / READY | ✅ | Real Pycord login flow, application info |
| Gateway intents | ✅ | Server-side gating, independent portal-authorized REST content projection, regular-reply exemptions, contextual interaction roots, member chunking, 4014 — see the [Intents guide](guides/intents.md). Explicit `Guild.query_members()` requests are answered by the fake gateway without an additional server-side members-intent gate when the bot's client did not declare `members`. |
| Messages (send/edit/delete/fetch/history) | ✅ | Content & embed limits enforced (`50035`); immutable edit flags are retained; `publish` (announcement crosspost) |
| Bulk delete (`purge` / `delete_messages`) | ✅ | 2–100 messages, single `MESSAGE_DELETE_BULK`, audit-logged |
| Embeds, attachments, replies, mentions | ✅ | In-memory CDN; slash `ATTACHMENT` options accept `(filename, bytes)` uploads; `attachment.read()` works |
| Pins | ✅ | Current paginated endpoints; `pin_messages`, not `manage_messages`, authorizes pin/unpin |
| Typing | ✅ | Both directions |
| Reactions | ✅ | Add/remove/list, clear-all & clear-emoji, gateway events |
| DM channels | ✅ | User→bot and bot→user for regular users; a bot-to-bot DM send is rejected with `50007`; `UserHandle.slash()` / `.autocomplete()` exercise bot-DM commands |
| Threads | ✅ | Public, private and announcement threads; create (standalone & from message), messaging within; join/leave, add/remove member, `fetch_members`, `archived_threads`, `Guild.active_threads`, `edit(archived=/locked=)` |
| Forum posts | ✅ | `ForumChannel.create_thread` (starter message + `applied_tags`); tag config via edit |
| Prefix commands (`ext.commands`) | ✅ | Converters, checks, cooldowns, error handlers |
| Permissions engine | ✅ | Overwrites, hierarchy, timeouts, owner/admin |
| Bot channel visibility | ✅ | Hidden gateway channels are obfuscated, REST guild-channel listings are filtered, and role/overwrite changes refresh visibility. Authoritative setup state and interaction wire payloads stay unredacted; unspecified neutral fields remain docs-based simulator policy. |
| App command permissions | ✅ | `AppCommand.fetch_permissions`; seed via `guild.set_command_permissions` |
| Context menus (user & message) | ✅ | |
| Autocomplete | ✅ | Focused options must be declared and have autocomplete enabled |
| Interaction lifecycle | ✅ | Three-second initial deadline (`10062`), fetchable thinking originals, stable-ID completion, first-followup visibility inheritance, distinct component-update defers, `@original` ops, `40060` double-ack, `10008` deleted messages and `10015` expired continuation tokens |
| Ephemeral semantics | ✅ | Visibility-aware history and component access |
| Buttons / selects / modals | ✅ | Real `View` dispatch; disabled/missing rejected |
| User/role/channel/mentionable selects | ✅ | Pass the handles a user could pick; resolved data built |
| Components V2 / `DesignerView` | ✅ | Legal wire-tree nesting, 40-component limit, stable IDs, V2 flag/content invariants, media attachments and webhook `with_components`; arbitrary remote media is metadata-only offline |
| SKUs & entitlements | ⚠️ | Explicit subscription/group and durable/consumable catalog; eight REST routes including seeded reporting-only SKU subscription list/get; CREATE/UPDATE/DELETE on shard zero; guild-first interaction access, consume, history/replay and restart. [Supported and unsupported summary](guides/monetization.md#supported-and-unsupported-summary) distinguishes modeled behavior, simulator policies, SDK caveats, and unverified lifecycle edges. No checkout, subscription lifecycle mutation/events, OAuth queries, or application plans/credits/trials. |
| Bot restart / persistent views | ✅ | `env.restart_bot()` hydrates current guild state and reattaches persistent views; entitlement state/schedules survive, without automatic entitlement event replay |
| Members (join/leave, kick/ban/unban, nick, roles, timeout) | ✅ | Hierarchy enforced; `fetch_members` listing; `bulk_ban`, `prune_members`/`estimate_pruned_members` (roleless = inactive); the bot's own nick (`guild.me.edit`) |
| Roles (create/edit/delete) | ✅ | `Guild.fetch_role`; reorder via `Guild.edit_role_positions` |
| Guilds (create/edit/delete) | ✅ | `Client.create_guild`, `Guild.edit`, `Guild.delete` (owner-only); `GUILD_UPDATE` audit; `Guild.leave`, `Client.fetch_guilds`, `ClientUser.edit` (bot username); `Guild.vanity_invite` (settable via `guild.set_vanity_url`) |
| Guild widget | ⚠️ | Public `GET /guilds/{guild_id}/widget.json` reads explicit per-member presence fixtures (`guild.seed_presence(member, status=...)`); every current member (including the bot and owner) needs a non-unknown fixture or the fetch raises `SetupError` instead of inventing online/offline state. Voice connection never implies online. `channels` are the voice/stage channels visible to `@everyone` (not the bot's view), in guild channel order (ordering is a simulator policy; Discord does not document it), and a member's voice fields are emitted only when its voice channel is listed. Online counts `online`/`idle`/`dnd`; `offline`/`invisible` are excluded. `members` is capped at 100 (sorted by ascending real user id) while `presence_count` is uncapped. Member `id`/`discriminator`/`avatar` are anonymized (linear IDs over the emitted list, `0000`, null); usernames and `bot` come from the real member, while activities/`game` and `avatar_url` are not modelled. A widget channel produces a persistent instant invite on first fetch (`INVITE_CREATE`), reuses it, and regenerates it after deletion or a channel change; the invite is non-expiring (`max_age`/`max_uses` 0, attributed to the guild owner as simulator policy), and a deleted widget channel yields `null`. Settings GET/PATCH require `MANAGE_GUILD`; disabled fetch returns `403/50004` (external observation, not documented) and unknown guild `404/10004`. Presence fixtures are shared with the gateway (see the Presence row); the widget additionally requires every member to be seeded, while gateway payloads do not. |
| Presence & status | ⚠️ | Explicit per-guild member fixtures (`guild.seed_presence`) shared by the public widget and gateway: `online`, `idle`, `dnd`, `offline`, `invisible`, or `None` for explicit unknown. Missing and `None` fixtures are unknown and omitted from gateway presences rather than coerced to offline; explicit offline entries are emitted; `invisible` projects to `offline` on the gateway and is excluded from widget online counts. Fixture seeding is silent. `MemberActor.set_status(status)` is a guarded live action that emits `PRESENCE_UPDATE` only when the outward status changes (`invisible` and `offline` share the outward `offline` status); `None`/invalid statuses raise `SetupError`. `GUILD_CREATE`, requested `GUILD_MEMBERS_CHUNK`, and `PRESENCE_UPDATE` respect the `presences` intent; chunks refresh live status at delivery so a stale snapshot cannot overwrite a newer status, and dropped members are not restored. Activities and client-platform statuses are not modelled: payloads carry empty `activities` and `client_status`. No presence is derived from voice connections, and state is isolated per guild/world. `Client.change_presence`/gateway Update Presence (op 3) is accepted and dropped; it does not mutate the bot's fixture or emit `PRESENCE_UPDATE`. |
| Guild incident actions | ⚠️ | `PUT /guilds/{guild_id}/incident-actions` stores per-guild nullable `invites_disabled_until` and `dms_disabled_until` values, requires `MANAGE_GUILD`, validates timezone-aware ISO8601 timestamps within the documented 24-hour future limit, preserves omitted fields, emits `GUILD_UPDATE`, and records a `GUILD_UPDATE` audit entry with the supplied reason. `dm_spam_detected_at`/`raid_detected_at` remain unset because no detection route is modelled; the audit action/change-list choice and `GUILD_UPDATE` event are inferred from the guild-settings convention, not explicitly documented for this endpoint. |
| Application settings | ⚠️ | `PATCH /applications/@me` persists the current application's editable metadata per world with partial updates and validation; `GET /oauth2/applications/@me` reflects the same state. Modeled fields include description, URLs, tags, install params, per-context integration config, event webhook settings, and the three limited intent flags. Pycord's `terms_of_service_url`/`privacy_policy_url` edit fields are accepted even though they are absent from the current PATCH parameter table. `icon` and `cover_image` are rejected loudly as unmodeled image data. No application gateway event or audit entry is documented or emitted. |
| Guild templates | ⚠️ | One template per guild (`30031` on a second create); a frozen role/channel/settings snapshot, `is_dirty` comparison, public code fetch, `MANAGE_GUILD` list/create/edit/sync/delete, and `10057` for unknown or cross-guild codes. `usage_count` stays `0` because creating a guild from a template (`POST /guilds/templates/{code}`) is not implemented. Placeholder-ID snapshot handling and omitted fields are covered by the behavior tests; audit-log and gateway-event behavior for template routes is undocumented, so none is fabricated. |
| Guild onboarding | ⚠️ | Guild-owned GET/PUT `/guilds/{guild_id}/onboarding` state with prompts, options, channels, roles and emoji; `MANAGE_GUILD` + `MANAGE_ROLES` writes, enablement constraints, `ONBOARDING_UPDATE` audit reason/changes. Legacy `emoji` and flattened emoji fields are accepted; duplicate client-generated IDs are preserved for options and repeated prompt IDs are reassigned. Gateway-event and prompt-specific audit behavior are undocumented, so only the onboarding update audit entry is emitted. |
| Guild integrations | ⚠️ | Explicitly fixture-seeded per-guild `GET /guilds/{guild_id}/integrations` (at most 50 returned, fixture insertion order; Discord does not document ordering) and `DELETE /guilds/{guild_id}/integrations/{integration_id}` with `MANAGE_GUILD`. Discord, Twitch, YouTube and guild-subscription fixtures serialize for Pycord parsing; no integration is derived from bot membership, webhooks, OAuth or provider linking. Webhook ownership is explicit (`create_webhook(..., integration=…)` or `link_webhook(...)`) with same-guild setup validation, never inferred from creator/application IDs. Delete cascades as documented: explicitly associated webhooks are removed and their tokens invalidated, and a discord integration's explicit `application_bot` member is removed from that guild when present (absent bots and the simulator's own bot are handled as member-only removals; other guilds and the global user are preserved). Subscriber/managed roles and unrelated resources are preserved because Discord documents no role cascade. Delete returns `10005` for unknown/cross-guild integrations, records `INTEGRATION_DELETE` (82) with the audit reason and a partial integration snapshot (change-list contents are not evidenced and omitted), and fires `INTEGRATION_DELETE` and `GUILD_INTEGRATIONS_UPDATE` alongside `WEBHOOKS_UPDATE` for removed hooks and `GUILD_MEMBER_REMOVE` for a kicked bot. The docs list both integration events but do not specify ordering; MockCord emits `INTEGRATION_DELETE` then `GUILD_INTEGRATIONS_UPDATE` as simulator policy, not live-verified order. `guild_subscription` deletion returns `50163` (status 403 inferred) without cascading. Legacy create/edit/sync endpoints remain unimplemented. |
| Channels (create/edit/delete, overwrites) | ✅ | Runtime create + list; text, voice, stage, category & forum kinds; reorder/move (`Channel.move`); announcement `TextChannel.follow` |
| Webhooks | ✅ | Create, execute (with per-message `username` override), fetch/edit/delete (by id or token), guild listing |
| Fault injection / HTTP request log | ✅ | `env.inject_error`, structured `env.http_requests` records for every attempt, including faulted and unknown-route requests |
| Audit logs | ✅ | Recorded for ban/kick/role/member/channel/event actions; `guild.audit_logs()`, filtering |
| Polls | ✅ | Message-level poll object; `actor.vote`, expiry (route + `advance_time`), vote events |
| Scheduled events | ✅ | CRUD + subscribe/unsubscribe; auto status transitions via `advance_time` |
| Voice state | ✅ | State only — never audio; join/leave/move/mute, request-to-speak, `VOICE_STATE_UPDATE`; `Guild.fetch_voice_state` |
| Stage instances | ✅ | `StageChannel.create_instance`/`fetch_instance`, `StageInstance.edit`/`delete`, gateway events |
| Invites | ⚠️ | Create/list/fetch/delete and gateway events; targeted invites via `target_users_file` on create plus `GET`/`PUT /invites/{code}/target-users` and `GET /invites/{code}/target-users/job-status`. Per-invite target-users state, standardized `user_id` CSV bytes responses, inviter/`MANAGE_GUILD`/`VIEW_AUDIT_LOG` authorization, atomic CSV validation with line-numbered `50035` errors, and `10124`/`10129` missing-state errors. Jobs complete synchronously inside the create/update request as a deterministic simulation (real async timing and `PROCESSING`/`FAILED` states, `40114`, and `40115` are not live-verified and are not produced by normal mutations). `target_user_ids`, `role_ids`, and `target_type` remain unsupported and fail loudly. |
| Emojis & stickers | ✅ | Guild expression CRUD, update events; application-owned emojis (`Client.create_application_emoji`, `fetch_application_emojis`) |
| Soundboard | ⚠️ | Default and guild sound CRUD plus `send-soundboard-sound`; permissions, gateway events, audit actions 130–132 and offline MP3/Ogg duration, size and format validation, enforcing the documented 512 KiB and 5.2-second limits. MP3 parsing handles ID3v2/ID3v1 tags, Xing/Info/VBRI metadata, CRC-verified LAME-compatible gapless delay/padding and trailing ID3v1/APEv2/ID3v2-with-footer tags; Ogg parsing validates pages, CRC, sequencing, codec headers and granule duration for Opus (pre-skip) and Vorbis. Free-format MP3, leading APE tags, trailing ID3v2 without a footer, and full Vorbis setup-header validation (signature only) are unsupported; server-side duration interpretation is not live-verified. Soundboard gateway events carry the documented `user` object; Request Soundboard Sounds (gateway op 31) returns `SOUNDBOARD_SOUNDS`. Stage-channel sends are rejected; default sounds are fixture-backed and empty unless seeded. |
| Auto-moderation | ✅ | Rule CRUD + keyword & mention-spam execution (block/alert) on send |
| Time control (`advance_time`) | ✅ | Shared UTC/monotonic clock, chronological resource deadlines and bot timers, SDK expiry/sleep/calendar loops in selected contexts; allocation does not advance time; one live Env per loop |
| Rate limit simulation | ❌ | Deliberate: tests stay fast; use `inject_error` for 429 paths |
| Sharding simulation | ✅ | `AutoShardedClient`/`AutoShardedBot`; full and partial shard sets, Discord guild routing, per-shard READY/chunking/presence/latency/controls; no multi-process IPC |

### Behavior evidence

`tests/fixtures/behavior/ledger.json` holds **184 distinct live scenarios**. They were
captured on **2026-11-06** by two bots in a dedicated Community server. The primary
181-row capture took roughly 13 minutes. A separate six-row run contributes populated-pin
checks and direct permission-endpoint cross-checks. Three control rows that appear in
multiple runs agree. The ledger was written independently; no code or fixture data was
copied from another project's table.

A row keeps the scenario's immutable identity, the symbolic raw request, resulting
status and Discord code, the validator's error tree, and the response or state changes
that matter. Capture date, API version, gateway capabilities, and run membership are
stored as provenance. Replay reconstructs each capture run on its own, so supplementary
recordings are never merged into another run's state. Published rows exclude real IDs,
absolute timestamps, tokens, and raw private receipts.

**Comparison boundary:** these rows record semantic behavior, not certification of the
entire wire format or client. Replay compares the request with modeled message and channel
fields and effects. Missing optional arrays and neutral defaults count as equal, overwrite
ordering is ignored, and volatile server revisions, scanner metadata, poll tallies or
expiry, and unmodeled cosmetic fields are not scored. The original durable receipts stay
private. Serializer and parser conformance checks cover their own contracts separately.
Recordings of bot behavior say nothing about simulated-human policy.

Every row must replay in CI. A new mismatch, a changed request or mismatch signature, or a
stale known gap that now passes fails the check. The deliberate gaps recorded in
`tests/fixtures/behavior/known_gaps.json` are:

- `file.text`: the live API reports `text/plain; charset=utf-8`; offline, the CDN assigns

  `text/plain` solely from the filename. The bytes, name, size, and permission checks match.

- `hidden.guild-list`: REST filtering was not yet enforced when this row was captured.

  MockCord implements the documented mandatory filtering and offers no way to disable it.
  Gateway captures with capability 32768 had already confirmed obfuscation.

- `command.store`: the live capture accepted `nsfw=true`. MockCord deliberately refuses

  NSFW command creation and rejects the same request before anything is stored. The
  recorded gap signature marks this local policy; it is not evidence of Discord parity.

In the generated Evidence column, a row is labeled as either a live observation or a
hypothesis drawn from official documentation. Its status and code come from the live
observation; the exceptions above are not parity claims.

<!-- behavior:begin (generated — do not edit by hand) -->

| Scenario | Evidence | Status/code | Single-cause control |
| --- | --- | --- | --- |
| `send.text` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `send.no-view` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `send.text` |
| `send.no-send` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50013 | `send.text` |
| `send.no-history` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `send.no-connect` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `embed.text` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `embed.no-embed` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50013 | `embed.text` |
| `embed.no-send` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50013 | `embed.text` |
| `embed.no-view` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `embed.text` |
| `file.text` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `file.no-attach` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50013 | `file.text` |
| `file.no-send` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50013 | `file.text` |
| `file.no-view` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `file.text` |
| `poll.text` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/poll) | 200/0 | `—` |
| `poll.no-polls` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/poll) | 403/50013 | `poll.text` |
| `poll.no-send` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50013 | `poll.text` |
| `reply.text` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `reply.no-history` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/160002 | `reply.text` |
| `reply.no-send` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50013 | `reply.text` |
| `reply.no-view` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `reply.text` |
| `history.text` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `history.no-history` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `history.text` |
| `history.no-view` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `history.text` |
| `fetch.text` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `fetch.no-history` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `fetch.text` |
| `fetch.no-view` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `fetch.text` |
| `pins.text` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `pins.no-history` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `pins.text` |
| `pins.no-view` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `pins.text` |
| `pin.text` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 204/0 | `—` |
| `pin.no-pin` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50013 | `pin.text` |
| `pin.no-manage` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 204/0 | `—` |
| `pin.no-history` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `pin.text` |
| `pin.no-view` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `pin.text` |
| `unpin.text` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 204/0 | `—` |
| `unpin.no-pin` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50013 | `unpin.text` |
| `crosspost.own` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `crosspost.other` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `crosspost.own-no-manage` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `crosspost.other-no-manage` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50013 | `crosspost.other` |
| `crosspost.no-send` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `crosspost.own` |
| `crosspost.no-view` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `crosspost.own` |
| `reaction.new` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 204/0 | `—` |
| `reaction.no-add` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50013 | `reaction.new` |
| `reaction.existing-no-add` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 204/0 | `—` |
| `reaction.no-history` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 204/0 | `reaction.new` |
| `reaction.no-send` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 204/0 | `—` |
| `reaction.no-view` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `reaction.new` |
| `reaction.remove-own` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 204/0 | `—` |
| `reaction.remove-own-no-add` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 204/0 | `—` |
| `thread.send` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `thread.no-parent-send` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `thread.no-thread-send` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `thread.send` |
| `thread.no-view` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `thread.send` |
| `thread.archived-send` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `thread.locked-send` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `thread.archived-send` |
| `thread.locked-manager-send` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `thread.archived-react` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 400/50083 | `thread.active-react` |
| `thread.active-react` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 204/0 | `—` |
| `thread.locked-react` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 400/50083 | `thread.active-locked-react` |
| `thread.archived-edit` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 400/50083 | `thread.active-edit` |
| `thread.active-edit` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `thread.archived-delete` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 400/50083 | `—` |
| `thread.locked-delete` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 400/50083 | `—` |
| `thread.unarchive` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `thread.locked-unarchive` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/160005 | `thread.unarchive` |
| `thread.manager-unarchive` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `thread.owner-rename` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `thread.other-rename` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `thread.manager-rename` |
| `thread.manager-rename` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `thread.owner-lock` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `thread.manager-lock` |
| `thread.manager-lock` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `thread.leave` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 204/0 | `—` |
| `thread.leave-no-view` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 204/0 | `—` |
| `thread.join` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 204/0 | `—` |
| `thread.join-no-view` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `thread.join` |
| `news-thread.send` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `news-thread.no-parent-send` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `news-thread.no-thread-send` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `news-thread.send` |
| `news-thread.archived-send` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `news-thread.locked-send` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `news-thread.archived-send` |
| `news-thread.leave-no-view` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 204/0 | `—` |
| `voice.send` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `voice.no-connect-send` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `voice.send` |
| `voice.no-view-send` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `voice.send` |
| `voice.no-send` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50013 | `voice.send` |
| `voice.pin` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 400/50019 | `—` |
| `voice.no-connect-pin` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `voice.pin` |
| `voice.no-pin` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 400/50019 | `voice.pin` |
| `voice.history` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `voice.no-connect-history` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `voice.history` |
| `stage.send` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `stage.no-connect-send` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `stage.send` |
| `stage.no-view-send` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `stage.send` |
| `stage.pin` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 400/50019 | `—` |
| `stage.no-connect-pin` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `stage.pin` |
| `stage.no-pin` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 400/50019 | `stage.pin` |
| `nickname.valid` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/guild#modify-guild-member) | 200/0 | `—` |
| `nickname.max` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/guild#modify-guild-member) | 200/0 | `—` |
| `nickname.over` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/guild#modify-guild-member) | 400/50035 | `nickname.max` |
| `nickname.clear` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/guild#modify-guild-member) | 200/0 | `—` |
| `thread.name-max` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/channel) | 200/0 | `—` |
| `thread.name-over` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/channel) | 400/50035 | `thread.name-max` |
| `thread.name-empty` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/channel) | 200/0 | `thread.name-max` |
| `topic.max` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/channel) | 200/0 | `—` |
| `topic.over` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/channel) | 400/50035 | `topic.max` |
| `topic.clear` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/channel) | 200/0 | `—` |
| `forum.topic-max` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/channel) | 200/0 | `—` |
| `forum.topic-over` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/channel) | 400/50035 | `forum.topic-max` |
| `slowmode.zero` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/channel) | 200/0 | `—` |
| `slowmode.max` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/channel) | 200/0 | `—` |
| `slowmode.over` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/channel) | 400/50035 | `slowmode.max` |
| `slowmode.negative` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/channel) | 400/50035 | `slowmode.zero` |
| `poll.duration-max` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/poll) | 200/0 | `—` |
| `poll.duration-over` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/poll) | 400/50035 | `poll.duration-max` |
| `poll.duration-zero` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/poll) | 400/50035 | `poll.text` |
| `poll.one-answer` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/poll) | 200/0 | `poll.text` |
| `timeout.short` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/guild#modify-guild-member) | 200/0 | `—` |
| `timeout.over` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/guild#modify-guild-member) | 400/50035 | `timeout.short` |
| `timeout.past` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/guild#modify-guild-member) | 200/0 | `—` |
| `timeout.admin` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/guild#modify-guild-member) | 403/50013 | `timeout.short` |
| `target.category` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/channel) | 400/50008 | `send.text` |
| `target.forum` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/channel) | 400/50008 | `send.text` |
| `message.empty` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/message) | 400/50006 | `send.text` |
| `message.empty-content` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/message) | 400/50006 | `send.text` |
| `message.sticker-unknown` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/message) | 400/50081 | `send.text` |
| `message.content-max` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/message) | 200/0 | `—` |
| `message.content-over` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/message) | 400/50035 | `message.content-max` |
| `mentions.none` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/message) | 200/0 | `—` |
| `mentions.user` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/message) | 200/0 | `—` |
| `mentions.role-blocked` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/message) | 200/0 | `—` |
| `mentions.role-allowed` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/message) | 200/0 | `—` |
| `mentions.invalid-overlap` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/message) | 400/50035 | `mentions.user` |
| `tts.allowed` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/message) | 200/0 | `—` |
| `tts.no-permission` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/message) | 200/0 | `tts.allowed` |
| `flags.ephemeral-normal` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/message) | 200/0 | `—` |
| `flags.suppress-embeds` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/message) | 200/0 | `—` |
| `flags.silent` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/message) | 200/0 | `—` |
| `forum.post` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/channel) | 201/0 | `—` |
| `forum.require-tag-missing` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/channel) | 400/40067 | `forum.post` |
| `forum.require-tag-present` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/channel) | 201/0 | `—` |
| `forum.no-send` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `forum.post` |
| `forum.no-thread-create` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 201/0 | `—` |
| `command.store` | Live (2026-11-06); [docs](https://docs.discord.com/developers/interactions/application-commands) | 201/0 | `—` |
| `command.options-25` | Live (2026-11-06); [docs](https://docs.discord.com/developers/interactions/application-commands) | 201/0 | `—` |
| `command.options-26` | Live (2026-11-06); [docs](https://docs.discord.com/developers/interactions/application-commands) | 400/50035 | `command.options-25` |
| `command.required-first` | Live (2026-11-06); [docs](https://docs.discord.com/developers/interactions/application-commands) | 201/0 | `—` |
| `command.required-after` | Live (2026-11-06); [docs](https://docs.discord.com/developers/interactions/application-commands) | 400/50035 | `command.required-first` |
| `hidden.fetch` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/channel) | 403/50001 | `hidden.visible` |
| `hidden.visible` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/channel) | 200/0 | `—` |
| `hidden.guild-list` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/channel) | 200/0 | `—` |
| `hidden.gateway-create` | Live (2026-11-06); [docs](https://docs.discord.com/developers/events/gateway-events) | 201/0 | `—` |
| `hidden.gateway-update` | Live (2026-11-06); [docs](https://docs.discord.com/developers/events/gateway-events) | 200/0 | `—` |
| `hidden.creation-self-hide` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/channel) | 201/0 | `—` |
| `emoji.external-allowed` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/message) | 200/0 | `—` |
| `emoji.external-denied` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/message) | 200/0 | `emoji.external-allowed` |
| `poll.question-max` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/poll) | 200/0 | `—` |
| `poll.question-over` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/poll) | 400/50035 | `poll.question-max` |
| `poll.answer-max` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/poll) | 200/0 | `—` |
| `poll.answer-over` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/poll) | 400/50035 | `poll.answer-max` |
| `crosspost.no-history` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `crosspost.own` |
| `thread.active-pin` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 204/0 | `—` |
| `thread.archived-pin` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 400/50083 | `thread.active-pin` |
| `thread.active-unpin` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 204/0 | `—` |
| `thread.archived-unpin` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 400/50083 | `thread.active-unpin` |
| `thread.active-bulk-delete` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 204/0 | `—` |
| `thread.archived-bulk-delete` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 400/50083 | `thread.active-bulk-delete` |
| `thread.owner-archive` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `thread.other-archive` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `thread.manager-archive` |
| `thread.manager-archive` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `thread.rename-no-thread-send` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `thread.owner-rename` |
| `thread.unarchive-no-thread-send` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `thread.unarchive` |
| `thread.active-locked-send` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50001 | `—` |
| `thread.active-locked-react` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 204/0 | `—` |
| `thread.owner-delete` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50013 | `thread.owner-manager-delete` |
| `thread.owner-manager-delete` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `thread.other-delete` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 403/50013 | `thread.manager-delete` |
| `thread.manager-delete` | Live (2026-11-06); [docs](https://docs.discord.com/developers/topics/permissions) | 200/0 | `—` |
| `hidden.gateway-voice` | Live (2026-11-06); [docs](https://docs.discord.com/developers/events/gateway-events) | 201/0 | `—` |
| `hidden.gateway-forum` | Live (2026-11-06); [docs](https://docs.discord.com/developers/events/gateway-events) | 201/0 | `—` |
| `hidden.gateway-category` | Live (2026-11-06); [docs](https://docs.discord.com/developers/events/gateway-events) | 201/0 | `—` |
| `pins.populated` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/message) | 200/0 | `—` |
| `pins.populated-no-history` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/message) | 200/0 | `pins.populated` |
| `pins.populated-no-view` | Live (2026-11-06); [docs](https://docs.discord.com/developers/resources/message) | 403/50001 | `pins.populated` |

<!-- behavior:end -->

### Replaying behavior evidence

The normal CI run is offline. `tests/conformance/test_behavior_ledger.py` replays the
ledger, accounts for the known gaps, and compares the generated evidence table with the
block above. To perform that replay by hand:

```bash
python -m scripts.behavior_reference replay \
  --ledger tests/fixtures/behavior/ledger.json \
  --known-gaps tests/fixtures/behavior/known_gaps.json
```

Capturing live rows is a manual, authorized activity and never part of CI. It uses two
separate bot identities, a lab guild that has been explicitly approved, and receipts that
prove ownership of every mutation. Credentials come only from the recorder's environment
(`BEHAVIOR_ADMIN_TOKEN`, `BEHAVIOR_SUBJECT_TOKEN`, and `BEHAVIOR_SUBJECT_ID`), never from
arguments, logs, or committed files. Raw oracle receipts and identifiers stay private.
When a write is interrupted or its outcome is unclear, inspect the journal instead of
retrying it as though it had failed.

Never edit an old observation or trim an error tree merely to make replay pass. Capture the
scenario again when behavior has changed.

## Implemented routes

Running `python -m mockcord.parity` rebuilds the following section from the route table;
the list cannot drift from the implementation.

<!-- routes:begin (generated — do not edit by hand) -->

**187 routes implemented**, grouped by resource below. Anything else fails loudly with `RouteNotImplemented`.

???+ success "Applications · 29 route(s)"

    | Method | Route |
    | --- | --- |
    | `PATCH` | `/applications/@me` |
    | `GET` | `/applications/{application_id}/commands` |
    | `POST` | `/applications/{application_id}/commands` |
    | `PUT` | `/applications/{application_id}/commands` |
    | `GET` | `/applications/{application_id}/commands/{command_id}` |
    | `PATCH` | `/applications/{application_id}/commands/{command_id}` |
    | `DELETE` | `/applications/{application_id}/commands/{command_id}` |
    | `GET` | `/applications/{application_id}/emojis` |
    | `POST` | `/applications/{application_id}/emojis` |
    | `GET` | `/applications/{application_id}/emojis/{emoji_id}` |
    | `PATCH` | `/applications/{application_id}/emojis/{emoji_id}` |
    | `DELETE` | `/applications/{application_id}/emojis/{emoji_id}` |
    | `GET` | `/applications/{application_id}/entitlements` |
    | `POST` | `/applications/{application_id}/entitlements` |
    | `GET` | `/applications/{application_id}/entitlements/{entitlement_id}` |
    | `DELETE` | `/applications/{application_id}/entitlements/{entitlement_id}` |
    | `POST` | `/applications/{application_id}/entitlements/{entitlement_id}/consume` |
    | `GET` | `/applications/{application_id}/guilds/{guild_id}/commands` |
    | `POST` | `/applications/{application_id}/guilds/{guild_id}/commands` |
    | `PUT` | `/applications/{application_id}/guilds/{guild_id}/commands` |
    | `GET` | `/applications/{application_id}/guilds/{guild_id}/commands/permissions` |
    | `GET` | `/applications/{application_id}/guilds/{guild_id}/commands/{command_id}` |
    | `PATCH` | `/applications/{application_id}/guilds/{guild_id}/commands/{command_id}` |
    | `DELETE` | `/applications/{application_id}/guilds/{guild_id}/commands/{command_id}` |
    | `GET` | `/applications/{application_id}/guilds/{guild_id}/commands/{command_id}/permissions` |
    | `PUT` | `/applications/{application_id}/guilds/{guild_id}/commands/{command_id}/permissions` |
    | `GET` | `/applications/{application_id}/role-connections/metadata` |
    | `PUT` | `/applications/{application_id}/role-connections/metadata` |
    | `GET` | `/applications/{application_id}/skus` |

???+ success "Channels · 43 route(s)"

    | Method | Route |
    | --- | --- |
    | `GET` | `/channels/{channel_id}` |
    | `PATCH` | `/channels/{channel_id}` |
    | `DELETE` | `/channels/{channel_id}` |
    | `POST` | `/channels/{channel_id}/followers` |
    | `GET` | `/channels/{channel_id}/invites` |
    | `POST` | `/channels/{channel_id}/invites` |
    | `GET` | `/channels/{channel_id}/messages` |
    | `POST` | `/channels/{channel_id}/messages` |
    | `POST` | `/channels/{channel_id}/messages/bulk-delete` |
    | `GET` | `/channels/{channel_id}/messages/pins` |
    | `PUT` | `/channels/{channel_id}/messages/pins/{message_id}` |
    | `DELETE` | `/channels/{channel_id}/messages/pins/{message_id}` |
    | `GET` | `/channels/{channel_id}/messages/{message_id}` |
    | `PATCH` | `/channels/{channel_id}/messages/{message_id}` |
    | `DELETE` | `/channels/{channel_id}/messages/{message_id}` |
    | `POST` | `/channels/{channel_id}/messages/{message_id}/crosspost` |
    | `DELETE` | `/channels/{channel_id}/messages/{message_id}/reactions` |
    | `GET` | `/channels/{channel_id}/messages/{message_id}/reactions/{emoji}` |
    | `DELETE` | `/channels/{channel_id}/messages/{message_id}/reactions/{emoji}` |
    | `PUT` | `/channels/{channel_id}/messages/{message_id}/reactions/{emoji}/@me` |
    | `DELETE` | `/channels/{channel_id}/messages/{message_id}/reactions/{emoji}/@me` |
    | `DELETE` | `/channels/{channel_id}/messages/{message_id}/reactions/{emoji}/{user_id}` |
    | `POST` | `/channels/{channel_id}/messages/{message_id}/threads` |
    | `PUT` | `/channels/{channel_id}/permissions/{target_id}` |
    | `DELETE` | `/channels/{channel_id}/permissions/{target_id}` |
    | `GET` | `/channels/{channel_id}/pins` |
    | `GET` | `/channels/{channel_id}/polls/{message_id}/answers/{answer_id}` |
    | `POST` | `/channels/{channel_id}/polls/{message_id}/expire` |
    | `POST` | `/channels/{channel_id}/send-soundboard-sound` |
    | `GET` | `/channels/{channel_id}/thread-members` |
    | `PUT` | `/channels/{channel_id}/thread-members/@me` |
    | `DELETE` | `/channels/{channel_id}/thread-members/@me` |
    | `GET` | `/channels/{channel_id}/thread-members/{user_id}` |
    | `PUT` | `/channels/{channel_id}/thread-members/{user_id}` |
    | `DELETE` | `/channels/{channel_id}/thread-members/{user_id}` |
    | `POST` | `/channels/{channel_id}/threads` |
    | `GET` | `/channels/{channel_id}/threads/archived/private` |
    | `GET` | `/channels/{channel_id}/threads/archived/public` |
    | `POST` | `/channels/{channel_id}/typing` |
    | `GET` | `/channels/{channel_id}/users/@me/threads/archived/private` |
    | `PUT` | `/channels/{channel_id}/voice-status` |
    | `GET` | `/channels/{channel_id}/webhooks` |
    | `POST` | `/channels/{channel_id}/webhooks` |

???+ success "Guilds · 80 route(s)"

    | Method | Route |
    | --- | --- |
    | `POST` | `/guilds` |
    | `GET` | `/guilds/templates/{code}` |
    | `GET` | `/guilds/{guild_id}` |
    | `PATCH` | `/guilds/{guild_id}` |
    | `DELETE` | `/guilds/{guild_id}` |
    | `GET` | `/guilds/{guild_id}/audit-logs` |
    | `GET` | `/guilds/{guild_id}/auto-moderation/rules` |
    | `POST` | `/guilds/{guild_id}/auto-moderation/rules` |
    | `GET` | `/guilds/{guild_id}/auto-moderation/rules/{rule_id}` |
    | `PATCH` | `/guilds/{guild_id}/auto-moderation/rules/{rule_id}` |
    | `DELETE` | `/guilds/{guild_id}/auto-moderation/rules/{rule_id}` |
    | `GET` | `/guilds/{guild_id}/bans` |
    | `GET` | `/guilds/{guild_id}/bans/{user_id}` |
    | `PUT` | `/guilds/{guild_id}/bans/{user_id}` |
    | `DELETE` | `/guilds/{guild_id}/bans/{user_id}` |
    | `POST` | `/guilds/{guild_id}/bulk-ban` |
    | `GET` | `/guilds/{guild_id}/channels` |
    | `POST` | `/guilds/{guild_id}/channels` |
    | `PATCH` | `/guilds/{guild_id}/channels` |
    | `GET` | `/guilds/{guild_id}/emojis` |
    | `POST` | `/guilds/{guild_id}/emojis` |
    | `GET` | `/guilds/{guild_id}/emojis/{emoji_id}` |
    | `PATCH` | `/guilds/{guild_id}/emojis/{emoji_id}` |
    | `DELETE` | `/guilds/{guild_id}/emojis/{emoji_id}` |
    | `PUT` | `/guilds/{guild_id}/incident-actions` |
    | `GET` | `/guilds/{guild_id}/integrations` |
    | `DELETE` | `/guilds/{guild_id}/integrations/{integration_id}` |
    | `GET` | `/guilds/{guild_id}/invites` |
    | `GET` | `/guilds/{guild_id}/members` |
    | `PATCH` | `/guilds/{guild_id}/members/@me` |
    | `GET` | `/guilds/{guild_id}/members/search` |
    | `GET` | `/guilds/{guild_id}/members/{user_id}` |
    | `PATCH` | `/guilds/{guild_id}/members/{user_id}` |
    | `DELETE` | `/guilds/{guild_id}/members/{user_id}` |
    | `PUT` | `/guilds/{guild_id}/members/{user_id}/roles/{role_id}` |
    | `DELETE` | `/guilds/{guild_id}/members/{user_id}/roles/{role_id}` |
    | `GET` | `/guilds/{guild_id}/onboarding` |
    | `PUT` | `/guilds/{guild_id}/onboarding` |
    | `GET` | `/guilds/{guild_id}/prune` |
    | `POST` | `/guilds/{guild_id}/prune` |
    | `GET` | `/guilds/{guild_id}/roles` |
    | `POST` | `/guilds/{guild_id}/roles` |
    | `PATCH` | `/guilds/{guild_id}/roles` |
    | `GET` | `/guilds/{guild_id}/roles/member-counts` |
    | `GET` | `/guilds/{guild_id}/roles/{role_id}` |
    | `PATCH` | `/guilds/{guild_id}/roles/{role_id}` |
    | `DELETE` | `/guilds/{guild_id}/roles/{role_id}` |
    | `GET` | `/guilds/{guild_id}/scheduled-events` |
    | `POST` | `/guilds/{guild_id}/scheduled-events` |
    | `GET` | `/guilds/{guild_id}/scheduled-events/{event_id}` |
    | `PATCH` | `/guilds/{guild_id}/scheduled-events/{event_id}` |
    | `DELETE` | `/guilds/{guild_id}/scheduled-events/{event_id}` |
    | `GET` | `/guilds/{guild_id}/scheduled-events/{event_id}/users` |
    | `GET` | `/guilds/{guild_id}/soundboard-sounds` |
    | `POST` | `/guilds/{guild_id}/soundboard-sounds` |
    | `GET` | `/guilds/{guild_id}/soundboard-sounds/{sound_id}` |
    | `PATCH` | `/guilds/{guild_id}/soundboard-sounds/{sound_id}` |
    | `DELETE` | `/guilds/{guild_id}/soundboard-sounds/{sound_id}` |
    | `GET` | `/guilds/{guild_id}/stickers` |
    | `POST` | `/guilds/{guild_id}/stickers` |
    | `GET` | `/guilds/{guild_id}/stickers/{sticker_id}` |
    | `PATCH` | `/guilds/{guild_id}/stickers/{sticker_id}` |
    | `DELETE` | `/guilds/{guild_id}/stickers/{sticker_id}` |
    | `GET` | `/guilds/{guild_id}/templates` |
    | `POST` | `/guilds/{guild_id}/templates` |
    | `PUT` | `/guilds/{guild_id}/templates/{code}` |
    | `PATCH` | `/guilds/{guild_id}/templates/{code}` |
    | `DELETE` | `/guilds/{guild_id}/templates/{code}` |
    | `GET` | `/guilds/{guild_id}/threads/active` |
    | `GET` | `/guilds/{guild_id}/vanity-url` |
    | `GET` | `/guilds/{guild_id}/voice-states/@me` |
    | `PATCH` | `/guilds/{guild_id}/voice-states/@me` |
    | `GET` | `/guilds/{guild_id}/voice-states/{user_id}` |
    | `PATCH` | `/guilds/{guild_id}/voice-states/{user_id}` |
    | `GET` | `/guilds/{guild_id}/webhooks` |
    | `GET` | `/guilds/{guild_id}/welcome-screen` |
    | `PATCH` | `/guilds/{guild_id}/welcome-screen` |
    | `GET` | `/guilds/{guild_id}/widget` |
    | `PATCH` | `/guilds/{guild_id}/widget` |
    | `GET` | `/guilds/{guild_id}/widget.json` |

???+ success "Interactions · 1 route(s)"

    | Method | Route |
    | --- | --- |
    | `POST` | `/interactions/{interaction_id}/{token}/callback` |

???+ success "Invites · 5 route(s)"

    | Method | Route |
    | --- | --- |
    | `GET` | `/invites/{code}` |
    | `DELETE` | `/invites/{code}` |
    | `GET` | `/invites/{code}/target-users` |
    | `PUT` | `/invites/{code}/target-users` |
    | `GET` | `/invites/{code}/target-users/job-status` |

???+ success "OAuth2 · 1 route(s)"

    | Method | Route |
    | --- | --- |
    | `GET` | `/oauth2/applications/@me` |

???+ success "Monetization · 2 route(s)"

    | Method | Route |
    | --- | --- |
    | `GET` | `/skus/{sku_id}/subscriptions` |
    | `GET` | `/skus/{sku_id}/subscriptions/{subscription_id}` |

???+ success "Soundboard · 1 route(s)"

    | Method | Route |
    | --- | --- |
    | `GET` | `/soundboard-default-sounds` |

???+ success "Stage instances · 4 route(s)"

    | Method | Route |
    | --- | --- |
    | `POST` | `/stage-instances` |
    | `GET` | `/stage-instances/{channel_id}` |
    | `PATCH` | `/stage-instances/{channel_id}` |
    | `DELETE` | `/stage-instances/{channel_id}` |

???+ success "Sticker packs · 1 route(s)"

    | Method | Route |
    | --- | --- |
    | `GET` | `/sticker-packs` |

???+ success "Stickers · 1 route(s)"

    | Method | Route |
    | --- | --- |
    | `GET` | `/stickers/{sticker_id}` |

???+ success "Users · 6 route(s)"

    | Method | Route |
    | --- | --- |
    | `GET` | `/users/@me` |
    | `PATCH` | `/users/@me` |
    | `POST` | `/users/@me/channels` |
    | `GET` | `/users/@me/guilds` |
    | `DELETE` | `/users/@me/guilds/{guild_id}` |
    | `GET` | `/users/{user_id}` |

???+ success "Webhooks · 13 route(s)"

    | Method | Route |
    | --- | --- |
    | `GET` | `/webhooks/{webhook_id}` |
    | `PATCH` | `/webhooks/{webhook_id}` |
    | `DELETE` | `/webhooks/{webhook_id}` |
    | `GET` | `/webhooks/{webhook_id}/{token}` |
    | `POST` | `/webhooks/{webhook_id}/{token}` |
    | `PATCH` | `/webhooks/{webhook_id}/{token}` |
    | `DELETE` | `/webhooks/{webhook_id}/{token}` |
    | `GET` | `/webhooks/{webhook_id}/{token}/messages/@original` |
    | `PATCH` | `/webhooks/{webhook_id}/{token}/messages/@original` |
    | `DELETE` | `/webhooks/{webhook_id}/{token}/messages/@original` |
    | `GET` | `/webhooks/{webhook_id}/{token}/messages/{message_id}` |
    | `PATCH` | `/webhooks/{webhook_id}/{token}/messages/{message_id}` |
    | `DELETE` | `/webhooks/{webhook_id}/{token}/messages/{message_id}` |

<!-- routes:end -->

## Pycord route inventory

The [Pycord literal route inventory](guides/pycord-route-inventory.md) offers a best-effort snapshot of Pycord 2.8.1 `Route` literals that have no exact MockCord handler. Each unmatched entry appears there with its evidence. That page does not claim to enumerate every HTTP operation Pycord can issue.
