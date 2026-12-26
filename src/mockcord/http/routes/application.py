"""Application/user-level routes: identity, application info, DM channels."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlparse

from ...backend import errors, serializers
from ...backend.models import InstallParams, IntegrationTypeConfig
from ..router import RequestContext, route

_ROLE_CONNECTION_METADATA_FIELDS = (
    "type",
    "key",
    "name",
    "name_localizations",
    "description",
    "description_localizations",
)
_ROLE_CONNECTION_METADATA_TYPES = frozenset(range(1, 9))
_APPLICATION_EDITABLE_FIELDS = (
    "description",
    "terms_of_service_url",
    "privacy_policy_url",
    "flags",
    "tags",
    "interactions_endpoint_url",
    "role_connections_verification_url",
    "install_params",
    "custom_install_url",
    "integration_types_config",
    "event_webhooks_url",
    "event_webhooks_status",
    "event_webhooks_types",
)
_APPLICATION_REJECTED_FIELDS = {
    "icon": (
        "Application icon image data is not modeled by mockcord; icon is rejected rather than silently "
        "discarded."
    ),
    "cover_image": (
        "Application cover image data is not modeled by mockcord; cover_image is rejected rather than "
        "silently discarded."
    ),
}
# https://docs.discord.com/developers/resources/application#edit-current-application
_APPLICATION_EDITABLE_FLAGS = (1 << 13) | (1 << 15) | (1 << 19)
# https://docs.discord.com/developers/events/webhook-events#event-types
_APPLICATION_EVENT_WEBHOOK_TYPES = frozenset(
    {
        "APPLICATION_AUTHORIZED",
        "APPLICATION_DEAUTHORIZED",
        "ENTITLEMENT_CREATE",
        "ENTITLEMENT_UPDATE",
        "ENTITLEMENT_DELETE",
        "QUEST_USER_ENROLLMENT",
        "LOBBY_MESSAGE_CREATE",
        "LOBBY_MESSAGE_UPDATE",
        "LOBBY_MESSAGE_DELETE",
        "GAME_DIRECT_MESSAGE_CREATE",
        "GAME_DIRECT_MESSAGE_UPDATE",
        "GAME_DIRECT_MESSAGE_DELETE",
    }
)
# https://docs.discord.com/developers/reference#locales
_LOCALES = frozenset(
    {
        "id",
        "da",
        "de",
        "en-GB",
        "en-US",
        "es-ES",
        "es-419",
        "fr",
        "hr",
        "it",
        "lt",
        "hu",
        "nl",
        "no",
        "pl",
        "pt-BR",
        "ro",
        "fi",
        "sv-SE",
        "vi",
        "tr",
        "cs",
        "el",
        "bg",
        "ru",
        "uk",
        "hi",
        "th",
        "zh-CN",
        "ja",
        "zh-TW",
        "ko",
    }
)


def _application(ctx: RequestContext) -> None:
    if ctx.int_arg("application_id") != ctx.backend.application_id:
        raise errors.BackendError(404, 10002, "Unknown Application")


def _localizations(value: Any, field: str, limit: int) -> dict[str, str]:
    if not isinstance(value, Mapping):
        raise errors.invalid_form_body(f"{field} must be a dictionary")
    localizations: dict[str, str] = {}
    for locale, text in value.items():
        if locale not in _LOCALES:
            raise errors.invalid_form_body(f"{field} contains an unsupported locale")
        localizations[locale] = _bounded_string(text, f"{field}.{locale}", limit)
    return localizations


def _bounded_string(value: Any, field: str, limit: int) -> str:
    if not isinstance(value, str) or not 1 <= len(value) <= limit:
        raise errors.invalid_form_body(f"{field} must be a string of 1-{limit} characters")
    return value


def _application_url(value: Any, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise errors.invalid_form_body(f"{field} must be a string or null")
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise errors.invalid_form_body(f"{field} must be an absolute http(s) URL")
    return value


def _application_install_params(ctx: RequestContext, value: Any, field: str) -> InstallParams | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise errors.invalid_form_body(f"{field} must be an object or null")
    body = ctx.fields("scopes", "permissions", body=value)
    missing = [key for key in ("scopes", "permissions") if key not in body]
    if missing:
        raise errors.invalid_form_body(f"{field} requires scopes and permissions")
    scopes = body["scopes"]
    if not isinstance(scopes, list) or any(not isinstance(scope, str) for scope in scopes):
        raise errors.invalid_form_body(f"{field}.scopes must be an array of strings")
    permissions = body["permissions"]
    if isinstance(permissions, bool):
        raise errors.invalid_form_body(f"{field}.permissions must be a permission bitfield")
    if isinstance(permissions, int):
        if permissions < 0:
            raise errors.invalid_form_body(f"{field}.permissions must be a permission bitfield")
        normalized = str(permissions)
    elif isinstance(permissions, str) and permissions.isdigit():
        normalized = str(int(permissions))
    else:
        raise errors.invalid_form_body(f"{field}.permissions must be a permission bitfield")
    return InstallParams(scopes=list(scopes), permissions=normalized)


def _application_integration_types_config(
    ctx: RequestContext, value: Any
) -> dict[str, IntegrationTypeConfig | None]:
    if not isinstance(value, Mapping):
        raise errors.invalid_form_body("integration_types_config must be an object or null")
    parsed: dict[str, IntegrationTypeConfig | None] = {}
    for raw_key, raw_context in value.items():
        if isinstance(raw_key, bool):
            raise errors.invalid_form_body(
                "integration_types_config contains an unsupported integration type"
            )
        if raw_key in (0, "0"):
            key = "0"
        elif raw_key in (1, "1"):
            key = "1"
        else:
            raise errors.invalid_form_body(
                "integration_types_config contains an unsupported integration type"
            )
        if raw_context is None:
            parsed[key] = None
            continue
        if not isinstance(raw_context, Mapping):
            raise errors.invalid_form_body(f"integration_types_config.{key} must be an object or null")
        context_body = ctx.fields("oauth2_install_params", body=raw_context)
        params = None
        if "oauth2_install_params" in context_body:
            params = _application_install_params(
                ctx,
                context_body["oauth2_install_params"],
                f"integration_types_config.{key}.oauth2_install_params",
            )
        parsed[key] = IntegrationTypeConfig(params)
    return parsed


def _role_connection_metadata_record(ctx: RequestContext, payload: Mapping[str, Any]) -> dict[str, Any]:
    body = ctx.fields(*_ROLE_CONNECTION_METADATA_FIELDS, body=dict(payload))
    missing = [field for field in ("type", "key", "name", "description") if field not in body]
    if missing:
        raise errors.invalid_form_body(f"required role connection metadata fields: {', '.join(missing)}")
    metadata_type = body["type"]
    if (
        isinstance(metadata_type, bool)
        or not isinstance(metadata_type, int)
        or metadata_type not in _ROLE_CONNECTION_METADATA_TYPES
    ):
        raise errors.invalid_form_body("type must be one of 1-8")
    key = body["key"]
    if not isinstance(key, str) or not 1 <= len(key) <= 50 or re.fullmatch(r"[a-z0-9_]+", key) is None:
        raise errors.invalid_form_body("key must be 1-50 characters containing only a-z, 0-9, or _")
    record: dict[str, Any] = {
        "type": metadata_type,
        "key": key,
        "name": _bounded_string(body["name"], "name", 100),
        "description": _bounded_string(body["description"], "description", 200),
    }
    if "name_localizations" in body:
        record["name_localizations"] = _localizations(body["name_localizations"], "name_localizations", 100)
    if "description_localizations" in body:
        record["description_localizations"] = _localizations(
            body["description_localizations"], "description_localizations", 200
        )
    return record


@route("GET", "/users/@me")
def me(ctx: RequestContext) -> Any:
    return dict(serializers.user_payload(ctx.backend.bot_user))


@route("GET", "/users/{user_id}")
def get_user(ctx: RequestContext) -> Any:
    return dict(serializers.user_payload(ctx.backend.get_user(ctx.int_arg("user_id"))))


@route("PATCH", "/users/@me")
def edit_profile(ctx: RequestContext) -> Any:
    # The bot editing its own account (``Client.user.edit``) — in practice the
    # username. avatar/banner are CDN images mockcord does not model, so they fail
    # loudly via ctx.fields rather than being silently dropped.
    backend = ctx.backend
    body = ctx.fields("username")
    if "username" in body:
        backend.edit_bot_profile(body["username"])
    return dict(serializers.user_payload(backend.bot_user))


@route("GET", "/users/@me/guilds")
def get_guilds(ctx: RequestContext) -> Any:
    # ``Client.fetch_guilds`` pages with ``before``/``after`` cursors over an
    # ascending-by-id list (its default after-strategy walks ``data[-1]`` upward,
    # the before-strategy walks ``data[0]`` downward — both consume ascending
    # order). mockcord worlds are small, so one batch usually returns them all.
    backend = ctx.backend
    limit = int(ctx.params.get("limit", 200))
    guilds = sorted(backend.guilds.values(), key=lambda g: g.id)
    if "before" in ctx.params:
        guilds = [g for g in guilds if g.id < int(ctx.params["before"])]
    if "after" in ctx.params:
        guilds = [g for g in guilds if g.id > int(ctx.params["after"])]
    return [dict(serializers.guild_create_payload(backend, g)) for g in guilds[:limit]]


@route("DELETE", "/users/@me/guilds/{guild_id}")
def leave_guild(ctx: RequestContext) -> Any:
    ctx.backend.remove_guild(ctx.int_arg("guild_id"))


@route("GET", "/oauth2/applications/@me")
def application_info(ctx: RequestContext) -> Any:
    backend = ctx.backend
    return serializers.application_payload(backend, backend.application)


@route("PATCH", "/applications/@me")
def edit_current_application(ctx: RequestContext) -> Any:
    backend = ctx.backend
    body = ctx.fields(*_APPLICATION_EDITABLE_FIELDS, reject=_APPLICATION_REJECTED_FIELDS)
    changes: dict[str, Any] = {}
    if "description" in body:
        description = body["description"]
        if description is not None and not isinstance(description, str):
            raise errors.invalid_form_body("description must be a string or null")
        changes["description"] = description or ""
    if "tags" in body:
        tags = body["tags"]
        if tags is None:
            changes["tags"] = []
        else:
            if not isinstance(tags, list) or any(not isinstance(tag, str) for tag in tags):
                raise errors.invalid_form_body("tags must be an array of strings")
            if len(tags) > 5:
                raise errors.invalid_form_body("tags cannot contain more than 5 entries")
            if any(len(tag) > 20 for tag in tags):
                raise errors.invalid_form_body("tags entries cannot exceed 20 characters")
            changes["tags"] = list(tags)
    for key in (
        "terms_of_service_url",
        "privacy_policy_url",
        "interactions_endpoint_url",
        "role_connections_verification_url",
        "custom_install_url",
        "event_webhooks_url",
    ):
        if key in body:
            changes[key] = _application_url(body[key], key)
    if "install_params" in body:
        changes["install_params"] = _application_install_params(ctx, body["install_params"], "install_params")
    if "integration_types_config" in body:
        raw_config = body["integration_types_config"]
        if raw_config is None:
            changes["integration_types_config"] = None
        else:
            parsed = _application_integration_types_config(ctx, raw_config)
            merged = dict(backend.application.integration_types_config or {})
            for key, context in parsed.items():
                if context is None:
                    merged.pop(key, None)
                else:
                    merged[key] = context
            changes["integration_types_config"] = merged
    if "flags" in body:
        flags = body["flags"]
        if flags is None:
            changes["flags"] = backend.application.flags & ~_APPLICATION_EDITABLE_FLAGS
        else:
            if isinstance(flags, bool) or not isinstance(flags, int) or flags < 0:
                raise errors.invalid_form_body("flags must be an integer or null")
            if flags & ~_APPLICATION_EDITABLE_FLAGS:
                raise errors.invalid_form_body(
                    "flags may only update GATEWAY_PRESENCE_LIMITED, "
                    "GATEWAY_GUILD_MEMBERS_LIMITED, and GATEWAY_MESSAGE_CONTENT_LIMITED"
                )
            changes["flags"] = (backend.application.flags & ~_APPLICATION_EDITABLE_FLAGS) | flags
    if "event_webhooks_status" in body:
        status = body["event_webhooks_status"]
        if isinstance(status, bool) or not isinstance(status, int) or status not in (1, 2):
            raise errors.invalid_form_body("event_webhooks_status must be 1 (disabled) or 2 (enabled)")
        changes["event_webhooks_status"] = status
    if "event_webhooks_types" in body:
        types = body["event_webhooks_types"]
        if types is None:
            changes["event_webhooks_types"] = None
        else:
            if not isinstance(types, list) or any(not isinstance(item, str) for item in types):
                raise errors.invalid_form_body("event_webhooks_types must be an array of strings or null")
            if any(item not in _APPLICATION_EVENT_WEBHOOK_TYPES for item in types):
                raise errors.invalid_form_body(
                    "event_webhooks_types contains an unsupported webhook event type"
                )
            changes["event_webhooks_types"] = list(types)
    application = backend.edit_application(changes)
    return serializers.application_payload(backend, application)


@route("GET", "/applications/{application_id}/emojis")
def list_application_emojis(ctx: RequestContext) -> Any:
    backend = ctx.backend
    return {
        "items": [serializers.guild_emoji_payload(backend, e) for e in backend.application_emojis.values()]
    }


@route("POST", "/applications/{application_id}/emojis")
def create_application_emoji(ctx: RequestContext) -> Any:
    backend = ctx.backend
    # image (CDN bytes) is accepted and discarded.
    body = ctx.fields("name", ignore=("image",))
    emoji = backend.create_application_emoji(body["name"])
    return serializers.guild_emoji_payload(backend, emoji)


@route("GET", "/applications/{application_id}/emojis/{emoji_id}")
def get_application_emoji(ctx: RequestContext) -> Any:
    backend = ctx.backend
    return serializers.guild_emoji_payload(backend, backend.get_application_emoji(ctx.int_arg("emoji_id")))


@route("PATCH", "/applications/{application_id}/emojis/{emoji_id}")
def edit_application_emoji(ctx: RequestContext) -> Any:
    backend = ctx.backend
    emoji = backend.edit_application_emoji(ctx.int_arg("emoji_id"), ctx.fields("name").get("name"))
    return serializers.guild_emoji_payload(backend, emoji)


@route("DELETE", "/applications/{application_id}/emojis/{emoji_id}")
def delete_application_emoji(ctx: RequestContext) -> Any:
    ctx.backend.delete_application_emoji(ctx.int_arg("emoji_id"))


@route("GET", "/applications/{application_id}/role-connections/metadata")
def get_role_connection_metadata(ctx: RequestContext) -> Any:
    _application(ctx)
    return ctx.backend.get_application_role_connection_metadata()


@route("PUT", "/applications/{application_id}/role-connections/metadata")
def update_role_connection_metadata(ctx: RequestContext) -> Any:
    _application(ctx)
    if not isinstance(ctx.json, list):
        ctx.list_fields(*_ROLE_CONNECTION_METADATA_FIELDS)
        raise errors.invalid_form_body("Role connection metadata must be an array")
    if len(ctx.json) > 5:
        raise errors.invalid_form_body("An application can have at most 5 role connection metadata records")
    for payload in ctx.json:
        if not isinstance(payload, Mapping):
            raise errors.invalid_form_body("Each role connection metadata record must be an object")
    records = [
        _role_connection_metadata_record(ctx, payload)
        for payload in ctx.list_fields(*_ROLE_CONNECTION_METADATA_FIELDS)
    ]
    return ctx.backend.replace_application_role_connection_metadata(records)


@route("POST", "/users/@me/channels")
def create_dm(ctx: RequestContext) -> Any:
    # Real Discord happily opens the DM channel even for a bot recipient; the
    # 50007 only surfaces when a message is actually sent (see send_message).
    recipient_id = int(ctx.fields("recipient_id")["recipient_id"])
    ctx.backend.get_user(recipient_id)
    channel = ctx.backend.get_dm_channel(recipient_id)
    return dict(serializers.channel_payload(ctx.backend, channel))
