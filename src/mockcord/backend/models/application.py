from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class InstallParams:
    scopes: list[str] = field(default_factory=list)
    permissions: str = "0"


@dataclass
class IntegrationTypeConfig:
    oauth2_install_params: InstallParams | None = None


@dataclass
class Application:
    id: int
    description: str = ""
    icon: str | None = None
    cover_image: str | None = None
    terms_of_service_url: str | None = None
    privacy_policy_url: str | None = None
    flags: int = 0
    tags: list[str] = field(default_factory=list)
    interactions_endpoint_url: str | None = None
    role_connections_verification_url: str | None = None
    install_params: InstallParams | None = None
    custom_install_url: str | None = None
    integration_types_config: dict[str, IntegrationTypeConfig] | None = None
    event_webhooks_url: str | None = None
    event_webhooks_status: int = 1
    event_webhooks_types: list[str] | None = None
