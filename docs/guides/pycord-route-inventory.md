---
title: "Pycord literal route inventory"
description: "A best-effort inventory of Pycord REST Route literals that MockCord does not implement as exact HTTP routes."
---

# Pycord literal route inventory

This is a best-effort snapshot of literal `Route(method, path)` calls in Pycord 2.8.1. It is useful for spotting possible portability gaps when testing a bot written for Pycord. The inventory is not a complete account of Pycord's HTTP surface: it omits dynamic paths, delegated calls, and modules outside the two scanned files.

Run the scanner from the repository root with a Python environment that has Pycord and this checkout installed:

```bash
python scripts/pycord_route_inventory.py
```

Pass `--check` to compare a live scan with the classified snapshot below and fail on drift. `tests_pycord/test_route_inventory_drift.py` runs the same guard in the default test suite.

The recorded run found **9 unmatched literal route entries** across `discord/http.py` and `discord/webhook/async_.py` (200 entries scanned). Each unmatched entry means MockCord has no handler registered for that exact method and path shape. Path parameter names are normalized for comparison; route semantics are not inferred.

## Remaining unmatched routes

All 9 entries are classified below. A classification is not an implementation: the listed routes still have no handler and calling one fails loudly. A different endpoint that offers related behavior does not make the listed route supported. For example, `Bot.sync_commands()` uses bulk command overwrite, while the global and guild individual command CRUD routes are implemented separately.

| Pycord HTTP method and route | Classification | Evidence and official source |
| --- | --- | --- |
| `PUT /applications/{}/guilds/{}/commands/permissions` (`bulk_edit_guild_application_command_permissions`) | Disabled upstream | Discord marks "Batch Edit Application Command Permissions" as disabled with [Permissions v2](https://docs.discord.com/developers/change-log#updated-command-permissions) and directs apps to edit each command's permissions instead. MockCord implements the individual `PUT /applications/{}/guilds/{}/commands/{}/permissions` route but does not emulate this disabled bulk endpoint. [Official endpoint documentation](https://docs.discord.com/developers/interactions/application-commands#batch-edit-application-command-permissions). |
| `GET /gateway`, `GET /gateway/bot` | Intentionally replaced by MockCord's in-process fake gateway | MockCord replaces the HTTP and gateway transport seams and never opens a Discord socket or fetches a gateway URL; see [Test a Discord bot without a token or test server](test-without-token.md) and the [architecture overview](../architecture.md). `get_gateway` and `get_bot_gateway` are transport plumbing rather than REST endpoints. The live discovery endpoints are documented under [Gateway](https://docs.discord.com/developers/events/gateway). |
| `POST /auth/logout` (`logout`) | Out of scope: user-account session action | Pycord still exposes `HTTPClient.logout`, but logging out is a user-account session operation, not bot-account behavior; MockCord models bot authentication only. The current [User Resource](https://docs.discord.com/developers/resources/user) endpoint list does not document this route. |
| `POST /users/{}/channels` (`start_group`) | Out of scope: user-account group DM | Pycord's legacy `start_group` route sends `recipients` to `POST /users/{user_id}/channels`. The current [Create Group DM](https://docs.discord.com/developers/resources/user#create-group-dm) documentation instead lists `POST /users/@me/channels` with `access_tokens` and the `gdm.join` OAuth2 scope. Both are user-account operations; MockCord models bot authentication only and records this route as out of scope in this inventory. |
| `POST /guilds/{}/integrations` (`create_integration`) | Legacy SDK method, undocumented in the current official documentation; not claimed disabled | The current [Guild Resource](https://docs.discord.com/developers/resources/guild#integration-object) documents Get Guild Integrations and Delete Guild Integration, but not creation. MockCord implements those two with explicit fixture-seeded state; it does not invent the legacy create behavior. |
| `PATCH /guilds/{}/integrations/{}` (`edit_integration`) | Legacy SDK method, undocumented in the current official documentation; not claimed disabled | The current [Guild Resource](https://docs.discord.com/developers/resources/guild#integration-object) documents Get Guild Integrations and Delete Guild Integration, but not editing. No behavior is fabricated for this route. |
| `POST /guilds/{}/integrations/{}/sync` (`sync_integration`) | Legacy SDK method, undocumented in the current official documentation; not claimed disabled | The current [Guild Resource](https://docs.discord.com/developers/resources/guild#integration-object) documents Get Guild Integrations and Delete Guild Integration, but not syncing. No behavior is fabricated for this route. |
| `GET /applications/{}/rpc` (`get_application`) | Legacy SDK method, undocumented in the current official documentation; not claimed disabled | The current [Application Resource](https://docs.discord.com/developers/resources/application) does not describe an application RPC REST route; the [RPC topic](https://docs.discord.com/developers/topics/rpc) documents Discord's local RPC server instead. This route remains absent and is not claimed disabled. |

The [parity matrix](../parity-matrix.md) is the authoritative implemented route table for MockCord. This Pycord inventory is separate: Pycord can expose routes absent from that table, and the table's route count should not be read as a Pycord parity count.
