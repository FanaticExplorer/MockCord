"""Invite routes: create/list, fetch/delete, and target-user CSV management."""

from __future__ import annotations

from typing import Any

from ...backend import errors, serializers
from ...backend.models import Invite
from ...backend.ops.invites import parse_target_users_csv
from ..router import RequestContext, route


def _require_target_users_read(ctx: RequestContext, invite: Invite) -> None:
    if invite.inviter_id == ctx.backend.bot_user.id:
        return
    ctx.require_any_guild_permissions(invite.guild_id, "manage_guild", "view_audit_log")


def _require_target_users_write(ctx: RequestContext, invite: Invite) -> None:
    if invite.inviter_id == ctx.backend.bot_user.id:
        return
    ctx.require_guild_permissions(invite.guild_id, "manage_guild")


@route("POST", "/channels/{channel_id}/invites")
def create_invite(ctx: RequestContext) -> Any:
    backend = ctx.backend
    channel = ctx.require_channel_permissions(ctx.int_arg("channel_id"), "create_instant_invite")
    # Pycord always sends ``unique``; we always mint a unique code, so it is
    # accepted and discarded. target_type/target_*/flags are unmodelled and so
    # fail loudly rather than being silently dropped.
    body = ctx.fields("max_uses", "max_age", "temporary", ignore=("unique",))
    target_users = None
    if len(ctx.files) > 1:
        raise errors.invalid_form_body("target_users_file: Only one file may be uploaded")
    if ctx.files:
        # The community-invite guide also requires MANAGE_GUILD for targeted
        # invites created with target_users_file.
        if channel.guild_id is None:
            raise errors.cannot_execute_on_channel_type()
        ctx.require_guild_permissions(channel.guild_id, "manage_guild")
        target_users = parse_target_users_csv(ctx.files[0].fp.read())
    invite = backend.create_invite(
        channel.id,
        backend.bot_user.id,
        max_uses=int(body.get("max_uses", 0)),
        max_age=int(body.get("max_age", 86400)),
        temporary=bool(body.get("temporary", False)),
        target_users=target_users,
    )
    return serializers.invite_payload(backend, invite)


@route("GET", "/channels/{channel_id}/invites")
def channel_invites(ctx: RequestContext) -> Any:
    backend = ctx.backend
    channel = ctx.require_channel_permissions(ctx.int_arg("channel_id"), "manage_channels")
    return [
        serializers.invite_payload(backend, inv)
        for inv in backend.invites.values()
        if inv.channel_id == channel.id
    ]


@route("GET", "/guilds/{guild_id}/invites")
def guild_invites(ctx: RequestContext) -> Any:
    backend = ctx.backend
    guild_id = ctx.int_arg("guild_id")
    ctx.require_guild_permissions(guild_id, "manage_guild")
    return [
        serializers.invite_payload(backend, inv)
        for inv in backend.invites.values()
        if inv.guild_id == guild_id
    ]


@route("GET", "/invites/{code}")
def get_invite(ctx: RequestContext) -> Any:
    return serializers.invite_payload(ctx.backend, ctx.backend.get_invite(ctx.args["code"]))


@route("DELETE", "/invites/{code}")
def delete_invite(ctx: RequestContext) -> Any:
    backend = ctx.backend
    invite = backend.get_invite(ctx.args["code"])
    ctx.require_channel_permissions(invite.channel_id, "manage_channels")
    backend.delete_invite(invite.code)
    return serializers.invite_payload(backend, invite, with_inviter=False)


@route("GET", "/invites/{code}/target-users")
def get_invite_target_users(ctx: RequestContext) -> Any:
    backend = ctx.backend
    invite = backend.get_invite(ctx.args["code"])
    _require_target_users_read(ctx, invite)
    if invite.target_users is None:
        raise errors.unknown_invite_target_users()
    if invite.target_users_job is not None and invite.target_users_job.status == 1:
        raise errors.invite_target_users_not_processed()
    return serializers.invite_target_users_csv(invite.target_users)


@route("PUT", "/invites/{code}/target-users")
def update_invite_target_users(ctx: RequestContext) -> Any:
    backend = ctx.backend
    invite = backend.get_invite(ctx.args["code"])
    _require_target_users_write(ctx, invite)
    # The endpoint takes only the multipart target_users_file field. Routing an
    # empty body through the honesty layer still exposes any unexpected body
    # key loudly, and keeps the write-route honesty inventory complete.
    ctx.fields()
    if len(ctx.files) != 1:
        detail = (
            "target_users_file: This field is required"
            if not ctx.files
            else "target_users_file: Only one file may be uploaded"
        )
        raise errors.invalid_form_body(detail)
    user_ids = parse_target_users_csv(ctx.files[0].fp.read())
    backend.update_invite_target_users(invite.code, user_ids)
    return None


@route("GET", "/invites/{code}/target-users/job-status")
def get_invite_target_users_job_status(ctx: RequestContext) -> Any:
    backend = ctx.backend
    invite = backend.get_invite(ctx.args["code"])
    _require_target_users_read(ctx, invite)
    job = invite.target_users_job
    if job is None:
        raise errors.unknown_invite_target_users_job()
    return serializers.invite_target_users_job_payload(job)
