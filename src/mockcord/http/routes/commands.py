"""Application command registration routes (the sync endpoints)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ...backend import errors
from ...backend.ops.commands import COMMAND_FIELDS
from ..router import RequestContext, route


def _command_fields(ctx: RequestContext, payload: Any) -> dict[str, Any]:
    if not isinstance(payload, Mapping):
        raise errors.invalid_form_body("Command payloads must be objects")
    unsupported = (
        {"nsfw": "NSFW command features are not supported."}
        if payload.get("nsfw", False) is not False
        else {}
    )
    return ctx.fields(*COMMAND_FIELDS, reject=unsupported, body=dict(payload))


def _bulk_upsert_commands(ctx: RequestContext, guild_id: int | None) -> list[dict[str, Any]]:
    if not isinstance(ctx.json, list):
        raise errors.invalid_form_body("Bulk command registration requires an array")
    return ctx.backend.register_commands(guild_id, [_command_fields(ctx, payload) for payload in ctx.json])


@route("PUT", "/applications/{application_id}/commands")
def bulk_upsert_global_commands(ctx: RequestContext) -> Any:
    return _bulk_upsert_commands(ctx, None)


@route("PUT", "/applications/{application_id}/guilds/{guild_id}/commands")
def bulk_upsert_guild_commands(ctx: RequestContext) -> Any:
    guild_id = ctx.int_arg("guild_id")
    ctx.backend.get_guild(guild_id)
    return _bulk_upsert_commands(ctx, guild_id)


@route("GET", "/applications/{application_id}/commands")
def get_global_commands(ctx: RequestContext) -> Any:
    return list(ctx.backend.commands.get(None, {}).values())


@route("POST", "/applications/{application_id}/commands")
def create_global_command(ctx: RequestContext) -> Any:
    return ctx.backend.upsert_command(None, _command_fields(ctx, ctx.json))


@route("GET", "/applications/{application_id}/commands/{command_id}")
def get_global_command(ctx: RequestContext) -> Any:
    return ctx.backend.get_command(None, ctx.int_arg("command_id"))


@route("PATCH", "/applications/{application_id}/commands/{command_id}")
def edit_global_command(ctx: RequestContext) -> Any:
    return ctx.backend.upsert_command(
        None, _command_fields(ctx, ctx.json), command_id=ctx.int_arg("command_id")
    )


@route("DELETE", "/applications/{application_id}/commands/{command_id}")
def delete_global_command(ctx: RequestContext) -> Any:
    ctx.backend.delete_command(None, ctx.int_arg("command_id"))
    return None


@route("GET", "/applications/{application_id}/guilds/{guild_id}/commands")
def get_guild_commands(ctx: RequestContext) -> Any:
    guild_id = ctx.int_arg("guild_id")
    ctx.backend.get_guild(guild_id)
    return list(ctx.backend.commands.get(guild_id, {}).values())


@route("POST", "/applications/{application_id}/guilds/{guild_id}/commands")
def create_guild_command(ctx: RequestContext) -> Any:
    guild_id = ctx.int_arg("guild_id")
    ctx.backend.get_guild(guild_id)
    return ctx.backend.upsert_command(guild_id, _command_fields(ctx, ctx.json))


@route("GET", "/applications/{application_id}/guilds/{guild_id}/commands/{command_id}")
def get_guild_command(ctx: RequestContext) -> Any:
    guild_id = ctx.int_arg("guild_id")
    ctx.backend.get_guild(guild_id)
    return ctx.backend.get_command(guild_id, ctx.int_arg("command_id"))


@route("PATCH", "/applications/{application_id}/guilds/{guild_id}/commands/{command_id}")
def edit_guild_command(ctx: RequestContext) -> Any:
    guild_id = ctx.int_arg("guild_id")
    ctx.backend.get_guild(guild_id)
    return ctx.backend.upsert_command(
        guild_id, _command_fields(ctx, ctx.json), command_id=ctx.int_arg("command_id")
    )


@route("DELETE", "/applications/{application_id}/guilds/{guild_id}/commands/{command_id}")
def delete_guild_command(ctx: RequestContext) -> Any:
    guild_id = ctx.int_arg("guild_id")
    ctx.backend.get_guild(guild_id)
    ctx.backend.delete_command(guild_id, ctx.int_arg("command_id"))
    return None


@route("GET", "/applications/{application_id}/guilds/{guild_id}/commands/{command_id}/permissions")
def get_command_permissions(ctx: RequestContext) -> Any:
    backend = ctx.backend
    guild_id = ctx.int_arg("guild_id")
    command_id = ctx.int_arg("command_id")
    backend.get_guild(guild_id)
    permissions = backend.get_command_permissions(guild_id, command_id)
    # Discord 404s when a command's permissions are unchanged from the guild
    # default (i.e. never customised) — Pycord surfaces that as NotFound.
    if permissions is None:
        raise errors.unknown_command_permissions()
    return {
        "id": str(command_id),
        "application_id": ctx.args["application_id"],
        "guild_id": str(guild_id),
        "permissions": list(permissions),
    }


@route("GET", "/applications/{application_id}/guilds/{guild_id}/commands/permissions")
def get_guild_command_permissions(ctx: RequestContext) -> Any:
    guild_id = ctx.int_arg("guild_id")
    ctx.backend.get_guild(guild_id)
    return [
        {
            "id": str(command_id),
            "application_id": str(ctx.backend.application_id),
            "guild_id": str(guild_id),
            "permissions": list(permissions),
        }
        for (stored_guild_id, command_id), permissions in ctx.backend.command_permissions.items()
        if stored_guild_id == guild_id
    ]


@route("PUT", "/applications/{application_id}/guilds/{guild_id}/commands/{command_id}/permissions")
def edit_command_permissions(ctx: RequestContext) -> Any:
    guild_id, command_id = ctx.int_arg("guild_id"), ctx.int_arg("command_id")
    ctx.backend.get_guild(guild_id)
    if not isinstance(ctx.json, Mapping):
        raise errors.invalid_form_body("Command permissions must contain a permissions array")
    payload = ctx.fields("permissions")
    if not isinstance(payload.get("permissions"), list):
        raise errors.invalid_form_body("Command permissions must contain a permissions array")
    try:
        ctx.backend.get_command(guild_id, command_id)
    except errors.BackendError:
        ctx.backend.get_command(None, command_id)
    if len(payload["permissions"]) > 100:
        raise errors.invalid_form_body("Command permissions may contain at most 100 entries")
    normalized = []
    for item in payload["permissions"]:
        if not isinstance(item, Mapping) or not isinstance(item.get("id"), (str, int)):
            raise errors.invalid_form_body("Each permission entry requires an id, type, and permission")
        if item.get("type") not in (1, 2, 3) or not isinstance(item.get("permission"), bool):
            raise errors.invalid_form_body(
                "Each permission entry requires a valid type and boolean permission"
            )
        normalized.append({"id": str(item["id"]), "type": item["type"], "permission": item["permission"]})
    ctx.backend.set_command_permissions(guild_id, command_id, normalized)
    return {
        "id": str(command_id),
        "application_id": str(ctx.backend.application_id),
        "guild_id": str(guild_id),
        "permissions": normalized,
    }
