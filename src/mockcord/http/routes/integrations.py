"""Guild integration listing and deletion routes."""

from __future__ import annotations

from typing import Any

from ...backend import serializers
from ...enums import AuditLogAction
from ..router import RequestContext, route


@route("GET", "/guilds/{guild_id}/integrations")
def list_guild_integrations(ctx: RequestContext) -> Any:
    backend = ctx.backend
    guild_id = ctx.int_arg("guild_id")
    ctx.require_guild_permissions(guild_id, "manage_guild")
    return [
        serializers.integration_payload(backend, integration)
        for integration in backend.list_integrations(guild_id)
    ]


@route("DELETE", "/guilds/{guild_id}/integrations/{integration_id}")
def delete_guild_integration(ctx: RequestContext) -> None:
    backend = ctx.backend
    guild_id = ctx.int_arg("guild_id")
    ctx.require_guild_permissions(guild_id, "manage_guild")
    integration = backend.delete_integration(guild_id, ctx.int_arg("integration_id"))
    backend.record_audit_log(
        guild_id,
        AuditLogAction.INTEGRATION_DELETE,
        target_id=integration.id,
        integrations=[serializers.integration_partial_payload(integration)],
        reason=ctx.reason,
    )
