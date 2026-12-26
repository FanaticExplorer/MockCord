"""Explicit fixture-seeded guild integrations and deletion."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any, cast

from .. import errors
from ..models import Integration, IntegrationAccount, IntegrationApplication
from .base import BackendBase

if TYPE_CHECKING:
    from ..state import Backend

MAX_INTEGRATIONS = 50
_INTEGRATION_TYPES = frozenset({"discord", "twitch", "youtube", "guild_subscription"})
_STREAM_TYPES = frozenset({"twitch", "youtube"})
_STREAM_REQUIRED = (
    "syncing",
    "enable_emoticons",
    "expire_behavior",
    "expire_grace_period",
    "synced_at",
    "subscriber_count",
    "revoked",
)
_STREAM_FIELDS = ("role_id", *_STREAM_REQUIRED)


def _fixture_string(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise errors.SetupError(f"{label} must be a non-empty string")
    return value


def _fixture_bool(value: Any, label: str) -> bool:
    if not isinstance(value, bool):
        raise errors.SetupError(f"{label} must be a boolean")
    return value


def _fixture_int(value: Any, label: str, *, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        comparator = "positive" if minimum == 1 else f"at least {minimum}"
        raise errors.SetupError(f"{label} must be an integer {comparator}")
    return value


def _fixture_synced_at(value: Any) -> str:
    text = _fixture_string(value, "synced_at")
    try:
        datetime.fromisoformat(text)
    except ValueError:
        raise errors.SetupError("synced_at must be an ISO 8601 timestamp") from None
    return text


class IntegrationMixin(BackendBase):
    def list_integrations(self, guild_id: int) -> list[Integration]:
        guild = self.get_guild(guild_id)
        return list(guild.integrations.values())[:MAX_INTEGRATIONS]

    def get_integration(self, guild_id: int, integration_id: int) -> Integration:
        guild = self.get_guild(guild_id)
        integration = guild.integrations.get(integration_id)
        if integration is None:
            raise errors.unknown_integration()
        return integration

    def seed_integration(
        self,
        guild_id: int,
        name: str,
        *,
        type: str,
        account_id: str,
        account_name: str,
        enabled: bool = True,
        id: int | None = None,
        user_id: int | None = None,
        scopes: list[str] | None = None,
        application: IntegrationApplication | None = None,
        syncing: bool | None = None,
        role_id: int | None = None,
        enable_emoticons: bool | None = None,
        expire_behavior: int | None = None,
        expire_grace_period: int | None = None,
        synced_at: str | None = None,
        subscriber_count: int | None = None,
        revoked: bool | None = None,
    ) -> Integration:
        """Store one explicit provider integration without emitting events."""
        guild = self.get_guild(guild_id)
        _fixture_string(name, "name")
        if not isinstance(type, str) or type not in _INTEGRATION_TYPES:
            allowed = ", ".join(sorted(_INTEGRATION_TYPES))
            raise errors.SetupError(f"type must be one of: {allowed}")
        _fixture_string(account_id, "account_id")
        _fixture_string(account_name, "account_name")
        _fixture_bool(enabled, "enabled")
        if user_id is not None:
            _fixture_int(user_id, "user_id", minimum=1)
            if user_id not in self.users:
                raise errors.SetupError("integration user must exist")
        normalized_scopes: list[str] | None = None
        if scopes is not None:
            if not isinstance(scopes, (list, tuple)):
                raise errors.SetupError("scopes must be a list of strings or None")
            normalized_scopes = []
            for scope in scopes:
                if not isinstance(scope, str) or not scope:
                    raise errors.SetupError("scopes must contain non-empty strings")
                normalized_scopes.append(scope)
        stream_values = {
            "syncing": syncing,
            "role_id": role_id,
            "enable_emoticons": enable_emoticons,
            "expire_behavior": expire_behavior,
            "expire_grace_period": expire_grace_period,
            "synced_at": synced_at,
            "subscriber_count": subscriber_count,
            "revoked": revoked,
        }
        if type == "discord":
            if application is None:
                raise errors.SetupError("discord integrations require application data")
            if any(value is not None for value in stream_values.values()):
                raise errors.SetupError("stream integration fields are not valid for discord integrations")
            _fixture_int(application.id, "application id", minimum=1)
            _fixture_string(application.name, "application name")
            if application.icon is not None and not isinstance(application.icon, str):
                raise errors.SetupError("application icon must be a string or None")
            if not isinstance(application.description, str):
                raise errors.SetupError("application description must be a string")
            if not isinstance(application.summary, str):
                raise errors.SetupError("application summary must be a string")
            if application.bot_id is not None:
                _fixture_int(application.bot_id, "application bot_id", minimum=1)
                if application.bot_id not in self.users:
                    raise errors.SetupError("application bot user must exist")
        elif type in _STREAM_TYPES:
            if application is not None:
                raise errors.SetupError("application data is only valid for discord integrations")
            missing = [field for field in _STREAM_REQUIRED if stream_values[field] is None]
            if missing:
                raise errors.SetupError(f"{type} integrations require {', '.join(missing)}")
            _fixture_bool(syncing, "syncing")
            _fixture_bool(enable_emoticons, "enable_emoticons")
            _fixture_int(expire_behavior, "expire_behavior")
            if expire_behavior not in (0, 1):
                raise errors.SetupError("expire_behavior must be 0 or 1")
            _fixture_int(expire_grace_period, "expire_grace_period")
            _fixture_synced_at(synced_at)
            _fixture_int(subscriber_count, "subscriber_count")
            _fixture_bool(revoked, "revoked")
            if role_id is not None:
                _fixture_int(role_id, "role_id", minimum=1)
                if role_id not in guild.roles:
                    raise errors.SetupError("integration role must belong to the guild")
        else:
            if application is not None:
                raise errors.SetupError("application data is only valid for discord integrations")
            if syncing is not None:
                _fixture_bool(syncing, "syncing")
            if enable_emoticons is not None:
                _fixture_bool(enable_emoticons, "enable_emoticons")
            if expire_behavior is not None:
                _fixture_int(expire_behavior, "expire_behavior")
                if expire_behavior not in (0, 1):
                    raise errors.SetupError("expire_behavior must be 0 or 1")
            if expire_grace_period is not None:
                _fixture_int(expire_grace_period, "expire_grace_period")
            if synced_at is not None:
                _fixture_synced_at(synced_at)
            if subscriber_count is not None:
                _fixture_int(subscriber_count, "subscriber_count")
            if revoked is not None:
                _fixture_bool(revoked, "revoked")
            if role_id is not None:
                _fixture_int(role_id, "role_id", minimum=1)
                if role_id not in guild.roles:
                    raise errors.SetupError("integration role must belong to the guild")
        integration_id = self.snowflake() if id is None else self.reserve_id(id)
        integration = Integration(
            id=integration_id,
            guild_id=guild_id,
            name=name,
            type=type,
            enabled=enabled,
            account=IntegrationAccount(id=account_id, name=account_name),
            user_id=user_id,
            application=application,
            scopes=normalized_scopes,
            syncing=syncing,
            role_id=role_id,
            enable_emoticons=enable_emoticons,
            expire_behavior=expire_behavior,
            expire_grace_period=expire_grace_period,
            synced_at=synced_at,
            subscriber_count=subscriber_count,
            revoked=revoked,
        )
        guild.integrations[integration_id] = integration
        return integration

    def delete_integration(self, guild_id: int, integration_id: int) -> Integration:
        backend = cast("Backend", self)
        guild = self.get_guild(guild_id)
        integration = guild.integrations.get(integration_id)
        if integration is None:
            raise errors.unknown_integration()
        if integration.type == "guild_subscription":
            raise errors.cannot_delete_guild_subscription_integration()
        associated_webhooks: list[tuple[Any, int | None]] = []
        for webhook in list(self.webhooks.values()):
            if webhook.integration_id != integration.id or webhook.guild_id != guild_id:
                continue
            channel = self.channels.get(webhook.channel_id)
            if channel is not None and channel.guild_id != guild_id:
                continue
            associated_webhooks.append((webhook, webhook.channel_id if channel is not None else None))
        bot_id: int | None = None
        if integration.type == "discord" and integration.application is not None:
            bot_id = integration.application.bot_id
        bot_member_id = bot_id if bot_id is not None and bot_id in guild.members else None

        for webhook, _channel_id in associated_webhooks:
            self.webhooks.pop(webhook.id, None)
            self.webhook_tokens.pop(webhook.token, None)
        for _webhook, channel_id in associated_webhooks:
            if channel_id is not None:
                backend._emit_webhooks_update(channel_id)
        if bot_member_id is not None:
            backend.remove_member(guild_id, bot_member_id)
        del guild.integrations[integration_id]
        event: dict[str, Any] = {"id": str(integration.id), "guild_id": str(guild_id)}
        if integration.application is not None:
            event["application_id"] = str(integration.application.id)
        self.emit("INTEGRATION_DELETE", event)
        self.emit("GUILD_INTEGRATIONS_UPDATE", {"guild_id": str(guild_id)})
        return integration
