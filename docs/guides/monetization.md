---
title: "SKUs, entitlements and subscriptions"
description: "Test Discord premium access offline: catalog fixtures, entitlement history, live grants, consumables, replay, and reporting-only subscription state."
---

# SKUs, entitlements and subscriptions

MockCord simulates Discord's SKU, entitlement, and subscription resources. It does not simulate your application's billing policy. Plans, allowances, credits, staff grants, trials, memory limits, member spending caps, and financial retention belong to the application under test.

There is no checkout, payment, refund engine, subscription mutation or lifecycle API, or `SUBSCRIPTION_*` gateway lifecycle. Entitlements are the access source of truth; subscriptions are separate reporting state.

## Arrange the catalog and history

Create catalog entries before startup or during a test:

```python
import discord
import mockcord

env = mockcord.Env(bot)
guild = env.create_guild("Premium guild")
premium = env.create_sku("Premium")
seeded = env.seed_entitlement(premium, guild=guild)
await env.start()

try:
    ids = {item.id async for item in bot.entitlements()}
    assert seeded.id in ids
finally:
    await env.shutdown()
```

`create_sku(name, *, type=discord.SKUType.subscription, flags=None, id=None, slug=None)` supports:

- `discord.SKUType.subscription` (default)
- `discord.SKUType.subscription_group`
- `discord.SKUType.durable`
- `discord.SKUType.consumable`

A subscription group exists only when you create one as its own SKU. It does not come into being because a subscription was seeded, does not join tiers, and does not affect who can see a SKU. Grants refuse group SKUs. The simulator chooses deterministic IDs and slugs, and no Free-plan SKU is predefined.

`flags` accepts a `discord.SKUFlags`. Recurring SKUs and groups start with `guild_subscription=True`; for a personal SKU pass `flags=discord.SKUFlags(user_subscription=True)`. One-time SKUs start with `available=True`. Changing availability does not withdraw access that already exists.

Owners may be raw positive 64-bit snowflakes or same-environment handles:

- `GuildHandle` for `guild=`
- `UserHandle` or `MemberActor` for `user=`

The bot's cache and the guild's current membership do not constrain owners. A guild entitlement may name a purchaser through `user=`, but that person gains no access in another guild or in DMs. A personal entitlement belongs to the user who invoked the command, not to the target of a context menu or the author of a message.

`seed_entitlement(sku, *, user=None, guild=None, type=None, id=None, starts_at=None, ends_at=None, deleted=False, consumed=False, scheduled_end_at=None)` arranges historical state synchronously and emits no CREATE.

- `starts_at`, `ends_at`, and `scheduled_end_at` must be aware datetimes.
- Setting a wire `ends_at` does not schedule a gateway UPDATE.
- Already-ended history emits no retroactive event.
- Only consumables can be seeded consumed.
- `type=` accepts `discord.EntitlementType`.
- The fixture default is application subscription (8) for recurring SKUs and purchase (1) for one-time SKUs. This is simulator policy, not a claim that all real subscription entitlements have type 8.

## Deliver live changes

```python
from datetime import timedelta

premium = env.create_sku("Premium")
grant = await env.grant_entitlement(premium, guild=env.guild)
await grant.schedule_end(env.now() + timedelta(days=7))
assert grant.snapshot().ends_at is None

await env.advance_time(7 * 24 * 60 * 60)
assert grant.snapshot().ends_at == env.now()

await grant.revoke()
```

`grant_entitlement` emits CREATE and settles bot reactions. It requires a running environment. A live grant cannot start deleted, consumed, or with historical dates.

Entitlement handles support:

| Method | Effect |
| --- | --- |
| `snapshot()` | Fresh, detached real `discord.Entitlement` for the current bot generation. |
| `await end()` | End a started, non-test subscription now and emit UPDATE, retaining history. |
| `await schedule_end(at_or_none)` | Replace or cancel a future end for an unended, non-test subscription. The billing period is not exposed through `ends_at` until the action executes. |
| `await revoke()` | Mark deleted and emit DELETE, without implying a refund. |
| `await replay_create()` | Inject the original CREATE again without changing authoritative state. |

End and revoke clear pending actions. Async transitions require a running environment and reject before mutation otherwise. `SKUHandle.snapshot()` returns a fresh, detached real `discord.SKU`; snapshots previously returned do not update themselves after consume, end, or revoke.

In a live observation of an immediate subscription upgrade, the old entitlement received a non-deleted UPDATE before the replacement type-1 CREATE. That UPDATE showed `fulfillment_status=3`, while a subsequent REST read showed 6. MockCord stores the ended row with status 6 before delivering events and emits the UPDATE using the previous status. This is deterministic fixture behavior; it does not model replication delay or atomic replacement.

MockCord commits a live grant before settlement starts. When settlement raises, the committed ID is included in the exception's notes: call `env.get_entitlement(id)` to recover it, let the blocked bot work finish, then settle again instead of granting a second time. The CREATE also remains in the transcript.

## Consumables, test grants, and replay

```python
topup = env.create_sku("Top-up", type=discord.SKUType.consumable)
bought = await env.grant_entitlement(topup, user=alice)
await bought.snapshot().consume()
await env.settle()

await bought.replay_create()
assert env.get_entitlement(bought.id).snapshot().consumed
```

Consuming an entitlement records fulfilment; it does not deduct credits. Your application still has to make fulfilment idempotent and keep its own ledger. `replay_create()` re-injects the original backend-owned CREATE even for a consumed or revoked row and leaves the row unchanged; each delivery stands alone. Seeded history has no original CREATE to replay. This is a fault-injection hook, not a guarantee that Discord would send an old CREATE again.

Pycord 2.8.1 has no `Client.create_entitlement` or `Client.fetch_entitlement`, but it does provide owner-scoped high-level test grants:

- `await Guild.create_test_entitlement(sku)` (`Guild.create_test_entitlement(sku: Snowflake) -> Entitlement`) creates a guild-owned test entitlement for the guild whose method is called.
- `await User.create_test_entitlement(sku)` (`User.create_test_entitlement(sku: discord.abc.Snowflake) -> Entitlement`) creates a personal test entitlement for that user.

Both are async methods on Pycord objects and accept any `Snowflake`-shaped value, including a `SKUHandle`. Resolve the guild or user from the bot first, and use the returned entitlement's `id` to recover MockCord's authoritative handle:

```python
alice = env.create_user("alice")
premium = env.create_sku("Premium", flags=discord.SKUFlags(guild_subscription=True))
guild = env.bot.get_guild(env.guild.id)
grant = await guild.create_test_entitlement(premium)
await env.settle()
assert env.get_entitlement(grant.id).snapshot().guild_id == env.guild.id

personal_sku = env.create_sku("Personal", flags=discord.SKUFlags(user_subscription=True))
user = await env.bot.fetch_user(alice.id)
personal = await user.create_test_entitlement(personal_sku)
await env.settle()
assert env.get_entitlement(personal.id).snapshot().user_id == alice.id
```

The guild method sends the guild as owner and the user method sends that user. The returned `discord.Entitlement` comes from Pycord parsing the create response; `env.get_entitlement(...)` is the fixture handle with MockCord's lifecycle methods. If the test needs the raw response or must exercise the route without a Pycord owner object, `bot.http.create_test_entitlement(bot.application_id, payload)` is still available with a mapping containing `sku_id`, `owner_id`, and `owner_type`; it returns the raw entitlement dictionary. Recover the new ID from that response, then use `env.get_entitlement(entitlement_id).snapshot()` for the simulated handle, or `bot.entitlements(...)` / `bot.http.request(Route(...))` for REST reads. API-created test grants have:

- type 8;
- `starts_at=null`, `ends_at=null`, `consumed=false`;
- a guild grant with the requested `guild_id` and the application's bot user as purchaser `user_id`, or a personal grant with the requested `user_id` and no `guild_id`.

Only subscription SKUs can be test-created, and the SKU's scope flag must match the owner. A non-deleted, unended subscription for the same scoped owner blocks a further test grant across tiers with `400/40074`, whether the existing entitlement came from checkout or an earlier test. One-time purchases do not block subscriptions. A guild purchaser is not a personal owner, so guild and personal ownership may coexist. Natural-expiry boundary behavior is simulator policy, not calibrated live behavior.

API test grants and explicit `discord.EntitlementType.test_mode_purchase` (4) fixtures can be deleted through `Entitlement.delete()`. Type 4 is not API provenance. Fixture `revoke()` is idempotent; REST DELETE is not.

A deleted row is still part of history. Trying to delete it again or consume it returns `404/10029`. The first consume produces one UPDATE and a second returns `400/40022`; consuming a row of the wrong kind returns `400/40018`. A rejected mutation changes neither state nor events.

For a test create, an unknown SKU returns `400/10027`, while a one-time SKU or one whose scope does not match the owner returns `400/50057`. The simulator also returns 50057, as a deliberate fail-fast policy, when the SKU has neither scope flag or both. Owner fields are checked before the SKU is looked up, so an invalid `owner_type` or `owner_id` produces `400/50035` with nested form errors.

Gateway payloads, snapshots, and REST responses carry `fulfilled_at` and `fulfillment_status`; interaction payloads leave both out. Every projection has nullable `starts_at` and `ends_at`, `gift_code_flags=0`, and `promotion_id=null`. A `consumed` key appears for consumables and API-created test grants, but not for ordinary non-consumables or test-mode non-consumables, which Pycord reads as `False`. When `source_type` is supplied it survives projection; the fixture policy uses 10 for an explicit type 4 and 9 for a type-1 subscription.

## REST, interaction access, and restart

Supported routes cover:

- SKU listing;
- entitlement listing and getting;
- creating and deleting test entitlements;
- consuming an entitlement.

Listing entitlements reads history: ended rows remain by default, deleted rows are omitted by default, and consumed rows stay. User, guild, and SKU constraints are applied before pagination; several SKU IDs are ORed, while different filter categories are ANDed. A request with no cursor or with `before` walks downward by numeric ID, returning the nearest qualifying rows below the cursor (or the newest rows when no cursor is given). With `after`, the direction reverses and the nearest newer rows are returned. Cursors are strict, the limit ranges from 1 to 100, and the omitted-limit default is not calibrated. There is no `exclude_consumed` query. A write field the simulator does not know raises `UnsupportedField`.

**Pycord 2.8.1 SDK note:** `Client.entitlements(...)` and low-level `HTTPClient.list_entitlements(...)` expose `exclude_ended` but not `exclude_deleted`, so the SDK cannot request deleted history rows. For complete non-deleted SDK enumeration, use:

```python
bot.entitlements(limit=None, after=discord.Object(id=0))
```

To read the full raw history, including rows marked deleted, go through Pycord's low-level HTTP request:

```python
from discord.http import Route

cursor = None
while True:
    params = {"limit": 100, "exclude_deleted": "false"}
    if cursor is not None:
        params["before"] = cursor
    page = await bot.http.request(
        Route(
            "GET",
            "/applications/{application_id}/entitlements",
            application_id=bot.application_id,
        ),
        params=params,
    )
    for entitlement in page:
        process(entitlement)  # raw dictionaries
    if len(page) < 100:
        break
    cursor = int(page[-1]["id"])
```

Recheck these SDK limits on upgrade.

Every interaction family applies the same owner and access projection: DMs, context menus, buttons, selects, modals, and autocomplete. Rows owned by the guild come first, keeping their relative order within each scope rather than sorting all IDs together. Guild ownership wins over a purchaser's identity.

Gateway `ENTITLEMENT_*` events go to shard zero, even for a guild on another shard. A worker without shard zero does not receive them; there is no fallback shard or invented intent gate.

The catalog, entitlement history, replay payloads, and scheduled transitions all survive a restart. During startup, the new client can reconcile REST state before its guild cache fills. The restart does not resend history automatically. If the bot leaves a guild, application entitlement state and its schedule are kept, though the SDK's `entitlement.guild` may become `None`.

## Subscription reporting

Subscriptions are separate reporting state, not a projection of entitlements. Seeding a subscription creates no entitlement and emits no gateway event; an entitlement does not create a subscription. Discord's documentation warns that subscription status should not be used to grant perks. Use entitlements as the access source of truth.

```python
from datetime import timedelta

premium = env.create_sku("Premium")
alice = env.create_user("alice")
report = env.seed_subscription(
    premium,
    user=alice,
    current_period_start=env.now(),
    current_period_end=env.now() + timedelta(days=30),
    status=discord.SubscriptionStatus.active,
)
assert report.snapshot().id == report.id
```

`seed_subscription` is synchronous, can run before startup, and stores one isolated subscription on the environment's backend.

- The primary SKU and all IDs in `sku_ids` must be subscription SKUs (`type: 5`).
- `sku_ids` defaults to the primary SKU, must include it, and cannot contain duplicates.
- `entitlement_ids` defaults to empty and `renewal_sku_ids` defaults to `None`, serialized as `null`. These are shape-validated references only; MockCord does not require, derive, or create the referenced entitlements or SKUs.
- `current_period_start` and `current_period_end` must be aware datetimes and cannot end before they start.
- `status` accepts a `discord.SubscriptionStatus` or the wire values `0` ACTIVE, `1` INACTIVE, and `2` ENDING.
- ACTIVE requires `canceled_at=None`; ENDING requires `canceled_at`; INACTIVE permits either.

All fields validate before an ID is reserved or state is inserted. `SubscriptionHandle.snapshot()` returns a fresh detached real `discord.Subscription`.

The serialized object has the documented `id`, `user_id`, `sku_ids`, `entitlement_ids`, `renewal_sku_ids`, `current_period_start`, `current_period_end`, `status`, and `canceled_at` fields. `country` is omitted because it is only returned for private OAuth queries, which MockCord does not model. Timestamps and snowflakes serialize as strings; `renewal_sku_ids` and `canceled_at` are nullable.

### List and get subscriptions

`GET /skus/{sku_id}/subscriptions` returns every subscription that contains the path SKU and belongs to the requested user. Bot-authenticated queries require `user_id`; the OAuth variant that waives it is not implemented. `limit` is 1–100 with an omitted default of 50. `before` and `after` are strict exclusive snowflake cursors and cannot be combined. Matching subscriptions are returned in ascending numeric ID order. Without a cursor, the oldest qualifying rows come first. `before` selects the nearest larger IDs below the cursor; `after` selects the nearest smaller IDs above it. Filtering by SKU and user happens before pagination. The response is a list of complete subscription objects.

`GET /skus/{sku_id}/subscriptions/{subscription_id}` implements the supported bot-authenticated subset:

- `user_id` must be supplied and match the subscription owner.
- The path SKU must be among the subscription's `sku_ids`.
- The OpenAPI specification lists `user_id` as required except for OAuth queries, while Pycord detail helpers send none. A recorded live bot-auth detail request failed with `400/10013 Unknown User`; MockCord reproduces that when `user_id` is absent.
- The success path with an explicit matching `user_id` is documented behavior but was not independently captured live.
- OAuth detail queries are unsupported.
- Invalid query fields return `400/50035`; an unknown SKU returns `404/10027`.
- Unknown subscriptions, a mismatched user, or a SKU not in the subscription's `sku_ids` return `404/10013` as an explicit simulator policy. Discord's public error catalog has no Unknown Subscription code, and the recorded failure used `10013`.

**Pycord 2.8.1 SDK notes:** `SKU.fetch_subscriptions(user, ...)` supplies `user_id` and parses real `discord.Subscription` objects, but its `SubscriptionIterator` advances a `before` cursor from the last row and an `after` cursor from the first row. Against this ascending endpoint those cursors can repeat or overlap pages; `limit=None` also stops after the first page. Use the low-level `bot.http.list_sku_subscriptions(...)` or `bot.http.request(...)` with explicit cursors for multiple pages. The detail helper `bot.http.get_subscription(sku_id, subscription_id)` sends no `user_id`, so on MockCord it raises the recorded `400/10013`; call the route with `params={"user_id": str(user_id)}` for the supported detail subset.

Subscription state survives a bot restart. No subscription mutation or `SUBSCRIPTION_*` gateway event is simulated.

## Supported and unsupported summary

Supported:

- explicit SKU catalog entries, including non-grantable groups;
- seeded entitlement history and independent seeded subscription reporting state;
- live entitlement create, end, schedule, revoke, consume, delete, and CREATE replay;
- entitlement list, get, create-test, and delete-test routes;
- subscription list and get routes with the bot-auth caveats above;
- snapshots as detached Pycord models;
- restart persistence and shard-zero entitlement events.

Not supported:

- checkout, payments, refunds, billing transitions;
- subscription mutation or lifecycle endpoints;
- `SUBSCRIPTION_*` gateway events;
- OAuth subscription queries and private `country` data;
- application plans, credits, or trials;
- creating a guild from a template or other unrelated premium features.

Some temporal and duplicate boundaries are simulator policies rather than live-calibrated behavior. These include natural expiry, future starts, activated downgrades, isolated duplicates after natural end, the atomic replacement boundary, and the exact omitted-limit default. Local tests do not establish additional Discord parity for those edges.
