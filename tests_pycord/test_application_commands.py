import discord
import pytest

import mockcord


async def test_pycord_global_command_http_crud_and_errors():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        app = bot.application_id
        created = await bot.http.upsert_global_command(
            app, {"name": "global-probe", "description": "initial"}
        )
        command_id = int(created["id"])
        assert created["name"] == "global-probe"
        assert created["description"] == "initial"
        assert created["application_id"] == str(app)
        assert "guild_id" not in created

        fetched = await bot.http.get_global_command(app, command_id)
        assert fetched["id"] == created["id"]
        assert fetched["name"] == created["name"]
        assert [item["id"] for item in await bot.http.get_global_commands(app)] == [created["id"]]

        edited = await bot.http.edit_global_command(app, command_id, {"description": "edited"})
        assert edited["id"] == created["id"]
        assert edited["name"] == "global-probe"
        assert edited["description"] == "edited"
        assert edited["version"] != created["version"]
        assert env.backend.find_command("global-probe", None)["description"] == "edited"

        upserted = await bot.http.upsert_global_command(
            app, {"name": "global-probe", "description": "upserted"}
        )
        assert upserted["id"] == created["id"]
        assert upserted["description"] == "upserted"
        assert len(await bot.http.get_global_commands(app)) == 1

        bulk = await bot.http.bulk_upsert_global_commands(
            app,
            [
                {"name": "first", "description": "one"},
                {"name": "second", "description": "two"},
            ],
        )
        assert [item["name"] for item in bulk] == ["first", "second"]
        assert {item["name"] for item in await bot.http.get_global_commands(app)} == {
            "first",
            "second",
        }
        with pytest.raises(discord.NotFound) as error:
            await bot.http.get_global_command(app, command_id)
        assert (error.value.status, error.value.code) == (404, 10063)

        await bot.http.delete_global_command(app, int(bulk[0]["id"]))
        assert [item["name"] for item in await bot.http.get_global_commands(app)] == ["second"]
        with pytest.raises(discord.NotFound) as error:
            await bot.http.delete_global_command(app, int(bulk[0]["id"]))
        assert (error.value.status, error.value.code) == (404, 10063)


async def test_pycord_guild_command_http_crud_permissions_and_unknown_guild():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Commands")
        role = guild.create_role("Mods")
        await env.settle()
        app = bot.application_id
        unknown_guild = 999999999999999999

        created = await bot.http.upsert_guild_command(
            app, guild.id, {"name": "guild-probe", "description": "initial"}
        )
        command_id = int(created["id"])
        assert created["name"] == "guild-probe"
        assert created["description"] == "initial"
        assert created["application_id"] == str(app)
        assert created["guild_id"] == str(guild.id)

        fetched = await bot.http.get_guild_command(app, guild.id, command_id)
        assert fetched["id"] == created["id"]
        assert [item["id"] for item in await bot.http.get_guild_commands(app, guild.id)] == [created["id"]]

        edited = await bot.http.edit_guild_command(app, guild.id, command_id, {"description": "edited"})
        assert edited["id"] == created["id"]
        assert edited["name"] == "guild-probe"
        assert edited["description"] == "edited"
        assert edited["guild_id"] == str(guild.id)
        assert edited["version"] != created["version"]

        bulk = await bot.http.bulk_upsert_guild_commands(
            app, guild.id, [{"name": "bulk-guild", "description": "bulk"}]
        )
        assert [item["name"] for item in bulk] == ["bulk-guild"]
        assert [item["name"] for item in await bot.http.get_guild_commands(app, guild.id)] == ["bulk-guild"]
        bulk_id = int(bulk[0]["id"])

        assert await bot.http.get_guild_application_command_permissions(app, guild.id) == []
        with pytest.raises(discord.NotFound) as error:
            await bot.http.get_application_command_permissions(app, guild.id, bulk_id)
        assert (error.value.status, error.value.code) == (404, 10066)

        payload = {"permissions": [{"id": str(role.id), "type": 1, "permission": True}]}
        result = await bot.http.edit_application_command_permissions(app, guild.id, bulk_id, payload)
        assert result["id"] == str(bulk_id)
        assert result["guild_id"] == str(guild.id)
        assert result["permissions"] == payload["permissions"]
        assert await bot.http.get_application_command_permissions(app, guild.id, bulk_id) == result
        assert await bot.http.get_guild_application_command_permissions(app, guild.id) == [result]

        before = await bot.http.get_application_command_permissions(app, guild.id, bulk_id)
        with pytest.raises(discord.HTTPException) as error:
            await bot.http.edit_application_command_permissions(
                app,
                guild.id,
                bulk_id,
                {"permissions": [{"id": str(role.id), "type": 9, "permission": True}]},
            )
        assert (error.value.status, error.value.code) == (400, 50035)
        assert await bot.http.get_application_command_permissions(app, guild.id, bulk_id) == before

        with pytest.raises(discord.NotFound) as error:
            await bot.http.upsert_guild_command(app, unknown_guild, {"name": "ghost", "description": "x"})
        assert (error.value.status, error.value.code) == (404, 10004)
        for operation in (
            lambda: bot.http.get_guild_commands(app, unknown_guild),
            lambda: bot.http.bulk_upsert_guild_commands(app, unknown_guild, []),
            lambda: bot.http.get_guild_application_command_permissions(app, unknown_guild),
            lambda: bot.http.edit_application_command_permissions(app, unknown_guild, bulk_id, payload),
        ):
            with pytest.raises(discord.NotFound) as error:
                await operation()
            assert (error.value.status, error.value.code) == (404, 10004)
        assert unknown_guild not in env.backend.commands
        assert not [key for key in env.backend.command_permissions if key[0] == unknown_guild]

        await bot.http.delete_guild_command(app, guild.id, bulk_id)
        assert await bot.http.get_guild_commands(app, guild.id) == []
        with pytest.raises(discord.NotFound) as error:
            await bot.http.delete_guild_command(app, guild.id, bulk_id)
        assert (error.value.status, error.value.code) == (404, 10063)


async def test_pycord_individual_command_sync_uses_command_http_lifecycle():
    bot = discord.Bot(intents=discord.Intents.default())

    @bot.slash_command(description="first")
    async def first(ctx):
        await ctx.respond("first")

    @bot.slash_command(description="second")
    async def second(ctx):
        await ctx.respond("second")

    async with mockcord.run(bot) as env:
        await bot.sync_commands(method="individual")
        first_command = next(
            command for command in bot.pending_application_commands if command.name == "first"
        )
        second_command = next(
            command for command in bot.pending_application_commands if command.name == "second"
        )
        first_id = first_command.id
        second_id = second_command.id
        assert first_id and second_id and first_id != second_id
        assert {item["name"] for item in await bot.http.get_global_commands(bot.application_id)} == {
            "first",
            "second",
        }

        bot.remove_application_command(first_command)
        second_command.description = "updated"
        await bot.sync_commands(method="individual")
        registered = {item["name"]: item for item in await bot.http.get_global_commands(bot.application_id)}
        assert set(registered) == {"second"}
        assert registered["second"]["description"] == "updated"
        assert registered["second"]["id"] == str(second_id)
        assert second_command.id == second_id
        assert first_id not in {item["id"] for item in registered.values()}
        assert env.backend.find_command("second", None)["description"] == "updated"
