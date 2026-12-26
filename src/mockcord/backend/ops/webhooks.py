"""Webhooks."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .. import errors
from ..models import User, Webhook
from .base import BackendBase


class WebhookMixin(BackendBase):
    def _validate_webhook_integration(self, guild_id: int | None, integration_id: int | None) -> int | None:
        if integration_id is None:
            return None
        if isinstance(integration_id, bool) or not isinstance(integration_id, int) or integration_id <= 0:
            raise errors.SetupError("webhook integration_id must be a positive integration id")
        if guild_id is None:
            raise errors.SetupError("a webhook outside a guild cannot belong to an integration")
        guild = self.guilds.get(guild_id)
        if guild is None or integration_id not in guild.integrations:
            raise errors.SetupError("webhook integration must belong to the same guild")
        return integration_id

    def create_webhook(
        self,
        channel_id: int,
        name: str,
        creator_id: int,
        *,
        integration_id: int | None = None,
    ) -> Webhook:
        channel = self.get_channel(channel_id)
        integration_id = self._validate_webhook_integration(channel.guild_id, integration_id)
        webhook_id = self.snowflake()
        # A webhook authors its own messages: on real Discord the message's
        # author.id equals the webhook id. Register the authoring bot user under
        # that same id so provenance checks like ``author.id == webhook_id`` hold.
        webhook_user = User(id=webhook_id, name=name, bot=True)
        self.users[webhook_id] = webhook_user
        webhook = Webhook(
            id=webhook_id,
            token=f"mockcord_webhook_{webhook_id}",
            channel_id=channel_id,
            guild_id=channel.guild_id,
            name=name,
            creator_id=creator_id,
            webhook_user_id=webhook_id,
            integration_id=integration_id,
        )
        self.webhooks[webhook.id] = webhook
        self.webhook_tokens[webhook.token] = webhook.id
        return webhook

    def get_webhook(self, webhook_id: int) -> Webhook:
        webhook = self.webhooks.get(webhook_id)
        if webhook is None:
            raise errors.unknown_webhook()
        return webhook

    def edit_webhook(self, webhook_id: int, changes: Mapping[str, Any]) -> Webhook:
        """Edit a webhook's name and/or channel, announcing WEBHOOKS_UPDATE."""
        webhook = self.get_webhook(webhook_id)
        if changes.get("name") is not None:
            webhook.name = changes["name"]
        if changes.get("channel_id") is not None:
            webhook.channel_id = int(changes["channel_id"])
        self._emit_webhooks_update(webhook.channel_id)
        return webhook

    def link_webhook_integration(self, webhook_id: int, integration_id: int) -> Webhook:
        """Explicitly link an existing fixture webhook to a same-guild integration."""
        webhook = self.get_webhook(webhook_id)
        channel = self.channels.get(webhook.channel_id)
        if channel is None or channel.guild_id != webhook.guild_id:
            raise errors.SetupError("webhook channel must belong to the webhook's guild")
        resolved = self._validate_webhook_integration(webhook.guild_id, integration_id)
        if resolved is None:
            raise errors.SetupError("webhook integration_id must be a positive integration id")
        if webhook.integration_id is not None and webhook.integration_id != resolved:
            raise errors.SetupError("webhook is already linked to a different integration")
        webhook.integration_id = resolved
        return webhook

    def delete_webhook(self, webhook_id: int) -> None:
        webhook = self.get_webhook(webhook_id)
        del self.webhooks[webhook_id]
        self.webhook_tokens.pop(webhook.token, None)
        self._emit_webhooks_update(webhook.channel_id)

    def _emit_webhooks_update(self, channel_id: int) -> None:
        channel = self.get_channel(channel_id)
        payload: dict[str, Any] = {"channel_id": str(channel_id)}
        if channel.guild_id is not None:
            payload["guild_id"] = str(channel.guild_id)
        self.emit("WEBHOOKS_UPDATE", payload)
