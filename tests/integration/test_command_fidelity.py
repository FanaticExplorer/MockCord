"""Command REST storage and shared sync validation fidelity."""

import discord
import pytest

from mockcord.backend.errors import BackendError
from mockcord.http.router import UnsupportedField, dispatch


async def test_global_individual_command_lifecycle(env):
    scope = f"/applications/{env.backend.application_id}/commands"
    created = dispatch(env.backend, "POST", scope, json={"name": "single", "description": "original"})
    command_id = created["id"]
    assert created["application_id"] == str(env.backend.application_id)
    assert dispatch(env.backend, "GET", f"{scope}/{command_id}") == created
    edited = dispatch(env.backend, "PATCH", f"{scope}/{command_id}", json={"description": "edited"})
    assert edited["id"] == command_id and edited["description"] == "edited"
    assert dispatch(env.backend, "DELETE", f"{scope}/{command_id}") is None
    with pytest.raises(BackendError) as caught:
        dispatch(env.backend, "GET", f"{scope}/{command_id}")
    assert caught.value.status == 404


async def test_guild_command_lifecycle_preserves_identity(env):
    scope = f"/applications/{env.backend.application_id}/guilds/{env.guild.id}/commands"
    payload = {"name": "fidelity-command", "description": "original"}
    created = dispatch(env.backend, "POST", scope, json=payload)
    command_id = created["id"]
    assert created["application_id"] == str(env.backend.application_id)
    assert created["guild_id"] == str(env.guild.id)
    assert created == {
        **payload,
        "id": command_id,
        "version": created["version"],
        "application_id": str(env.backend.application_id),
        "guild_id": str(env.guild.id),
        "type": 1,
        "default_member_permissions": None,
        "nsfw": False,
        "name_localizations": None,
        "description_localizations": None,
    }
    assert created["version"] != command_id
    assert dispatch(env.backend, "POST", scope, json=payload)["version"] == created["version"]
    assert dispatch(env.backend, "GET", f"{scope}/{command_id}") == created
    edited = dispatch(env.backend, "PATCH", f"{scope}/{command_id}", json={"description": "edited"})
    assert edited["id"] == command_id and edited["description"] == "edited"
    assert edited["version"] != created["version"]
    upserted = dispatch(env.backend, "POST", scope, json=payload)
    assert upserted["id"] == command_id
    fetched = await env.bot.http.get_guild_command(env.backend.application_id, env.guild.id, int(command_id))
    assert fetched["name"] == "fidelity-command"
    await env.bot.http.delete_guild_command(env.backend.application_id, env.guild.id, int(command_id))
    assert not any(command["id"] == command_id for command in dispatch(env.backend, "GET", scope))
    with pytest.raises(discord.NotFound) as caught:
        await env.bot.http.get_guild_command(env.backend.application_id, env.guild.id, int(command_id))
    assert caught.value.code == 10063


async def test_bulk_command_validation_is_atomic_after_sdk_sync(env):
    async def callback(ctx):
        pass

    command = env.bot.slash_command(name="valid-first", description="valid")(callback)
    await env.bot.sync_commands(commands=[command], guild_ids=[env.guild.id])
    before = dict(env.backend.commands[env.guild.id])
    scope = f"/applications/{env.backend.application_id}/guilds/{env.guild.id}/commands"
    options = [{"type": 3, "name": f"option-{index}", "description": "option"} for index in range(26)]
    invalid = {"name": "invalid-second", "description": "invalid", "type": 1, "options": options}
    with pytest.raises(BackendError) as caught:
        dispatch(
            env.backend,
            "PUT",
            scope,
            json=[
                {"name": "valid-first", "description": "valid", "type": 1},
                invalid,
            ],
        )
    assert caught.value.code == 50035
    assert caught.value.errors["1"]["options"]["_errors"][0]["code"] == "BASE_TYPE_MAX_LENGTH"
    assert env.backend.commands[env.guild.id] == before


@pytest.mark.parametrize("invalid", ["count", "order"])
async def test_command_option_validation_matches_live_error_tree(env, invalid):
    scope = f"/applications/{env.backend.application_id}/guilds/{env.guild.id}/commands"
    options = [{"type": 3, "name": f"opt{i}", "description": "option"} for i in range(25)]
    valid = dispatch(
        env.backend,
        "POST",
        scope,
        json={"name": "option-boundary", "description": "command", "options": options},
    )
    assert len(valid["options"]) == 25
    assert valid["options"][0] == {
        **options[0],
        "name_localizations": None,
        "description_localizations": None,
    }
    if invalid == "count":
        options.append({"type": 3, "name": "over", "description": "option"})
        expected = {
            "_errors": [{"code": "BASE_TYPE_MAX_LENGTH", "message": "Must be 25 or fewer in length."}]
        }
    else:
        options = [{**options[0], "required": False}, {**options[1], "required": True}]
        expected = {
            "1": {
                "_errors": [
                    {
                        "code": "APPLICATION_COMMAND_OPTIONS_REQUIRED_INVALID",
                        "message": "Required options must be placed before non-required options",
                    }
                ]
            }
        }
    with pytest.raises(BackendError) as caught:
        dispatch(
            env.backend,
            "POST",
            scope,
            json={"name": "option-boundary", "description": "command", "options": options},
        )
    assert caught.value.status == 400 and caught.value.code == 50035
    assert caught.value.errors == {"options": expected}
    assert dispatch(env.backend, "GET", f"{scope}/{valid['id']}") == valid
    ordered = [{**options[1], "required": True}, {**options[0], "required": False}]
    stored = dispatch(env.backend, "PATCH", f"{scope}/{valid['id']}", json={"options": ordered})
    assert stored["options"][0]["required"] is True
    assert "required" not in stored["options"][1]


@pytest.mark.parametrize("payload", [{}, [{"name": "would-replace", "description": "valid"}, None]])
async def test_malformed_bulk_commands_cannot_erase_or_partially_replace_registration(env, payload):
    guild_id = env.guild.id
    scope = f"/applications/{env.backend.application_id}/guilds/{guild_id}/commands"
    previous = dispatch(
        env.backend, "POST", scope, json={"name": "preserved", "description": "existing command"}
    )
    route = discord.http.Route(
        "PUT",
        "/applications/{application_id}/guilds/{guild_id}/commands",
        application_id=env.backend.application_id,
        guild_id=guild_id,
    )
    with pytest.raises(discord.HTTPException) as caught:
        await env.bot.http.request(route, json=payload)
    assert caught.value.status == 400 and caught.value.code == 50035
    assert dispatch(env.backend, "GET", scope) == [previous]


@pytest.mark.parametrize("guild_scope", [False, True])
async def test_nsfw_registration_refused_atomically_with_false_sync_compatible(env, guild_scope):
    guild_id = env.guild.id if guild_scope else None
    scope = f"/applications/{env.backend.application_id}"
    scope += f"/guilds/{guild_id}/commands" if guild_scope else "/commands"
    existing = env.backend.register_commands(
        guild_id, [{"name": "preserved", "description": "ordinary", "nsfw": False}]
    )[0]
    before = dict(env.backend.commands[guild_id])
    reserved_ids = set(env.backend._reserved_ids)
    forbidden = {"name": "forbidden", "description": "unsupported", "nsfw": True}
    requests = [("PUT", scope, [{"name": "would-replace"}, forbidden])]
    if guild_scope:
        requests += [
            ("POST", scope, forbidden),
            ("PATCH", f"{scope}/{existing['id']}", {"nsfw": True}),
        ]
    for method, path, payload in requests:
        with pytest.raises(UnsupportedField) as caught:
            dispatch(env.backend, method, path, json=payload)
        assert caught.value.fields == ["nsfw"]
        assert env.backend.commands[guild_id] == before
        assert env.backend._reserved_ids == reserved_ids
    with pytest.raises(NotImplementedError, match="NSFW command"):
        env.backend.register_commands(guild_id, [{"name": "would-replace"}, forbidden])
    with pytest.raises(NotImplementedError, match="NSFW command"):
        env.backend.upsert_command(guild_id, {"nsfw": True}, command_id=int(existing["id"]))
    assert env.backend.commands[guild_id] == before
    assert env.backend._reserved_ids == reserved_ids


async def test_guild_scoped_command_routes_reject_unknown_guild(env):
    unknown = 999999999999999999
    scope = f"/applications/{env.backend.application_id}/guilds/{unknown}/commands"
    command_id = 987654321098765432
    payload = {"name": "ghost", "description": "never stored"}
    requests = (
        ("GET", scope, None),
        ("POST", scope, payload),
        ("PUT", scope, [payload]),
        ("GET", f"{scope}/{command_id}", None),
        ("PATCH", f"{scope}/{command_id}", payload),
        ("DELETE", f"{scope}/{command_id}", None),
        ("GET", f"{scope}/permissions", None),
        ("GET", f"{scope}/{command_id}/permissions", None),
        ("PUT", f"{scope}/{command_id}/permissions", {"permissions": []}),
    )
    for method, path, body in requests:
        with pytest.raises(BackendError) as caught:
            dispatch(env.backend, method, path, json=body)
        assert (caught.value.status, caught.value.code) == (404, 10004)
    assert unknown not in env.backend.commands
    assert not [key for key in env.backend.command_permissions if key[0] == unknown]
