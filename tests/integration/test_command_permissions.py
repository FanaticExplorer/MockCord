import copy

import discord
import pytest

import mockcord


def _raw(env, method, path):
    from mockcord.http.router import dispatch

    return dispatch(env.backend, method, path)


async def test_fetch_command_permissions(env):
    path = f"/applications/{env.backend.application_id}/commands"
    command = _raw(env, "GET", path)[0]
    command_id = int(command["id"])

    mods = env.guild.create_role("Mods")
    env.guild.set_command_permissions(command_id, {mods: True})

    path = (
        f"/applications/{env.backend.application_id}/guilds/{env.guild.id}/commands/{command_id}/permissions"
    )
    perms = _raw(env, "GET", path)
    assert [(int(p["id"]), p["permission"]) for p in perms["permissions"]] == [(mods.id, True)]


async def test_fetch_command_permissions_not_found_when_default(env):
    command = _raw(env, "GET", f"/applications/{env.backend.application_id}/commands")[0]
    from discord.http import Route

    fetch = env.bot.http.request(
        Route(
            "GET",
            "/applications/{application_id}/guilds/{guild_id}/commands/{command_id}/permissions",
            application_id=env.backend.application_id,
            guild_id=env.guild.id,
            command_id=command["id"],
        )
    )

    # Unchanged from the guild default: Discord 404s, surfaced as NotFound.
    with pytest.raises(discord.NotFound):
        await fetch


async def test_global_command_permission_routes(env):
    from mockcord.http.router import dispatch

    scope = f"/applications/{env.backend.application_id}/commands"
    command = dispatch(env.backend, "POST", scope, json={"name": "permitted", "description": ""})
    guild_scope = f"/applications/{env.backend.application_id}/guilds/{env.guild.id}/commands"
    guild_command = dispatch(env.backend, "POST", guild_scope, json={"name": "guild", "description": ""})
    perm_scope = f"{guild_scope}/{guild_command['id']}/permissions"
    body = {"permissions": [{"id": str(env.guild.id), "type": 1, "permission": True}]}
    result = dispatch(env.backend, "PUT", perm_scope, json=body)
    assert result["permissions"] == body["permissions"]
    collection = dispatch(env.backend, "GET", f"{guild_scope}/permissions")
    assert collection == [result]
    global_result = dispatch(env.backend, "PUT", f"{guild_scope}/{command['id']}/permissions", json=body)
    assert global_result["id"] == command["id"]
    from mockcord.backend.errors import BackendError

    with pytest.raises(BackendError):
        dispatch(env.backend, "PUT", f"{guild_scope}/999999999999/permissions", json=body)


async def test_command_permissions_accept_registered_pycord_command_object(env):
    command = next(command for command in env.bot.application_commands if command.name == "tag")
    mods = env.guild.create_role("Mods")
    env.guild.set_command_permissions(command, {mods: True})
    params = {
        "application_id": env.backend.application_id,
        "guild_id": env.guild.id,
        "command_id": int(command.id),
    }
    result = await env.bot.http.get_application_command_permissions(**params)
    assert result["id"] == str(command.id)
    assert [(int(item["id"]), item["permission"]) for item in result["permissions"]] == [(mods.id, True)]


async def test_command_permissions_reject_foreign_guild_command_without_mutation(env, alice):
    other_guild = env.create_guild("Other")

    @env.bot.slash_command(name="elsewhere", description="Scoped elsewhere", guild_ids=[other_guild.id])
    async def elsewhere(ctx):
        await ctx.respond("elsewhere")

    await env.bot.sync_commands()
    foreign_guild_command = next(
        command for command in env.bot.pending_application_commands if command.name == "elsewhere"
    )
    before = dict(env.backend.command_permissions)
    with pytest.raises(mockcord.SetupError, match="guild"):
        env.guild.set_command_permissions(foreign_guild_command, {alice: True})
    assert env.backend.command_permissions == before
    other_role = other_guild.create_role("Other Mods")
    other_guild.set_command_permissions(foreign_guild_command, {other_role: True})
    assert env.backend.get_command_permissions(other_guild.id, int(foreign_guild_command.id)) == [
        {"id": str(other_role.id), "type": 1, "permission": True}
    ]


async def test_command_permissions_reject_unprovable_command_objects_without_mutation(env, alice):
    local_command = next(command for command in env.bot.application_commands if command.name == "tag")
    foreign_bot = discord.Bot(intents=discord.Intents.default())

    @foreign_bot.slash_command(name="foreign", description="Foreign world command")
    async def foreign(ctx):
        await ctx.respond("foreign")

    foreign_command = foreign_bot.pending_application_commands[0]
    unregistered_copy = copy.copy(local_command)
    assert unregistered_copy is not local_command
    assert unregistered_copy.id == local_command.id
    before = dict(env.backend.command_permissions)
    with pytest.raises(mockcord.SetupError, match="environment's bot"):
        env.guild.set_command_permissions(foreign_command, {alice: True})
    with pytest.raises(mockcord.SetupError, match="world ownership cannot be proven"):
        env.guild.set_command_permissions(unregistered_copy, {alice: True})
    with pytest.raises(mockcord.SetupError, match="command"):
        env.guild.set_command_permissions(object(), {alice: True})
    assert env.backend.command_permissions == before
