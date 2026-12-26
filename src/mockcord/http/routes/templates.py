"""Guild template routes and their snapshot lifecycle."""

from __future__ import annotations

from typing import Any

from ...backend import errors, serializers
from ..router import RequestContext, route


def _template_name(value: Any) -> str:
    if not isinstance(value, str):
        raise errors.invalid_form_body("name must be a string")
    if not 1 <= len(value) <= 100:
        raise errors.invalid_form_body("name must be 1-100 characters")
    return value


def _template_description(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise errors.invalid_form_body("description must be a string or null")
    if len(value) > 120:
        raise errors.invalid_form_body("description must be 0-120 characters")
    return value


@route("GET", "/guilds/templates/{code}")
def get_guild_template(ctx: RequestContext) -> Any:
    template = ctx.backend.get_guild_template(ctx.args["code"])
    return serializers.guild_template_payload(ctx.backend, template)


@route("GET", "/guilds/{guild_id}/templates")
def list_guild_templates(ctx: RequestContext) -> Any:
    backend = ctx.backend
    guild_id = ctx.int_arg("guild_id")
    ctx.require_guild_permissions(guild_id, "manage_guild")
    return [
        serializers.guild_template_payload(backend, template)
        for template in backend.list_guild_templates(guild_id)
    ]


@route("POST", "/guilds/{guild_id}/templates")
def create_guild_template(ctx: RequestContext) -> Any:
    backend = ctx.backend
    guild_id = ctx.int_arg("guild_id")
    ctx.require_guild_permissions(guild_id, "manage_guild")
    body = ctx.fields("name", "description")
    if "name" not in body:
        raise errors.invalid_form_body("name: This field is required")
    template = backend.create_guild_template(
        guild_id,
        name=_template_name(body["name"]),
        description=_template_description(body.get("description")),
        creator_id=backend.bot_user.id,
    )
    return serializers.guild_template_payload(backend, template)


@route("PUT", "/guilds/{guild_id}/templates/{code}")
def sync_guild_template(ctx: RequestContext) -> Any:
    backend = ctx.backend
    guild_id = ctx.int_arg("guild_id")
    ctx.require_guild_permissions(guild_id, "manage_guild")
    ctx.fields()
    template = backend.sync_guild_template(guild_id, ctx.args["code"])
    return serializers.guild_template_payload(backend, template)


@route("PATCH", "/guilds/{guild_id}/templates/{code}")
def edit_guild_template(ctx: RequestContext) -> Any:
    backend = ctx.backend
    guild_id = ctx.int_arg("guild_id")
    ctx.require_guild_permissions(guild_id, "manage_guild")
    body = ctx.fields("name", "description")
    changes: dict[str, Any] = {}
    if "name" in body:
        changes["name"] = _template_name(body["name"])
    if "description" in body:
        changes["description"] = _template_description(body["description"])
    template = backend.edit_guild_template(guild_id, ctx.args["code"], changes)
    return serializers.guild_template_payload(backend, template)


@route("DELETE", "/guilds/{guild_id}/templates/{code}")
def delete_guild_template(ctx: RequestContext) -> Any:
    backend = ctx.backend
    guild_id = ctx.int_arg("guild_id")
    ctx.require_guild_permissions(guild_id, "manage_guild")
    template = backend.delete_guild_template(guild_id, ctx.args["code"])
    return serializers.guild_template_payload(backend, template)
