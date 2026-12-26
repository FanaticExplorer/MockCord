"""Surface conformance: the documented Pycord-facing routes stay registered."""

from __future__ import annotations

from mockcord import parity


def test_documented_pycord_routes_are_registered():
    routes = set(parity.implemented_routes())
    expected = {
        ("POST", "/channels/{channel_id}/messages"),
        ("GET", "/guilds/{guild_id}/widget"),
        ("PATCH", "/guilds/{guild_id}/widget"),
        ("GET", "/guilds/{guild_id}/widget.json"),
        ("GET", "/guilds/{guild_id}/onboarding"),
        ("PUT", "/guilds/{guild_id}/onboarding"),
        ("GET", "/guilds/{guild_id}/integrations"),
        ("DELETE", "/guilds/{guild_id}/integrations/{integration_id}"),
        ("GET", "/invites/{code}/target-users"),
        ("PUT", "/invites/{code}/target-users"),
        ("GET", "/invites/{code}/target-users/job-status"),
        ("GET", "/skus/{sku_id}/subscriptions"),
        ("GET", "/skus/{sku_id}/subscriptions/{subscription_id}"),
        ("GET", "/oauth2/applications/@me"),
        ("PATCH", "/applications/@me"),
    }
    assert expected <= routes


def test_implemented_routes_are_unique_and_well_formed():
    routes = parity.implemented_routes()
    assert len(routes) == len(set(routes))
    for method, path in routes:
        assert method in {"GET", "POST", "PUT", "PATCH", "DELETE"}
        assert path.startswith("/")
