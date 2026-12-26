import base64
import io

import discord
import pytest
from discord.http import Route

import mockcord

TARGET_USERS_ROUTE = "/invites/{invite_id}/target-users"
JOB_STATUS_ROUTE = "/invites/{invite_id}/target-users/job-status"


def _deny(env, guild_id, *names):
    mask = ~discord.Permissions(**{name: True for name in names}).value
    for role in env.backend.get_guild(guild_id).roles.values():
        role.permissions &= mask


def _grant(env, guild_id, *names):
    bits = discord.Permissions(**{name: True for name in names}).value
    for role in env.backend.get_guild(guild_id).roles.values():
        role.permissions |= bits


def _gateway(env):
    return [item for item in env.backend.transcript if item[0] == "GATEWAY"]


async def test_pycord_invite_target_users_create_read_update_and_job_status():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Targets")
        channel = guild.create_text_channel("general")
        alice = env.create_user("alice")
        bob = env.create_user("bob")
        await env.settle()
        cached_channel = bot.get_channel(channel.id)

        csv_bytes = f"{alice.id}\n{bob.id}\n{alice.id}\n".encode()
        invite = await cached_channel.create_invite(
            max_uses=3,
            target_users_file=discord.File(io.BytesIO(csv_bytes), filename="targets.csv"),
        )
        await env.settle()
        assert invite.code
        stored = env.backend.get_invite(invite.code)
        assert stored.target_users == [alice.id, bob.id]
        assert stored.target_users_job is not None
        assert stored.target_users_job.status == 2
        assert stored.target_users_job.total_users == 2
        assert stored.target_users_job.processed_users == 2
        assert stored.target_users_job.error_message is None

        fetched = await bot.fetch_invite(invite.code)
        expected_csv = f"user_id\n{alice.id}\n{bob.id}\n".encode()
        target_users = fetched.target_users
        assert isinstance(target_users, discord.InviteTargetUsers)
        assert await target_users.read() == expected_csv
        assert await target_users.as_user_ids() == [alice.id, bob.id]
        saved = io.BytesIO()
        assert await target_users.save(saved) == len(expected_csv)
        assert saved.getvalue() == expected_csv

        job = await fetched.fetch_target_users_job_status()
        assert isinstance(job, discord.InviteTargetUsersJobStatus)
        assert job.status is discord.InviteTargetUsersJobStatusCode.completed
        assert job.total_users == 2
        assert job.processed_users == 2
        assert job.created_at == env.now()
        assert job.completed_at == env.now()
        assert job.error_message is None
        raw_job = await bot.http.get_invite_target_users_job_status(invite.code)
        assert raw_job == {
            "status": 2,
            "total_users": 2,
            "processed_users": 2,
            "created_at": env.now().isoformat(),
            "completed_at": env.now().isoformat(),
            "error_message": None,
        }

        replacement = discord.File(
            discord.utils.users_to_csv([bob]),
            filename="new-targets.csv",
        )
        assert await fetched.edit_target_users(replacement) is None
        assert stored.target_users == [bob.id]
        assert await fetched.target_users.as_user_ids() == [bob.id]
        first_job = stored.target_users_job

        await env.advance_time(5)
        await fetched.edit_target_users(
            discord.File(
                io.BytesIO(f"user_id\r\n{alice.id}\r\n".encode()),
                filename="replacement.csv",
            )
        )
        assert stored.target_users == [alice.id]
        assert stored.target_users_job is not None
        assert stored.target_users_job is not first_job
        assert stored.target_users_job.status == 2
        assert stored.target_users_job.total_users == 1
        assert stored.target_users_job.processed_users == 1
        assert stored.target_users_job.created_at == env.now().isoformat()
        assert stored.target_users_job.completed_at == env.now().isoformat()

        empty = await cached_channel.create_invite(
            target_users_file=discord.File(io.BytesIO(b"user_id\n"), filename="empty.csv")
        )
        fetched_empty = await bot.fetch_invite(empty.code)
        assert await fetched_empty.target_users.read() == b"user_id\n"
        assert await fetched_empty.target_users.as_user_ids() == []
        empty_job = await fetched_empty.fetch_target_users_job_status()
        assert empty_job.status is discord.InviteTargetUsersJobStatusCode.completed
        assert empty_job.total_users == 0
        assert empty_job.processed_users == 0
        assert env.backend.get_invite(empty.code).target_users == []

        plain = await cached_channel.create_invite()
        fetched_plain = await bot.fetch_invite(plain.code)
        with pytest.raises(discord.NotFound) as error:
            await fetched_plain.target_users.read()
        assert (error.value.status, error.value.code) == (404, 10129)
        with pytest.raises(discord.NotFound) as error:
            await fetched_plain.fetch_target_users_job_status()
        assert (error.value.status, error.value.code) == (404, 10124)


async def test_pycord_invite_target_users_permissions_and_inviter_bypass():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Inviter Guild")
        channel = guild.create_text_channel("general")
        alice = env.create_user("alice")
        await env.settle()
        cached_channel = bot.get_channel(channel.id)

        own = await cached_channel.create_invite()
        await env.settle()
        fetched_own = await bot.fetch_invite(own.code)
        _deny(env, guild.id, "manage_guild", "view_audit_log")
        with pytest.raises(discord.NotFound) as error:
            await fetched_own.target_users.read()
        assert error.value.code == 10129
        with pytest.raises(discord.NotFound) as error:
            await fetched_own.fetch_target_users_job_status()
        assert error.value.code == 10124
        await fetched_own.edit_target_users(
            discord.File(io.BytesIO(f"{alice.id}\n".encode()), filename="own.csv")
        )
        assert await fetched_own.target_users.as_user_ids() == [alice.id]

        other_guild = env.create_guild("Moderated Guild")
        other_channel = other_guild.create_text_channel("general")
        inviter = env.create_user("inviter")
        seeded = env.backend.create_invite(other_channel.id, inviter.id)
        env.backend.update_invite_target_users(seeded.code, [alice.id])
        await env.settle()
        fetched = await bot.fetch_invite(seeded.code)
        _deny(env, other_guild.id, "manage_guild", "view_audit_log")

        for operation in (
            fetched.target_users.read,
            fetched.fetch_target_users_job_status,
        ):
            with pytest.raises(discord.Forbidden) as error:
                await operation()
            assert (error.value.status, error.value.code) == (403, 50013)
        denied_file = discord.File(io.BytesIO(f"{alice.id}\n".encode()), filename="denied.csv")
        with pytest.raises(discord.Forbidden) as error:
            await fetched.edit_target_users(denied_file)
        assert error.value.code == 50013
        assert denied_file.fp.tell() == 0
        assert env.backend.get_invite(seeded.code).target_users == [alice.id]

        _grant(env, other_guild.id, "view_audit_log")
        assert await fetched.target_users.as_user_ids() == [alice.id]
        job = await fetched.fetch_target_users_job_status()
        assert job.status is discord.InviteTargetUsersJobStatusCode.completed
        with pytest.raises(discord.Forbidden) as error:
            await fetched.edit_target_users(
                discord.File(io.BytesIO(f"{alice.id}\n".encode()), filename="still-denied.csv")
            )
        assert error.value.code == 50013
        assert env.backend.get_invite(seeded.code).target_users == [alice.id]

        _grant(env, other_guild.id, "manage_guild")
        await fetched.edit_target_users(
            discord.File(io.BytesIO(f"{alice.id}\n".encode()), filename="allowed.csv")
        )
        assert env.backend.get_invite(seeded.code).target_users == [alice.id]


async def test_pycord_create_targeted_invite_requires_manage_guild():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Create Guild")
        channel = guild.create_text_channel("general")
        alice = env.create_user("alice")
        await env.settle()
        cached_channel = bot.get_channel(channel.id)
        _deny(env, guild.id, "manage_guild")
        before_invites = dict(env.backend.invites)
        before_events = _gateway(env)
        denied_file = discord.File(io.BytesIO(f"{alice.id}\n".encode()), filename="targets.csv")
        with pytest.raises(discord.Forbidden) as error:
            await cached_channel.create_invite(target_users_file=denied_file)
        assert (error.value.status, error.value.code) == (403, 50013)
        assert denied_file.fp.tell() == 0
        assert env.backend.invites == before_invites
        assert _gateway(env) == before_events

        plain = await cached_channel.create_invite()
        assert env.backend.get_invite(plain.code).target_users is None

        _grant(env, guild.id, "manage_guild")
        targeted = await cached_channel.create_invite(
            target_users_file=discord.File(io.BytesIO(f"{alice.id}\n".encode()), filename="targets.csv")
        )
        assert env.backend.get_invite(targeted.code).target_users == [alice.id]


async def test_pycord_invite_target_users_invalid_csv_is_atomic():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Atomic Guild")
        channel = guild.create_text_channel("general")
        alice = env.create_user("alice")
        await env.settle()
        cached_channel = bot.get_channel(channel.id)
        invite = await cached_channel.create_invite(
            target_users_file=discord.File(io.BytesIO(f"{alice.id}\n".encode()), filename="valid.csv")
        )
        fetched = await bot.fetch_invite(invite.code)
        stored = env.backend.get_invite(invite.code)
        before_targets = list(stored.target_users)
        before_job = stored.target_users_job
        before_events = _gateway(env)
        before_audit = list(env.guild.audit_log())
        before_cdn = dict(env.backend.cdn._blobs)

        for data, fragment in (
            (b"not-an-id\n", "Line 1: invalid user ID format"),
            (b"user_id\n123\ninvalid\n", "Line 3: invalid user ID format"),
            (b"18446744073709551616\n", "must be a valid Discord snowflake"),
            (b"0\n", "must be a valid Discord snowflake"),
            (b"123,456\n", "Line 1: invalid user ID format"),
            (b'"unclosed\n', "invalid CSV file"),
            (b"\xff\xfe", "UTF-8"),
        ):
            with pytest.raises(discord.HTTPException) as error:
                await fetched.edit_target_users(discord.File(io.BytesIO(data), filename="invalid.csv"))
            assert (error.value.status, error.value.code) == (400, 50035)
            assert fragment in error.value.text
            assert stored.target_users == before_targets
            assert stored.target_users_job == before_job
            assert _gateway(env) == before_events
            assert list(env.guild.audit_log()) == before_audit
            assert dict(env.backend.cdn._blobs) == before_cdn

        before_invites = dict(env.backend.invites)
        with pytest.raises(discord.HTTPException) as error:
            await cached_channel.create_invite(
                target_users_file=discord.File(io.BytesIO(b"bad\n"), filename="invalid.csv")
            )
        assert (error.value.status, error.value.code) == (400, 50035)
        assert env.backend.invites == before_invites
        assert _gateway(env) == before_events
        assert list(env.guild.audit_log()) == before_audit
        assert dict(env.backend.cdn._blobs) == before_cdn

        with pytest.raises(discord.HTTPException) as error:
            await bot.http.request(Route("PUT", TARGET_USERS_ROUTE, invite_id=invite.code))
        assert (error.value.status, error.value.code) == (400, 50035)
        assert stored.target_users == before_targets
        assert stored.target_users_job == before_job

        with pytest.raises(discord.HTTPException) as error:
            await bot.http.request(
                Route("PUT", TARGET_USERS_ROUTE, invite_id=invite.code),
                form=[
                    {
                        "name": "target_users_file",
                        "value": io.BytesIO(f"{alice.id}\n".encode()),
                        "filename": "one.csv",
                        "content_type": "text/csv",
                    },
                    {
                        "name": "target_users_file",
                        "value": io.BytesIO(f"{alice.id}\n".encode()),
                        "filename": "two.csv",
                        "content_type": "text/csv",
                    },
                ],
            )
        assert (error.value.status, error.value.code) == (400, 50035)
        assert stored.target_users == before_targets
        assert stored.target_users_job == before_job


async def test_pycord_invite_target_users_unknown_invite_errors():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        env.create_guild()
        await env.settle()
        with pytest.raises(discord.NotFound) as error:
            await bot.http.get_invite_target_users("missing-code")
        assert (error.value.status, error.value.code) == (404, 10006)
        with pytest.raises(discord.NotFound) as error:
            await bot.http.get_invite_target_users_job_status("missing-code")
        assert (error.value.status, error.value.code) == (404, 10006)
        file = discord.File(io.BytesIO(b"123\n"), filename="targets.csv")
        with pytest.raises(discord.NotFound) as error:
            await bot.http.update_invite_target_users("missing-code", target_users_file=file)
        assert (error.value.status, error.value.code) == (404, 10006)
        assert file.fp.tell() == 0


async def test_pycord_invite_target_users_isolation_and_side_effects():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        first_guild = env.create_guild("First")
        second_guild = env.create_guild("Second")
        first_channel = first_guild.create_text_channel("general")
        second_channel = second_guild.create_text_channel("general")
        alice = env.create_user("alice")
        bob = env.create_user("bob")
        await env.settle()
        first_cached = bot.get_channel(first_channel.id)
        second_cached = bot.get_channel(second_channel.id)
        before_events = _gateway(env)
        before_audit = list(env.guild.audit_log())
        before_cdn = dict(env.backend.cdn._blobs)

        first = await first_cached.create_invite(
            target_users_file=discord.File(io.BytesIO(f"{alice.id}\n".encode()), filename="first.csv")
        )
        second = await second_cached.create_invite(
            target_users_file=discord.File(io.BytesIO(f"{bob.id}\n".encode()), filename="second.csv")
        )
        await env.settle()
        new_events = _gateway(env)[len(before_events) :]
        assert [name for kind, name, payload in new_events] == ["INVITE_CREATE", "INVITE_CREATE"]
        assert list(env.guild.audit_log()) == before_audit
        assert dict(env.backend.cdn._blobs) == before_cdn
        assert env.backend.get_invite(first.code).target_users == [alice.id]
        assert env.backend.get_invite(second.code).target_users == [bob.id]

        raw_invite = await bot.http.get_invite(first.code)
        assert "target_users" not in raw_invite
        assert "target_users_job" not in raw_invite

        fetched_first = await bot.fetch_invite(first.code)
        before_events = _gateway(env)
        await fetched_first.edit_target_users(
            discord.File(io.BytesIO(f"{bob.id}\n".encode()), filename="update.csv")
        )
        assert _gateway(env) == before_events
        assert list(env.guild.audit_log()) == before_audit
        assert dict(env.backend.cdn._blobs) == before_cdn
        assert env.backend.get_invite(first.code).target_users == [bob.id]
        assert env.backend.get_invite(second.code).target_users == [bob.id]
        assert await fetched_first.target_users.as_user_ids() == [bob.id]
        fetched_second = await bot.fetch_invite(second.code)
        assert await fetched_second.target_users.as_user_ids() == [bob.id]

        await fetched_first.delete()
        await env.settle()
        with pytest.raises(discord.NotFound) as error:
            await bot.http.get_invite_target_users(first.code)
        assert (error.value.status, error.value.code) == (404, 10006)
        with pytest.raises(discord.NotFound) as error:
            await bot.http.get_invite_target_users_job_status(first.code)
        assert (error.value.status, error.value.code) == (404, 10006)
        assert await fetched_second.target_users.as_user_ids() == [bob.id]


async def test_pycord_invite_target_users_world_isolation():
    first_bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(first_bot) as env:
        guild = env.create_guild("First World")
        channel = guild.create_text_channel("general")
        alice = env.create_user("alice")
        await env.settle()
        invite = await first_bot.get_channel(channel.id).create_invite(
            target_users_file=discord.File(io.BytesIO(f"{alice.id}\n".encode()), filename="targets.csv")
        )
        code = invite.code
        assert env.backend.get_invite(code).target_users == [alice.id]

    second_bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(second_bot) as env:
        guild = env.create_guild("Second World")
        channel = guild.create_text_channel("general")
        await env.settle()
        invite = await second_bot.get_channel(channel.id).create_invite()
        stored = env.backend.get_invite(invite.code)
        assert stored.target_users is None
        assert stored.target_users_job is None
        fetched = await second_bot.fetch_invite(invite.code)
        with pytest.raises(discord.NotFound) as error:
            await fetched.target_users.read()
        assert error.value.code == 10129
        with pytest.raises(discord.NotFound) as error:
            await fetched.fetch_target_users_job_status()
        assert error.value.code == 10124


async def test_pycord_message_and_sticker_multipart_roundtrip():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Uploads")
        channel = guild.create_text_channel("general")
        await env.settle()
        cached_channel = bot.get_channel(channel.id)

        message = await cached_channel.send(
            content="hello",
            file=discord.File(io.BytesIO(b"payload"), filename="note.txt"),
        )
        await env.settle()
        assert message.attachments[0].filename == "note.txt"
        assert env.backend.cdn.get(message.attachments[0].url) == b"payload"

        png = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j9doAAAAASUVORK5CYII="
        )
        cached_guild = bot.get_guild(guild.id)
        sticker = await cached_guild.create_sticker(
            name="wave",
            description="a wave",
            emoji="👋",
            file=discord.File(io.BytesIO(png), filename="wave.png"),
        )
        await env.settle()
        stored = env.backend.get_guild(guild.id).stickers[sticker.id]
        assert stored.name == "wave"
        assert stored.size == len(png)
        assert env.backend.cdn.get(stored.url) == png
