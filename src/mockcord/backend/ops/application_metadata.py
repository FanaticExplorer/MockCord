"""Application-scoped settings and role connection metadata state."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..._payload import detach
from .. import errors
from ..models import Application
from .base import BackendBase


class ApplicationMetadataMixin(BackendBase):
    def edit_application(self, changes: Mapping[str, Any]) -> Application:
        allowed = {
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
        }
        if changes.keys() - allowed:
            raise errors.invalid_form_body("Unknown application field")
        for attr, value in changes.items():
            setattr(self.application, attr, value)
        return self.application

    def get_application_role_connection_metadata(self) -> list[dict[str, Any]]:
        return detach(self.application_role_connection_metadata)

    def replace_application_role_connection_metadata(
        self, records: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        self.application_role_connection_metadata = detach(records)
        return self.get_application_role_connection_metadata()
