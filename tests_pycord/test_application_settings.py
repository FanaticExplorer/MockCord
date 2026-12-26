import discord
import pytest
from discord.http import Route

import mockcord

APPLICATION_EDIT_ROUTE = "/applications/@me"
APPLICATION_INFO_ROUTE = "/oauth2/applications/@me"


def _install_params(scopes, permissions="0"):
    return discord.AppInstallParams({"scopes": scopes, "permissions": permissions})


async def _raw_application(bot):
    return await bot.http.request(Route("GET", APPLICATION_INFO_ROUTE))


async def _patch_application(bot, payload, *, reason=None):
    return await bot.http.request(Route("PATCH", APPLICATION_EDIT_ROUTE), json=payload, reason=reason)


def _clear_payload():
    return {
        "description": None,
        "tags": None,
        "terms_of_service_url": None,
        "privacy_policy_url": None,
        "interactions_endpoint_url": None,
        "role_connections_verification_url": None,
        "custom_install_url": None,
        "event_webhooks_url": None,
        "event_webhooks_types": None,
        "install_params": None,
        "integration_types_config": None,
        "flags": None,
        "event_webhooks_status": 1,
    }


async def test_pycord_application_settings_initial_defaults_and_round_trip():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        info = await bot.application_info()
        assert info.id == env.backend.application_id
        assert info.name == env.bot.user.name
        assert info.description == ""
        assert info.icon is None
        assert info.cover_image is None
        assert info.bot_public is True
        assert info.bot_require_code_grant is False
        assert info.flags.value == 0
        assert info.tags == []
        assert info.terms_of_service_url is None
        assert info.privacy_policy_url is None
        assert info.interactions_endpoint_url is None
        assert info.role_connections_verification_url is None
        assert info.custom_install_url is None
        assert info.event_webhooks_url is None
        assert info.event_webhooks_status is discord.ApplicationEventWebhookStatus.disabled
        assert info.event_webhooks_types is None
        assert info.install_params is None
        assert info.integration_types_config is None

        events_before = [item for item in env.backend.transcript if item[0] == "GATEWAY"]
        edited = await info.edit(
            description="Test application",
            tags=["tools", "testing"],
            terms_of_service_url="https://example.com/terms",
            privacy_policy_url="https://example.com/privacy",
            interactions_endpoint_url="https://example.com/interactions",
            role_connections_verification_url="https://example.com/verify",
            custom_install_url="https://example.com/install",
            event_webhooks_url="https://example.com/events",
            event_webhooks_status=discord.ApplicationEventWebhookStatus.enabled,
            event_webhooks_types=["APPLICATION_AUTHORIZED", "ENTITLEMENT_CREATE"],
            install_params=_install_params(["bot", "applications.commands"], "2048"),
            integration_types_config=discord.IntegrationTypesConfig(
                guild=_install_params(["bot", "applications.commands"], "8"),
                user=_install_params(["applications.commands"], "0"),
            ),
            flags=discord.ApplicationFlags._from_value(1 << 19),
        )
        await env.settle()
        assert edited.id == info.id
        assert edited.description == "Test application"
        assert edited.tags == ["tools", "testing"]
        assert edited.terms_of_service_url == "https://example.com/terms"
        assert edited.privacy_policy_url == "https://example.com/privacy"
        assert edited.interactions_endpoint_url == "https://example.com/interactions"
        assert edited.role_connections_verification_url == "https://example.com/verify"
        assert edited.custom_install_url == "https://example.com/install"
        assert edited.event_webhooks_url == "https://example.com/events"
        assert edited.event_webhooks_status is discord.ApplicationEventWebhookStatus.enabled
        assert edited.event_webhooks_types == ["APPLICATION_AUTHORIZED", "ENTITLEMENT_CREATE"]
        assert edited.install_params is not None
        assert edited.install_params.scopes == ["bot", "applications.commands"]
        assert edited.install_params.permissions.value == 2048
        assert edited.integration_types_config is not None
        assert edited.integration_types_config.guild.scopes == ["bot", "applications.commands"]
        assert edited.integration_types_config.guild.permissions.value == 8
        assert edited.integration_types_config.user.scopes == ["applications.commands"]
        assert edited.integration_types_config.user.permissions.value == 0
        assert edited.flags.value == 1 << 19

        refetched = await bot.application_info()
        assert refetched.description == "Test application"
        assert refetched.tags == ["tools", "testing"]
        assert refetched.terms_of_service_url == "https://example.com/terms"
        assert refetched.privacy_policy_url == "https://example.com/privacy"
        assert refetched.interactions_endpoint_url == "https://example.com/interactions"
        assert refetched.role_connections_verification_url == "https://example.com/verify"
        assert refetched.custom_install_url == "https://example.com/install"
        assert refetched.event_webhooks_url == "https://example.com/events"
        assert refetched.event_webhooks_status is discord.ApplicationEventWebhookStatus.enabled
        assert refetched.event_webhooks_types == ["APPLICATION_AUTHORIZED", "ENTITLEMENT_CREATE"]
        assert refetched.install_params.scopes == ["bot", "applications.commands"]
        assert refetched.integration_types_config.guild.scopes == ["bot", "applications.commands"]
        assert refetched.flags.value == 1 << 19

        events_after = [item for item in env.backend.transcript if item[0] == "GATEWAY"]
        assert events_after == events_before

        raw = await _raw_application(bot)
        assert raw["description"] == "Test application"
        assert raw["tags"] == ["tools", "testing"]
        assert raw["install_params"] == {
            "scopes": ["bot", "applications.commands"],
            "permissions": "2048",
        }
        assert raw["integration_types_config"] == {
            "0": {
                "oauth2_install_params": {
                    "scopes": ["bot", "applications.commands"],
                    "permissions": "8",
                }
            },
            "1": {
                "oauth2_install_params": {
                    "scopes": ["applications.commands"],
                    "permissions": "0",
                }
            },
        }
        assert raw["flags"] == 1 << 19
        assert raw["event_webhooks_status"] == 2
        assert raw["event_webhooks_types"] == ["APPLICATION_AUTHORIZED", "ENTITLEMENT_CREATE"]


async def test_pycord_application_settings_partial_update_and_clearing():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        info = await bot.application_info()
        tags_input = ["first"]
        edited = await info.edit(
            description="first description",
            tags=tags_input,
            terms_of_service_url="https://example.com/terms",
            interactions_endpoint_url="https://example.com/interactions",
            install_params=_install_params(["bot"], "1"),
            integration_types_config=discord.IntegrationTypesConfig(guild=_install_params(["bot"], "1")),
            flags=discord.ApplicationFlags._from_value(1 << 13),
            event_webhooks_status=discord.ApplicationEventWebhookStatus.enabled,
            event_webhooks_types=["ENTITLEMENT_CREATE"],
        )
        tags_input.append("mutated input")
        await env.settle()

        edited.tags.append("mutated response")
        partial = await edited.edit(description="second description")
        await env.settle()
        assert partial.description == "second description"
        assert partial.tags == ["first"]
        assert partial.terms_of_service_url == "https://example.com/terms"
        assert partial.interactions_endpoint_url == "https://example.com/interactions"
        assert partial.install_params.scopes == ["bot"]
        assert partial.integration_types_config.guild.scopes == ["bot"]
        assert partial.flags.value == 1 << 13
        assert partial.event_webhooks_status is discord.ApplicationEventWebhookStatus.enabled
        assert partial.event_webhooks_types == ["ENTITLEMENT_CREATE"]

        empty = await _patch_application(bot, {})
        assert empty["description"] == "second description"
        assert empty["tags"] == ["first"]
        assert empty["terms_of_service_url"] == "https://example.com/terms"
        assert empty["flags"] == 1 << 13

        cleared = await _patch_application(bot, _clear_payload(), reason="clear settings")
        assert cleared["description"] == ""
        assert cleared["tags"] == []
        assert cleared["terms_of_service_url"] is None
        assert cleared["privacy_policy_url"] is None
        assert cleared["interactions_endpoint_url"] is None
        assert cleared["role_connections_verification_url"] is None
        assert cleared["custom_install_url"] is None
        assert cleared["event_webhooks_url"] is None
        assert cleared.get("event_webhooks_types") is None
        assert cleared["install_params"] is None
        assert cleared["integration_types_config"] is None
        assert cleared["flags"] == 0
        assert cleared["event_webhooks_status"] == 1

        refetched = await bot.application_info()
        assert refetched.description == ""
        assert refetched.tags == []
        assert refetched.install_params is None
        assert refetched.integration_types_config is None
        assert refetched.flags.value == 0
        assert refetched.event_webhooks_status is discord.ApplicationEventWebhookStatus.disabled
        assert refetched.event_webhooks_types is None


async def test_pycord_application_settings_integration_types_config_partial_contexts():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot):
        info = await bot.application_info()
        guild_params = _install_params(["bot", "applications.commands"], "8")
        user_params = _install_params(["applications.commands"], "0")
        await info.edit(integration_types_config=discord.IntegrationTypesConfig(guild=guild_params))
        refetched = await bot.application_info()
        assert refetched.integration_types_config.guild.scopes == guild_params.scopes
        assert refetched.integration_types_config.user is None

        await refetched.edit(integration_types_config=discord.IntegrationTypesConfig(user=user_params))
        refetched = await bot.application_info()
        assert refetched.integration_types_config.guild.permissions.value == 8
        assert refetched.integration_types_config.user.scopes == user_params.scopes

        await refetched.edit(integration_types_config=discord.IntegrationTypesConfig(guild=None))
        refetched = await bot.application_info()
        assert refetched.integration_types_config.guild is None
        assert refetched.integration_types_config.user.scopes == user_params.scopes

        await refetched.edit(integration_types_config=None)
        refetched = await bot.application_info()
        assert refetched.integration_types_config is None


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param({"description": 1}, id="description-not-string"),
        pytest.param({"tags": "not-list"}, id="tags-not-list"),
        pytest.param({"tags": [1]}, id="tags-item-not-string"),
        pytest.param({"tags": ["a"] * 6}, id="tags-too-many"),
        pytest.param({"tags": ["a" * 21]}, id="tag-too-long"),
        pytest.param({"flags": True}, id="flags-bool"),
        pytest.param({"flags": -1}, id="flags-negative"),
        pytest.param({"flags": "8192"}, id="flags-string"),
        pytest.param({"flags": 1}, id="flags-unsupported-bit"),
        pytest.param({"event_webhooks_status": 3}, id="webhook-status-discord-disabled"),
        pytest.param({"event_webhooks_status": None}, id="webhook-status-null"),
        pytest.param({"event_webhooks_types": "APPLICATION_AUTHORIZED"}, id="webhook-types-not-list"),
        pytest.param({"event_webhooks_types": [1]}, id="webhook-type-not-string"),
        pytest.param({"event_webhooks_types": ["NOT_A_TYPE"]}, id="webhook-type-unknown"),
        pytest.param({"interactions_endpoint_url": 1}, id="interactions-url-not-string"),
        pytest.param({"interactions_endpoint_url": "not-a-url"}, id="interactions-url-invalid"),
        pytest.param({"interactions_endpoint_url": "ftp://example.com"}, id="interactions-url-ftp"),
        pytest.param({"custom_install_url": "not-a-url"}, id="custom-install-url-invalid"),
        pytest.param({"install_params": "not-an-object"}, id="install-params-not-object"),
        pytest.param({"install_params": {"scopes": ["bot"]}}, id="install-params-missing-permissions"),
        pytest.param(
            {"install_params": {"scopes": "bot", "permissions": "0"}},
            id="install-params-scopes-not-list",
        ),
        pytest.param(
            {"install_params": {"scopes": [1], "permissions": "0"}},
            id="install-params-scope-not-string",
        ),
        pytest.param(
            {"install_params": {"scopes": ["bot"], "permissions": True}},
            id="install-params-permissions-bool",
        ),
        pytest.param(
            {"install_params": {"scopes": ["bot"], "permissions": "not-an-int"}},
            id="install-params-permissions-string",
        ),
        pytest.param(
            {"install_params": {"scopes": ["bot"], "permissions": -1}},
            id="install-params-permissions-negative",
        ),
        pytest.param({"integration_types_config": []}, id="integration-config-not-object"),
        pytest.param({"integration_types_config": {"2": {}}}, id="integration-config-bad-key"),
        pytest.param({"integration_types_config": {"0": "not-object"}}, id="integration-config-bad-context"),
        pytest.param(
            {"integration_types_config": {"0": {"oauth2_install_params": {"scopes": ["bot"]}}}},
            id="integration-config-missing-permissions",
        ),
    ],
)
async def test_pycord_application_settings_rejects_invalid_update(payload):
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot):
        baseline = await _patch_application(
            bot,
            {
                "description": "baseline",
                "tags": ["one"],
                "interactions_endpoint_url": "https://example.com/interactions",
                "install_params": {"scopes": ["bot"], "permissions": "1"},
                "integration_types_config": {
                    "0": {"oauth2_install_params": {"scopes": ["bot"], "permissions": "1"}}
                },
                "flags": 1 << 13,
                "event_webhooks_status": 2,
                "event_webhooks_types": ["ENTITLEMENT_CREATE"],
            },
        )
        with pytest.raises(discord.HTTPException) as error:
            await _patch_application(bot, payload)
        assert error.value.status == 400
        assert error.value.code == 50035
        assert await _raw_application(bot) == baseline


async def test_pycord_application_settings_rejects_unknown_and_unmodeled_fields():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot):
        info = await bot.application_info()
        await info.edit(description="baseline")
        baseline = await _raw_application(bot)

        with pytest.raises(mockcord.UnsupportedField) as error:
            await _patch_application(bot, {"description": "changed", "unexpected": True})
        assert error.value.fields == ["unexpected"]
        assert await _raw_application(bot) == baseline

        for field in ("icon", "cover_image"):
            with pytest.raises(mockcord.UnsupportedField) as error:
                await _patch_application(bot, {field: None})
            assert error.value.fields == [field]
            assert "not modeled" in " ".join(getattr(error.value, "__notes__", []))
            assert await _raw_application(bot) == baseline

        with pytest.raises(mockcord.UnsupportedField) as error:
            await info.edit(icon=None)
        assert error.value.fields == ["icon"]
        assert await _raw_application(bot) == baseline

        with pytest.raises(mockcord.UnsupportedField) as error:
            await _patch_application(
                bot,
                {"install_params": {"scopes": ["bot"], "permissions": "0", "extra": True}},
            )
        assert error.value.fields == ["extra"]
        assert await _raw_application(bot) == baseline

        with pytest.raises(mockcord.UnsupportedField) as error:
            await _patch_application(
                bot,
                {"integration_types_config": {"0": {"unexpected": True}}},
            )
        assert error.value.fields == ["unexpected"]
        assert await _raw_application(bot) == baseline


async def test_pycord_application_settings_do_not_require_guild_permissions():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        await env.settle()
        for role in env.backend.get_guild(guild.id).roles.values():
            role.permissions = 0
        info = await bot.application_info()
        edited = await info.edit(description="permission independent")
        assert edited.description == "permission independent"
        assert env.backend.get_guild(guild.id).audit_log_entries == []


async def test_pycord_application_settings_isolated_between_worlds():
    first_bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(first_bot):
        info = await first_bot.application_info()
        await info.edit(
            description="first world",
            tags=["first"],
            flags=discord.ApplicationFlags._from_value(1 << 19),
        )
        assert (await first_bot.application_info()).description == "first world"

    second_bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(second_bot):
        info = await second_bot.application_info()
        assert info.description == ""
        assert info.tags == []
        assert info.flags.value == 0
        await info.edit(description="second world")
        assert (await second_bot.application_info()).description == "second world"
