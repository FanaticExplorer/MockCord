from __future__ import annotations

from dataclasses import dataclass


@dataclass
class IntegrationAccount:
    id: str
    name: str


@dataclass
class IntegrationApplication:
    id: int
    name: str
    icon: str | None = None
    description: str = ""
    summary: str = ""
    bot_id: int | None = None


@dataclass
class Integration:
    id: int
    guild_id: int
    name: str
    type: str
    enabled: bool
    account: IntegrationAccount
    user_id: int | None = None
    application: IntegrationApplication | None = None
    scopes: list[str] | None = None
    syncing: bool | None = None
    role_id: int | None = None
    enable_emoticons: bool | None = None
    expire_behavior: int | None = None
    expire_grace_period: int | None = None
    synced_at: str | None = None
    subscriber_count: int | None = None
    revoked: bool | None = None
