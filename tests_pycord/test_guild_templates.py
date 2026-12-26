import discord
import pytest
from discord.http import Route

import mockcord

TEMPLATE_ROUTE = "/guilds/templates/{code}"
GUILD_TEMPLATES_ROUTE = "/guilds/{guild_id}/templates"
GUILD_TEMPLATE_ROUTE = "/guilds/{guild_id}/templates/{code}"


async def _get_template(bot, code):
    return await bot.http.request(Route("GET", TEMPLATE_ROUTE, code=code))


async def _list_templates(bot, guild_id):
    return await bot.http.request(Route("GET", GUILD_TEMPLATES_ROUTE, guild_id=guild_id))


async def _post_template(bot, guild_id, payload):
    return await bot.http.request(Route("POST", GUILD_TEMPLATES_ROUTE, guild_id=guild_id), json=payload)


async def _sync_template(bot, guild_id, code):
    return await bot.http.request(Route("PUT", GUILD_TEMPLATE_ROUTE, guild_id=guild_id, code=code), json={})


async def _patch_template(bot, guild_id, code, payload):
    return await bot.http.request(
        Route("PATCH", GUILD_TEMPLATE_ROUTE, guild_id=guild_id, code=code), json=payload
    )


async def _delete_template(bot, guild_id, code):
    return await bot.http.request(Route("DELETE", GUILD_TEMPLATE_ROUTE, guild_id=guild_id, code=code))


def _deny_manage_guild(env, guild_id):
    mask = ~discord.Permissions(manage_guild=True).value
    for role in env.backend.get_guild(guild_id).roles.values():
        role.permissions &= mask


async def test_pycord_guild_template_lifecycle_snapshot_and_metadata():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Template Guild", description="Snapshot description")
        role = guild.create_role(
            "Members", permissions=discord.Permissions(view_channel=True, send_messages=True)
        )
        category = guild.create_category("Channels")
        channel = guild.create_text_channel(
            "general",
            topic="General topic",
            category=category,
            overwrites={role: discord.PermissionOverwrite(view_channel=True)},
        )
        await env.settle()
        cached = bot.get_guild(guild.id)
        assert await _list_templates(bot, guild.id) == []
        assert await cached.templates() == []

        created = await cached.create_template(name="Base", description="First snapshot")
        await env.settle()
        assert isinstance(created, discord.Template)
        assert created.code
        assert created.name == "Base"
        assert created.description == "First snapshot"
        assert created.uses == 0
        assert created.creator is not None and created.creator.id == bot.user.id
        assert created.created_at is not None and created.updated_at is not None
        assert created.created_at == created.updated_at
        assert created.is_dirty is False
        assert created.source_guild.id == guild.id
        assert created.url == f"https://discord.new/{created.code}"

        listed = await cached.templates()
        assert len(listed) == 1
        assert listed[0].code == created.code
        assert listed[0].name == "Base"
        assert listed[0].description == "First snapshot"
        fetched = await bot.fetch_template(created.code)
        assert isinstance(fetched, discord.Template)
        assert fetched.code == created.code
        assert fetched.name == "Base"
        fetched_from_url = await bot.fetch_template(f"https://discord.new/{created.code}")
        assert fetched_from_url.code == created.code

        raw = await _get_template(bot, created.code)
        assert raw["code"] == created.code
        assert raw["name"] == "Base"
        assert raw["description"] == "First snapshot"
        assert raw["usage_count"] == 0
        assert raw["creator_id"] == str(bot.user.id)
        assert raw["creator"]["id"] == str(bot.user.id)
        assert raw["source_guild_id"] == str(guild.id)
        assert raw["created_at"] == raw["updated_at"]
        assert raw["is_dirty"] is False

        snapshot = raw["serialized_source_guild"]
        assert "id" not in snapshot
        assert snapshot["name"] == "Template Guild"
        assert snapshot["description"] == "Snapshot description"
        assert snapshot["roles"][0]["id"] == 0
        assert snapshot["roles"][0]["name"] == "@everyone"
        members_role = next(item for item in snapshot["roles"] if item["name"] == "Members")
        assert isinstance(members_role["id"], int)
        assert members_role["id"] != 0
        assert members_role["permissions"] == str(
            discord.Permissions(view_channel=True, send_messages=True).value
        )
        assert members_role["colors"]["primary_color"] == 0
        channels = {item["name"]: item for item in snapshot["channels"]}
        assert all(isinstance(item["id"], int) for item in snapshot["channels"])
        assert channels["Channels"]["type"] == discord.ChannelType.category.value
        assert channels["general"]["parent_id"] == channels["Channels"]["id"]
        assert channels["general"]["topic"] == "General topic"
        overwrites = channels["general"]["permission_overwrites"]
        assert len(overwrites) == 1
        assert overwrites[0]["id"] == members_role["id"]
        assert overwrites[0]["type"] == 0
        assert isinstance(overwrites[0]["allow"], str)
        assert isinstance(overwrites[0]["deny"], str)

        await env.advance_time(60)
        edited = await created.edit(name="Edited", description="Edited description")
        await env.settle()
        assert isinstance(edited, discord.Template)
        assert edited.code == created.code
        assert edited.name == "Edited"
        assert edited.description == "Edited description"
        assert edited.updated_at == created.updated_at
        assert edited.is_dirty is False

        cleared = await edited.edit(description=None)
        assert cleared.description is None
        assert cleared.name == "Edited"
        assert cleared.updated_at == created.updated_at

        await cached.edit(name="Renamed Guild")
        await env.settle()
        stale = await bot.fetch_template(created.code)
        assert stale.is_dirty is True
        assert stale.name == "Edited"
        stale_raw = await _get_template(bot, created.code)
        assert stale_raw["serialized_source_guild"]["name"] == "Template Guild"
        assert stale_raw["updated_at"] == raw["updated_at"]

        await env.advance_time(60)
        synced = await stale.sync()
        await env.settle()
        assert isinstance(synced, discord.Template)
        assert synced.code == created.code
        assert synced.name == "Edited"
        assert synced.description is None
        assert synced.created_at == created.created_at
        assert synced.updated_at > created.updated_at
        assert synced.is_dirty is False
        synced_raw = await _get_template(bot, created.code)
        assert synced_raw["serialized_source_guild"]["name"] == "Renamed Guild"

        text = cached.get_channel(channel.id)
        await text.edit(name="renamed-channel")
        await env.settle()
        channel_stale = await bot.fetch_template(created.code)
        assert channel_stale.is_dirty is True
        channel_synced = await channel_stale.sync()
        channel_names = {
            item["name"]
            for item in (await _get_template(bot, created.code))["serialized_source_guild"]["channels"]
        }
        assert "renamed-channel" in channel_names
        assert channel_synced.is_dirty is False

        deleted = await channel_synced.delete()
        await env.settle()
        assert deleted is None
        assert await cached.templates() == []
        with pytest.raises(discord.NotFound) as error:
            await bot.fetch_template(created.code)
        assert error.value.code == 10057
        with pytest.raises(discord.NotFound) as error:
            await _sync_template(bot, guild.id, created.code)
        assert error.value.code == 10057

        recreated = await cached.create_template(name="Recreated")
        assert isinstance(recreated, discord.Template)
        assert recreated.code != created.code
        assert recreated.description is None


async def test_pycord_guild_template_parse_uses_frozen_snapshot_when_guild_uncached():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Parsed Guild")
        role = guild.create_role("Role", permissions=discord.Permissions(send_messages=True))
        category = guild.create_category("Cat")
        channel = guild.create_text_channel(
            "gen",
            category=category,
            overwrites={role: discord.PermissionOverwrite(view_channel=True)},
        )
        await env.settle()
        cached = bot.get_guild(guild.id)
        created = await cached.create_template(name="Snapshot")
        await cached.edit(name="Changed After Snapshot")
        await env.settle()

        state = bot._connection
        saved = state._guilds.pop(guild.id, None)
        try:
            fetched = await bot.fetch_template(created.code)
            snapshot_guild = fetched.source_guild
            assert snapshot_guild.id == guild.id
            assert snapshot_guild.name == "Parsed Guild"
            assert {item.name for item in snapshot_guild.roles} == {"@everyone", "Role"}
            snapshot_role = next(item for item in snapshot_guild.roles if item.name == "Role")
            assert snapshot_role.permissions.send_messages is True
            assert {item.name for item in snapshot_guild.channels} == {"Cat", "gen"}
            snapshot_category = next(item for item in snapshot_guild.channels if item.name == "Cat")
            snapshot_text = next(item for item in snapshot_guild.channels if item.name == "gen")
            assert snapshot_text.category_id == snapshot_category.id
            assert snapshot_category.id < 1000
            assert snapshot_text.id < 1000
            assert fetched.is_dirty is True
        finally:
            if saved is not None:
                state._guilds[guild.id] = saved

        raw = await _get_template(bot, created.code)
        assert "id" not in (await _get_template(bot, created.code))["serialized_source_guild"]
        assert raw["serialized_source_guild"]["name"] == "Parsed Guild"
        assert cached.get_channel(channel.id) is not None


async def test_pycord_guild_template_duplicate_and_errors():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Duplicate Guild")
        other = env.create_guild("Other Guild")
        await env.settle()
        cached = bot.get_guild(guild.id)

        created = await cached.create_template(name="Only One")
        assert [template.code for template in await cached.templates()] == [created.code]
        with pytest.raises(discord.HTTPException) as error:
            await cached.create_template(name="Second")
        assert error.value.status == 400
        assert error.value.code == 30031
        listed = await cached.templates()
        assert len(listed) == 1
        assert listed[0].code == created.code

        with pytest.raises(discord.NotFound) as error:
            await bot.fetch_template("missingtemplate")
        assert error.value.code == 10057
        with pytest.raises(discord.NotFound) as error:
            await _sync_template(bot, guild.id, "missingtemplate")
        assert error.value.code == 10057
        with pytest.raises(discord.NotFound) as error:
            await _patch_template(bot, guild.id, "missingtemplate", {"name": "x"})
        assert error.value.code == 10057
        with pytest.raises(discord.NotFound) as error:
            await _delete_template(bot, guild.id, "missingtemplate")
        assert error.value.code == 10057

        with pytest.raises(discord.NotFound) as error:
            await _sync_template(bot, other.id, created.code)
        assert error.value.code == 10057
        with pytest.raises(discord.NotFound) as error:
            await _patch_template(bot, other.id, created.code, {"name": "stolen"})
        assert error.value.code == 10057
        with pytest.raises(discord.NotFound) as error:
            await _delete_template(bot, other.id, created.code)
        assert error.value.code == 10057
        assert await bot.get_guild(other.id).templates() == []
        assert (await _get_template(bot, created.code))["name"] == "Only One"

        unknown_guild = 999999999999999999
        with pytest.raises(discord.NotFound) as error:
            await _list_templates(bot, unknown_guild)
        assert error.value.code == 10004
        with pytest.raises(discord.NotFound) as error:
            await _post_template(bot, unknown_guild, {"name": "x"})
        assert error.value.code == 10004
        with pytest.raises(discord.NotFound) as error:
            await _sync_template(bot, unknown_guild, created.code)
        assert error.value.code == 10004
        with pytest.raises(discord.NotFound) as error:
            await _patch_template(bot, unknown_guild, created.code, {"name": "x"})
        assert error.value.code == 10004
        with pytest.raises(discord.NotFound) as error:
            await _delete_template(bot, unknown_guild, created.code)
        assert error.value.code == 10004


async def test_pycord_guild_template_validation_leaves_state_unchanged():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Validation Guild")
        second = env.create_guild("Second Guild")
        await env.settle()
        cached = bot.get_guild(guild.id)

        invalid_creates = (
            {},
            {"name": ""},
            {"name": "x" * 101},
            {"name": 123},
            {"name": None},
            {"name": "ok", "description": 123},
            {"name": "ok", "description": "x" * 121},
        )
        for payload in invalid_creates:
            with pytest.raises(discord.HTTPException) as error:
                await _post_template(bot, guild.id, payload)
            assert error.value.status == 400
            assert error.value.code == 50035
            assert await _list_templates(bot, guild.id) == []

        with pytest.raises(mockcord.UnsupportedField) as error:
            await _post_template(bot, guild.id, {"name": "ok", "unexpected": True})
        assert error.value.fields == ["unexpected"]
        assert await _list_templates(bot, guild.id) == []

        empty_description = await _post_template(
            bot, guild.id, {"name": "Empty description", "description": ""}
        )
        assert empty_description["description"] == ""
        await _delete_template(bot, guild.id, empty_description["code"])
        omitted = await cached.create_template(name="Omitted description")
        assert omitted.description is None
        await omitted.delete()
        omitted_raw = await _post_template(bot, guild.id, {"name": "No description"})
        assert omitted_raw["description"] is None
        await _delete_template(bot, guild.id, omitted_raw["code"])

        created = await bot.get_guild(second.id).create_template(name="Base", description="desc")
        original = await _get_template(bot, created.code)
        invalid_edits = (
            {"name": ""},
            {"name": "x" * 101},
            {"name": None},
            {"name": 123},
            {"description": 123},
            {"description": "x" * 121},
        )
        for payload in invalid_edits:
            with pytest.raises(discord.HTTPException) as error:
                await _patch_template(bot, second.id, created.code, payload)
            assert error.value.status == 400
            assert error.value.code == 50035
            assert await _get_template(bot, created.code) == original

        with pytest.raises(mockcord.UnsupportedField) as error:
            await _patch_template(bot, second.id, created.code, {"name": "ok", "unexpected": True})
        assert error.value.fields == ["unexpected"]
        assert await _get_template(bot, created.code) == original
        assert await _patch_template(bot, second.id, created.code, {}) == original

        with pytest.raises(mockcord.UnsupportedField) as error:
            await bot.http.request(
                Route(
                    "PUT",
                    GUILD_TEMPLATE_ROUTE,
                    guild_id=second.id,
                    code=created.code,
                ),
                json={"unexpected": True},
            )
        assert error.value.fields == ["unexpected"]
        assert await _get_template(bot, created.code) == original


async def test_pycord_guild_template_requires_manage_guild_except_public_fetch():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Permissions Guild")
        await env.settle()
        cached = bot.get_guild(guild.id)
        created = await cached.create_template(name="Base")
        _deny_manage_guild(env, guild.id)

        fetched = await bot.fetch_template(created.code)
        assert fetched.name == "Base"
        assert (await _get_template(bot, created.code))["name"] == "Base"

        with pytest.raises(discord.Forbidden) as error:
            await cached.templates()
        assert error.value.code == 50013
        with pytest.raises(discord.Forbidden) as error:
            await cached.create_template(name="Another")
        assert error.value.code == 50013
        with pytest.raises(discord.Forbidden) as error:
            await created.edit(name="Denied")
        assert error.value.code == 50013
        with pytest.raises(discord.Forbidden) as error:
            await created.sync()
        assert error.value.code == 50013
        with pytest.raises(discord.Forbidden) as error:
            await created.delete()
        assert error.value.code == 50013
        with pytest.raises(discord.Forbidden) as error:
            await _list_templates(bot, guild.id)
        assert error.value.code == 50013
        with pytest.raises(discord.Forbidden) as error:
            await _post_template(bot, guild.id, {"name": "Denied"})
        assert error.value.code == 50013
        with pytest.raises(discord.Forbidden) as error:
            await _patch_template(bot, guild.id, created.code, {"name": "Denied"})
        assert error.value.code == 50013
        with pytest.raises(discord.Forbidden) as error:
            await _sync_template(bot, guild.id, created.code)
        assert error.value.code == 50013
        with pytest.raises(discord.Forbidden) as error:
            await _delete_template(bot, guild.id, created.code)
        assert error.value.code == 50013

        assert (await _get_template(bot, created.code))["name"] == "Base"
        assert [template.code for template in env.backend.list_guild_templates(guild.id)] == [created.code]


async def test_pycord_guild_templates_isolated_between_guilds_and_worlds():
    first_bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(first_bot) as first:
        first_guild = first.create_guild("First")
        second_guild = first.create_guild("Second")
        await first.settle()
        first_template = await first_bot.get_guild(first_guild.id).create_template(name="First T")
        second_template = await first_bot.get_guild(second_guild.id).create_template(name="Second T")
        assert first_template.code != second_template.code
        assert [t.code for t in await first_bot.get_guild(first_guild.id).templates()] == [
            first_template.code
        ]
        assert [t.code for t in await first_bot.get_guild(second_guild.id).templates()] == [
            second_template.code
        ]
        assert (await _get_template(first_bot, first_template.code))["name"] == "First T"
        assert (await _get_template(first_bot, second_template.code))["name"] == "Second T"
        first_code = first_template.code
        second_code = second_template.code

    second_bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(second_bot) as second:
        world_guild = second.create_guild("New World")
        await second.settle()
        with pytest.raises(discord.NotFound) as error:
            await second_bot.fetch_template(first_code)
        assert error.value.code == 10057
        with pytest.raises(discord.NotFound) as error:
            await second_bot.fetch_template(second_code)
        assert error.value.code == 10057
        world_template = await second_bot.get_guild(world_guild.id).create_template(name="World T")
        assert world_template.code not in {first_code, second_code}
        assert (await _get_template(second_bot, world_template.code))["name"] == "World T"
