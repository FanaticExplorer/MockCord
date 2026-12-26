import base64
import struct
from pathlib import Path

import discord
import pytest
from discord.http import Route

import mockcord
from mockcord.backend.models import Overwrite
from mockcord.enums import OverwriteType

SOUNDS_ROUTE = "/guilds/{guild_id}/soundboard-sounds"
SOUND_ROUTE = "/guilds/{guild_id}/soundboard-sounds/{sound_id}"
SEND_ROUTE = "/channels/{channel_id}/send-soundboard-sound"
CREATE_EXPRESSIONS = 1 << 43
MANAGE_EXPRESSIONS = 1 << 30
_AUDIO_FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "audio"
REAL_MP3_5_2 = (_AUDIO_FIXTURES / "libmp3lame-5.2s-cbr64-mono.mp3").read_bytes()
REAL_MP3_5_3 = (_AUDIO_FIXTURES / "libmp3lame-5.3s-cbr64-mono.mp3").read_bytes()
REAL_OPUS_5_2 = (_AUDIO_FIXTURES / "libopus-5.2s-16k-mono.ogg").read_bytes()
REAL_OPUS_5_3 = (_AUDIO_FIXTURES / "libopus-5.3s-16k-mono.ogg").read_bytes()
REAL_VORBIS_5_2 = (_AUDIO_FIXTURES / "libvorbis-5.2s-q-1-mono.ogg").read_bytes()
REAL_VORBIS_5_3 = (_AUDIO_FIXTURES / "libvorbis-5.3s-q-1-mono.ogg").read_bytes()
REAL_OPUS_BIG_COMMENT = (_AUDIO_FIXTURES / "libopus-1s-bigcomment.ogg").read_bytes()
REAL_VORBIS_BIG_COMMENT = (_AUDIO_FIXTURES / "libvorbis-1s-bigcomment.ogg").read_bytes()


def _ogg_crc_table():
    table = []
    for index in range(256):
        value = index << 24
        for _ in range(8):
            if value & 0x80000000:
                value = ((value << 1) ^ 0x04C11DB7) & 0xFFFFFFFF
            else:
                value = (value << 1) & 0xFFFFFFFF
        table.append(value)
    return tuple(table)


_OGG_CRC_TABLE = _ogg_crc_table()


def _ogg_crc(data):
    crc = 0
    for byte in data:
        crc = ((crc << 8) & 0xFFFFFFFF) ^ _OGG_CRC_TABLE[((crc >> 24) ^ byte) & 0xFF]
    return crc


def _ogg_page(payload, *, serial=0x1234, sequence=0, granule=0, header_type=0):
    segments = []
    remaining = len(payload)
    if payload:
        while remaining >= 255:
            segments.append(255)
            remaining -= 255
        segments.append(remaining)
    page = bytearray(
        b"OggS"
        + bytes([0, header_type])
        + struct.pack("<qII", granule, serial, sequence)
        + b"\x00\x00\x00\x00"
        + bytes([len(segments)])
        + bytes(segments)
        + payload
    )
    page[22:26] = struct.pack("<I", _ogg_crc(page))
    return bytes(page)


def _ogg_last_page_start(data):
    position = 0
    last = 0
    while position < len(data):
        segment_count = data[position + 26]
        header_end = position + 27 + segment_count
        last = position
        position = header_end + sum(data[position + 27 : header_end])
    return last


def _ogg_with_last_granule(data, granule):
    start = _ogg_last_page_start(data)
    page = bytearray(data[start:])
    page[6:14] = struct.pack("<q", granule)
    page[22:26] = b"\x00\x00\x00\x00"
    page[22:26] = struct.pack("<I", _ogg_crc(page))
    return data[:start] + bytes(page)


def _ogg_without_last_page(data):
    return data[: _ogg_last_page_start(data)]


_MP3_FRAME = bytes([0xFF, 0xFB, 0x90, 0x00]) + b"\x00" * 413
_ID3V2_EMPTY = b"ID3\x04\x00\x00\x00\x00\x00\x00"
_ID3V1_EMPTY = b"TAG" + b"\x00" * 125


def _make_mp3(frames, *, id3v2=False, id3v1=False):
    return (_ID3V2_EMPTY if id3v2 else b"") + _MP3_FRAME * frames + (_ID3V1_EMPTY if id3v1 else b"")


def _make_mp3_with_xing(audio_frames):
    frame = bytearray(_MP3_FRAME)
    frame[36:40] = b"Xing"
    frame[40:44] = struct.pack(">I", 1)
    frame[44:48] = struct.pack(">I", audio_frames)
    return bytes(frame) + _MP3_FRAME * audio_frames


MP3 = _make_mp3(4)
OGG = REAL_OPUS_5_2


def _audio(data=MP3, mime="audio/mpeg"):
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


def _set_bot_permissions(env, guild_id, permissions):
    guild = env.backend.get_guild(guild_id)
    member = guild.members[env.backend.bot_user.id]
    for role_id in member.role_ids:
        role = guild.roles.get(role_id)
        if role is not None:
            role.permissions = permissions


def _bot_permissions(env, guild_id):
    return env.backend.compute_permissions(guild_id, env.backend.bot_user.id)


def _set_channel_overwrite(env, channel_id, *, allow=0, deny=0):
    env.backend.set_overwrite(
        channel_id,
        Overwrite(
            target_id=env.backend.bot_user.id,
            type=OverwriteType.MEMBER,
            allow=allow,
            deny=deny,
        ),
    )


def _deny_channel(env, channel_id, *names):
    _set_channel_overwrite(
        env,
        channel_id,
        deny=discord.Permissions(**dict.fromkeys(names, True)).value,
    )


def _connect_bot(env, guild_id, channel_id, **flags):
    values = dict.fromkeys(("deaf", "self_deaf", "mute", "self_mute", "suppress"), False)
    values.update(flags)
    env.backend.set_voice_state(guild_id, env.backend.bot_user.id, channel_id, **values)


async def _patch_sound(bot, guild_id, sound_id, payload, *, reason=None):
    return await bot.http.request(
        Route("PATCH", SOUND_ROUTE, guild_id=guild_id, sound_id=sound_id),
        json=payload,
        reason=reason,
    )


async def test_pycord_default_soundboard_sounds_start_empty_and_round_trip():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        assert await bot.http.get_default_sounds() == []
        assert await bot.fetch_default_sounds() == []

        env.create_default_sound("quack", id=1, volume=0.75, emoji_name="🦆")
        raw = await bot.http.get_default_sounds()
        assert raw == [
            {
                "name": "quack",
                "sound_id": "1",
                "volume": 0.75,
                "emoji_id": None,
                "emoji_name": "🦆",
                "available": True,
            }
        ]

        sounds = await bot.fetch_default_sounds()
        assert len(sounds) == 1
        sound = sounds[0]
        assert isinstance(sound, discord.SoundboardSound)
        assert sound.id == 1
        assert sound.name == "quack"
        assert sound.volume == 0.75
        assert sound.available is True
        assert sound.is_default_sound is True
        assert sound.guild is None
        assert sound.user is None
        assert sound.emoji is not None
        assert sound.emoji.id is None
        assert sound.emoji.name == "🦆"
        assert sound.file.url == "https://cdn.discordapp.com/soundboard-sounds/1"


async def test_pycord_guild_sound_sdk_lifecycle_events_and_persistence():
    bot = discord.Bot(intents=discord.Intents.default())
    created_events = []
    updates = []
    raw_updates = []
    deleted_events = []
    raw_deleted_events = []

    @bot.listen("on_soundboard_sound_create")
    async def on_create(sound):
        created_events.append(sound)

    @bot.listen("on_soundboard_sound_update")
    async def on_update(before, after):
        updates.append((before, after))

    @bot.listen("on_raw_soundboard_sound_update")
    async def on_raw_update(sound):
        raw_updates.append(sound)

    @bot.listen("on_soundboard_sound_delete")
    async def on_delete(sound):
        deleted_events.append(sound)

    @bot.listen("on_raw_soundboard_sound_delete")
    async def on_raw_delete(event):
        raw_deleted_events.append((event.sound_id, event.guild_id, dict(event.data)))

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        emoji = guild.create_emoji("party")
        await env.settle()
        cached = bot.get_guild(guild.id)
        assert await cached.fetch_sounds() == []
        assert await bot.http.get_all_guild_sounds(guild.id) == {"items": []}

        created = await cached.create_sound("boop", MP3, volume=0.5, emoji="🦆", reason="create sound")
        assert isinstance(created, discord.SoundboardSound)
        assert created.id > 0
        assert created.name == "boop"
        assert created.volume == 0.5
        assert created.available is True
        assert created.is_default_sound is False
        assert created.guild_id == guild.id
        assert created.guild.id == guild.id
        assert created.user is not None and created.user.id == bot.user.id
        assert created.emoji is not None and created.emoji.name == "🦆"
        assert await created.file.read() == MP3
        await env.settle()
        assert [sound.id for sound in created_events] == [created.id]
        assert bot.get_sound(created.id) is not None
        create_payload = next(
            payload
            for kind, name, payload in env.backend.transcript
            if kind == "GATEWAY" and name == "GUILD_SOUNDBOARD_SOUND_CREATE"
        )
        assert create_payload["user"]["id"] == str(bot.user.id)
        assert "user_id" not in create_payload
        assert create_payload["guild_id"] == str(guild.id)
        assert created_events[0].user is not None
        assert created_events[0].user.id == bot.user.id

        stored = env.backend.get_guild(guild.id).sounds[created.id]
        assert stored.user_id == bot.user.id
        assert stored.volume == 0.5

        fetched = await cached.fetch_sound(created.id)
        assert isinstance(fetched, discord.SoundboardSound)
        assert fetched.id == created.id
        assert fetched.name == "boop"
        assert fetched.user is not None and fetched.user.id == bot.user.id
        assert [sound.id for sound in await cached.fetch_sounds()] == [fetched.id]
        raw_list = await bot.http.get_all_guild_sounds(guild.id)
        assert [item["sound_id"] for item in raw_list["items"]] == [str(created.id)]
        assert raw_list["items"][0]["emoji_name"] == "🦆"
        assert raw_list["items"][0]["user"]["id"] == str(bot.user.id)

        updated = await created.edit(
            name="beep",
            volume=0.25,
            emoji=discord.PartialEmoji(name="party", id=emoji.id),
            reason="edit sound",
        )
        assert isinstance(updated, dict)
        assert updated["sound_id"] == str(created.id)
        assert updated["name"] == "beep"
        assert updated["volume"] == 0.25
        assert updated["emoji_id"] == str(emoji.id)
        assert updated["emoji_name"] is None
        await env.settle()
        assert len(updates) == 1
        before, after = updates[-1]
        assert before.name == "boop" and before.volume == 0.5
        assert after.name == "beep" and after.volume == 0.25
        assert after.emoji is not None and after.emoji.id == emoji.id
        assert raw_updates[-1].id == created.id
        update_payload = next(
            payload
            for kind, name, payload in env.backend.transcript
            if kind == "GATEWAY" and name == "GUILD_SOUNDBOARD_SOUND_UPDATE"
        )
        assert update_payload["user"]["id"] == str(bot.user.id)
        assert "user_id" not in update_payload
        assert updates[-1][1].user is not None
        assert updates[-1][1].user.id == bot.user.id

        partial = await _patch_sound(bot, guild.id, created.id, {"volume": 0.75})
        assert partial["name"] == "beep"
        assert partial["volume"] == 0.75
        assert partial["emoji_id"] == str(emoji.id)
        await env.settle()
        persisted = await cached.fetch_sound(created.id)
        assert persisted.name == "beep"
        assert persisted.volume == 0.75
        assert persisted.emoji.id == emoji.id

        cleared = await _patch_sound(bot, guild.id, created.id, {"emoji_id": None, "emoji_name": None})
        assert cleared["emoji_id"] is None
        assert cleared["emoji_name"] is None
        await env.settle()
        assert (await cached.fetch_sound(created.id)).emoji is None

        assert await created.delete(reason="delete sound") is None
        await env.settle()
        assert [sound.id for sound in deleted_events] == [created.id]
        assert raw_deleted_events[-1][0] == created.id
        assert raw_deleted_events[-1][1] == guild.id
        assert raw_deleted_events[-1][2] == {
            "sound_id": str(created.id),
            "guild_id": str(guild.id),
        }
        assert bot.get_sound(created.id) is None
        assert await cached.fetch_sounds() == []
        assert await bot.http.get_all_guild_sounds(guild.id) == {"items": []}
        with pytest.raises(discord.NotFound) as error:
            await cached.fetch_sound(created.id)
        assert error.value.code == 10097
        assert env.backend.get_guild(guild.id).sounds == {}

        gateway_names = [name for kind, name, _payload in env.backend.transcript if kind == "GATEWAY"]
        assert gateway_names.count("GUILD_SOUNDBOARD_SOUND_CREATE") == 1
        assert gateway_names.count("GUILD_SOUNDBOARD_SOUND_UPDATE") == 3
        assert gateway_names.count("GUILD_SOUNDBOARD_SOUND_DELETE") == 1


async def test_pycord_guild_sound_audit_reasons_and_changes():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        await env.settle()
        cached = bot.get_guild(guild.id)
        created = await cached.create_sound("boop", MP3, volume=0.5, emoji="🦆", reason="create reason")
        await env.settle()
        entries = [entry async for entry in cached.audit_logs(limit=10)]
        created_entries = [entry for entry in entries if entry.action.value == 130]
        assert len(created_entries) == 1
        entry = created_entries[0]
        assert entry.target.id == created.id
        assert entry.reason == "create reason"
        assert entry.changes.after.name == "boop"
        assert entry.changes.after.volume == 0.5

        await _patch_sound(
            bot,
            guild.id,
            created.id,
            {"name": "beep", "volume": 0.25},
            reason="edit reason",
        )
        await env.settle()
        entries = [entry async for entry in cached.audit_logs(limit=10)]
        updated = [entry for entry in entries if entry.action.value == 131]
        assert len(updated) == 1
        entry = updated[0]
        assert entry.target.id == created.id
        assert entry.reason == "edit reason"
        assert entry.changes.before.name == "boop"
        assert entry.changes.after.name == "beep"
        assert entry.changes.before.volume == 0.5
        assert entry.changes.after.volume == 0.25

        await created.delete(reason="delete reason")
        await env.settle()
        entries = [entry async for entry in cached.audit_logs(limit=10)]
        deleted = [entry for entry in entries if entry.action.value == 132]
        assert len(deleted) == 1
        entry = deleted[0]
        assert entry.target.id == created.id
        assert entry.reason == "delete reason"
        assert entry.changes.before.name == "beep"


async def test_pycord_guild_sound_permissions_follow_create_manage_and_ownership():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        await env.settle()
        cached = bot.get_guild(guild.id)
        own = await cached.create_sound("own sound", MP3)
        other = env.create_user("alice")
        env.backend.add_member(guild.id, other.id)
        foreign = env.backend.create_soundboard_sound(guild.id, "foreign sound", other.id, sound_data=MP3)
        await env.settle()
        original_permissions = _bot_permissions(env, guild.id)
        assert original_permissions & CREATE_EXPRESSIONS
        assert original_permissions & MANAGE_EXPRESSIONS

        _set_bot_permissions(env, guild.id, CREATE_EXPRESSIONS)
        edited = await _patch_sound(bot, guild.id, own.id, {"name": "own edited"})
        assert edited["name"] == "own edited"
        with pytest.raises(discord.Forbidden) as error:
            await _patch_sound(bot, guild.id, foreign.id, {"name": "blocked"})
        assert error.value.code == 50013
        with pytest.raises(discord.Forbidden) as error:
            await bot.http.request(Route("DELETE", SOUND_ROUTE, guild_id=guild.id, sound_id=foreign.id))
        assert error.value.code == 50013
        assert env.backend.get_guild(guild.id).sounds[foreign.id].name == "foreign sound"
        assert env.backend.get_guild(guild.id).sounds[own.id].name == "own edited"

        _set_bot_permissions(env, guild.id, MANAGE_EXPRESSIONS)
        with pytest.raises(discord.Forbidden) as error:
            await cached.create_sound("blocked create", MP3)
        assert error.value.code == 50013
        assert len(env.backend.get_guild(guild.id).sounds) == 2
        assert (await _patch_sound(bot, guild.id, foreign.id, {"name": "managed"}))["name"] == "managed"
        assert (await _patch_sound(bot, guild.id, own.id, {"name": "managed own"}))["name"] == "managed own"

        _set_bot_permissions(env, guild.id, original_permissions & ~(CREATE_EXPRESSIONS | MANAGE_EXPRESSIONS))
        raw_list = await bot.http.get_all_guild_sounds(guild.id)
        assert len(raw_list["items"]) == 2
        assert all("user" not in item for item in raw_list["items"])
        raw_one = await bot.http.get_guild_sound(guild.id, own.id)
        assert "user" not in raw_one
        fetched = await cached.fetch_sounds()
        assert all(sound.user is None for sound in fetched)
        with pytest.raises(discord.Forbidden):
            await cached.create_sound("no create", MP3)
        with pytest.raises(discord.Forbidden):
            await _patch_sound(bot, guild.id, own.id, {"name": "denied"})
        with pytest.raises(discord.Forbidden):
            await bot.http.request(Route("DELETE", SOUND_ROUTE, guild_id=guild.id, sound_id=own.id))
        assert {sound.name for sound in env.backend.get_guild(guild.id).sounds.values()} == {
            "managed",
            "managed own",
        }

        _set_bot_permissions(env, guild.id, original_permissions)
        restored = await bot.http.get_guild_sound(guild.id, own.id)
        assert restored["user"]["id"] == str(bot.user.id)
        assert (await bot.http.get_guild_sound(guild.id, foreign.id))["user"]["id"] == str(other.id)
        assert await cached.fetch_sound(own.id) is not None


async def test_pycord_guild_sound_validation_leaves_state_unchanged():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        emoji = guild.create_emoji("party")
        other_guild = env.create_guild("Other")
        foreign_emoji = other_guild.create_emoji("foreign")
        await env.settle()
        cached = bot.get_guild(guild.id)
        created = await cached.create_sound("original", MP3, volume=0.5, emoji="🦆")
        await env.settle()
        expected = await bot.http.get_all_guild_sounds(guild.id)
        expected_one = await bot.http.get_guild_sound(guild.id, created.id)
        event_count = sum(
            1
            for kind, name, _payload in env.backend.transcript
            if kind == "GATEWAY" and name.startswith("GUILD_SOUNDBOARD_SOUND_")
        )
        audit_count = len(env.backend.get_guild(guild.id).audit_log_entries)

        invalid_create = [
            {},
            {"name": "ok"},
            {"sound": _audio()},
            {"name": "x", "sound": _audio()},
            {"name": "x" * 33, "sound": _audio()},
            {"name": 1, "sound": _audio()},
            {"name": "ok", "sound": "not a data uri"},
            {"name": "ok", "sound": "data:image/png;base64,AAAA"},
            {"name": "ok", "sound": "data:audio/mpeg;base64,!!!"},
            {"name": "ok", "sound": "data:audio/mpeg;base64,"},
            {"name": "ok", "sound": _audio(b"not mp3")},
            {"name": "ok", "sound": _audio(b"not ogg", "audio/ogg")},
            {"name": "ok", "sound": _audio(OGG, "audio/mpeg")},
            {"name": "ok", "sound": _audio(MP3 + b"\x00" * (512 * 1024))},
            {"name": "ok", "sound": _audio(), "volume": True},
            {"name": "ok", "sound": _audio(), "volume": "0.5"},
            {"name": "ok", "sound": _audio(), "volume": -0.1},
            {"name": "ok", "sound": _audio(), "volume": 1.1},
            {"name": "ok", "sound": _audio(), "emoji_id": "bad"},
            {"name": "ok", "sound": _audio(), "emoji_id": 0},
            {"name": "ok", "sound": _audio(), "emoji_name": 1},
            {"name": "ok", "sound": _audio(), "emoji_name": ""},
        ]
        for payload in invalid_create:
            with pytest.raises(discord.HTTPException) as error:
                await bot.http.request(Route("POST", SOUNDS_ROUTE, guild_id=guild.id), json=payload)
            assert error.value.status == 400
            assert error.value.code == 50035
            assert await bot.http.get_all_guild_sounds(guild.id) == expected

        with pytest.raises(discord.NotFound) as error:
            await bot.http.request(
                Route("POST", SOUNDS_ROUTE, guild_id=guild.id),
                json={"name": "missing emoji", "sound": _audio(), "emoji_id": 123456789012345678},
            )
        assert error.value.code == 10014
        with pytest.raises(discord.NotFound) as error:
            await bot.http.request(
                Route("POST", SOUNDS_ROUTE, guild_id=guild.id),
                json={"name": "old emoji", "sound": _audio(), "emoji_id": foreign_emoji.id},
            )
        assert error.value.code == 10014
        with pytest.raises(mockcord.UnsupportedField) as error:
            await bot.http.request(
                Route("POST", SOUNDS_ROUTE, guild_id=guild.id),
                json={"name": "ok", "sound": _audio(), "extra": True},
            )
        assert error.value.fields == ["extra"]

        invalid_patch = [
            {"name": "x"},
            {"name": None},
            {"name": 3},
            {"volume": True},
            {"volume": "0.5"},
            {"volume": -0.1},
            {"volume": 1.1},
            {"emoji_id": "bad"},
            {"emoji_id": 0},
            {"emoji_name": 3},
            {"emoji_name": ""},
            {"emoji_id": emoji.id, "emoji_name": "😀"},
        ]
        for payload in invalid_patch:
            with pytest.raises(discord.HTTPException) as error:
                await _patch_sound(bot, guild.id, created.id, payload)
            assert error.value.status == 400
            assert error.value.code == 50035
            assert await bot.http.get_guild_sound(guild.id, created.id) == expected_one

        with pytest.raises(discord.NotFound) as error:
            await _patch_sound(bot, guild.id, created.id, {"emoji_id": foreign_emoji.id})
        assert error.value.code == 10014
        with pytest.raises(mockcord.UnsupportedField) as error:
            await _patch_sound(bot, guild.id, created.id, {"unexpected": True})
        assert error.value.fields == ["unexpected"]
        assert await bot.http.get_guild_sound(guild.id, created.id) == expected_one
        assert (
            sum(
                1
                for kind, name, _payload in env.backend.transcript
                if kind == "GATEWAY" and name.startswith("GUILD_SOUNDBOARD_SOUND_")
            )
            == event_count
        )
        assert len(env.backend.get_guild(guild.id).audit_log_entries) == audit_count

        ogg = await bot.http.request(
            Route("POST", SOUNDS_ROUTE, guild_id=guild.id),
            json={"name": "ogg sound", "sound": _audio(OGG, "audio/ogg")},
        )
        assert ogg["sound_id"] != str(created.id)
        assert ogg["name"] == "ogg sound"
        assert ogg["volume"] == 1.0
        assert ogg["emoji_id"] is None
        assert ogg["emoji_name"] is None
        assert (await bot.http.get_guild_sound(guild.id, int(ogg["sound_id"])))["name"] == "ogg sound"


async def test_pycord_guild_sound_unknown_resources_and_isolation():
    first_bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(first_bot) as env:
        first_guild = env.create_guild()
        second_guild = env.create_guild("Second")
        env.create_default_sound("quack", id=1, emoji_name="🦆")
        await env.settle()
        first = first_bot.get_guild(first_guild.id)
        second = first_bot.get_guild(second_guild.id)
        first_sound = await first.create_sound("first", MP3)
        second_sound = await second.create_sound("second", MP3)
        await env.settle()

        assert [sound.id for sound in await first.fetch_sounds()] == [first_sound.id]
        assert [sound.id for sound in await second.fetch_sounds()] == [second_sound.id]
        with pytest.raises(discord.NotFound) as error:
            await first.fetch_sound(second_sound.id)
        assert error.value.code == 10097
        with pytest.raises(discord.NotFound) as error:
            await second.fetch_sound(first_sound.id)
        assert error.value.code == 10097
        with pytest.raises(discord.NotFound) as error:
            await _patch_sound(first_bot, second_guild.id, first_sound.id, {"name": "wrong"})
        assert error.value.code == 10097

        await _patch_sound(first_bot, first_guild.id, first_sound.id, {"name": "changed"})
        await env.settle()
        assert (await first.fetch_sound(first_sound.id)).name == "changed"
        assert (await second.fetch_sound(second_sound.id)).name == "second"
        assert (
            await first_bot.http.request(
                Route(
                    "DELETE",
                    SOUND_ROUTE,
                    guild_id=first_guild.id,
                    sound_id=first_sound.id,
                )
            )
            is None
        )
        await env.settle()
        assert await first.fetch_sounds() == []
        assert (await second.fetch_sound(second_sound.id)).name == "second"

        unknown_guild = 999999999999999999
        unknown_sound = 888888888888888888
        for method, route in (
            ("GET", SOUNDS_ROUTE),
            ("POST", SOUNDS_ROUTE),
            ("GET", SOUND_ROUTE),
            ("PATCH", SOUND_ROUTE),
            ("DELETE", SOUND_ROUTE),
        ):
            kwargs = {"guild_id": unknown_guild}
            if "{sound_id}" in route:
                kwargs["sound_id"] = unknown_sound
            payload = (
                {"name": "missing", "sound": _audio()}
                if method == "POST"
                else {"name": "missing"}
                if method == "PATCH"
                else None
            )
            with pytest.raises(discord.NotFound) as error:
                await first_bot.http.request(Route(method, route, **kwargs), json=payload)
            assert error.value.code == 10004
        for method in ("GET", "PATCH", "DELETE"):
            kwargs = {"guild_id": first_guild.id, "sound_id": unknown_sound}
            payload = {"name": "missing"} if method == "PATCH" else None
            with pytest.raises(discord.NotFound) as error:
                await first_bot.http.request(Route(method, SOUND_ROUTE, **kwargs), json=payload)
            assert error.value.code == 10097

    second_bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(second_bot) as second_env:
        world_guild = second_env.create_guild("World")
        await second_env.settle()
        cached = second_bot.get_guild(world_guild.id)
        assert await cached.fetch_sounds() == []
        assert await second_bot.fetch_default_sounds() == []
        sound = await cached.create_sound("world sound", MP3)
        assert sound.id != first_sound.id
        assert sound.id != second_sound.id
        assert [
            item["name"] for item in (await second_bot.http.get_all_guild_sounds(world_guild.id))["items"]
        ] == ["world sound"]


async def test_pycord_guild_sound_limit_and_more_soundboard_feature():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        boosted = env.create_guild("Boosted", features=["MORE_SOUNDBOARD"])
        tiered = env.create_guild("Tiered", premium_tier=1)
        await env.settle()
        cached = bot.get_guild(guild.id)
        for index in range(8):
            guild.create_sound(f"sound {index}", sound_data=MP3)
        with pytest.raises(discord.HTTPException) as error:
            await cached.create_sound("ninth", MP3)
        assert error.value.status == 400
        assert error.value.code == 30045
        assert len(env.backend.get_guild(guild.id).sounds) == 8
        assert await cached.fetch_sounds() != []
        assert len(await cached.fetch_sounds()) == 8

        for index in range(8):
            boosted.create_sound(f"sound {index}", sound_data=MP3)
        ninth = await bot.get_guild(boosted.id).create_sound("ninth", MP3)
        assert ninth.name == "ninth"
        assert len(env.backend.get_guild(boosted.id).sounds) == 9
        for index in range(24):
            tiered.create_sound(f"sound {index}", sound_data=MP3)
        assert len(env.backend.get_guild(tiered.id).sounds) == 24
        assert env.backend.soundboard_limit(tiered.id) == 24
        with pytest.raises(discord.HTTPException) as error:
            await bot.get_guild(tiered.id).create_sound("twenty-fifth", MP3)
        assert error.value.status == 400
        assert error.value.code == 30045


async def test_pycord_send_soundboard_sound_effect_connection_and_permissions():
    bot = discord.Bot(intents=discord.Intents.default())
    effects = []

    @bot.listen("on_voice_channel_effect_send")
    async def on_effect(effect):
        effects.append(effect)

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        voice_handle = guild.create_voice_channel("Voice")
        await env.settle()
        cached_guild = bot.get_guild(guild.id)
        channel = bot.get_channel(voice_handle.id)
        sound = await cached_guild.create_sound("boop", MP3, volume=0.5, emoji="🦆")
        fetched = await cached_guild.fetch_sound(sound.id)
        await env.settle()

        with pytest.raises(discord.HTTPException) as error:
            await channel.send_soundboard_sound(fetched)
        assert error.value.status == 400
        assert error.value.code == 40032
        assert effects == []

        _connect_bot(env, guild.id, voice_handle.id)
        await env.settle()
        assert await channel.send_soundboard_sound(fetched) is None
        await env.settle()
        assert len(effects) == 1
        effect = effects[0]
        assert effect.channel.id == voice_handle.id
        assert effect.user.id == bot.user.id
        assert effect.sound.id == fetched.id
        assert effect.sound.volume == 0.5
        assert effect.emoji.name == "🦆"
        assert effect.animation_id == 0
        payload = [
            payload
            for kind, name, payload in env.backend.transcript
            if kind == "GATEWAY" and name == "VOICE_CHANNEL_EFFECT_SEND"
        ][-1]
        assert payload == {
            "channel_id": str(voice_handle.id),
            "guild_id": str(guild.id),
            "user_id": str(bot.user.id),
            "sound_id": str(fetched.id),
            "sound_volume": 0.5,
            "animation_type": 1,
            "animation_id": 0,
            "emoji": {"id": None, "name": "🦆", "animated": False},
        }
        sent = len(effects)
        _connect_bot(env, guild.id, voice_handle.id, self_mute=True)
        await env.settle()
        assert await channel.send_soundboard_sound(fetched) is None
        await env.settle()
        assert len(effects) == sent + 1

        for name in ("deaf", "self_deaf", "mute", "suppress"):
            _connect_bot(env, guild.id, voice_handle.id, **{name: True})
            await env.settle()
            with pytest.raises(discord.HTTPException) as error:
                await channel.send_soundboard_sound(fetched)
            assert error.value.status == 400
            assert error.value.code == 50167
            assert len(effects) == sent + 1

        _connect_bot(env, guild.id, voice_handle.id)
        await env.settle()
        for name in ("speak", "use_soundboard"):
            _deny_channel(env, voice_handle.id, name)
            with pytest.raises(discord.Forbidden) as error:
                await channel.send_soundboard_sound(fetched)
            assert error.value.code == 50013
            assert len(effects) == sent + 1
            _set_channel_overwrite(env, voice_handle.id)


async def test_pycord_send_external_and_default_sounds_and_target_errors():
    bot = discord.Bot(intents=discord.Intents.default())
    effects = []

    @bot.listen("on_voice_channel_effect_send")
    async def on_effect(effect):
        effects.append(effect)

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        other_guild = env.create_guild("Other")
        voice_handle = guild.create_voice_channel("Voice")
        text_handle = guild.create_text_channel("Text")
        stage_handle = guild.create_stage_channel("Stage")
        await env.settle()
        _connect_bot(env, guild.id, voice_handle.id)
        await env.settle()
        local = await bot.get_guild(guild.id).create_sound("local", MP3)
        remote = await bot.get_guild(other_guild.id).create_sound("remote", MP3)
        env.create_default_sound("quack", id=1, emoji_name="🦆")
        await env.settle()
        remote = await bot.get_guild(other_guild.id).fetch_sound(remote.id)
        default = (await bot.fetch_default_sounds())[0]
        channel = bot.get_channel(voice_handle.id)

        _deny_channel(env, voice_handle.id, "use_external_sounds")
        with pytest.raises(discord.Forbidden) as error:
            await channel.send_soundboard_sound(remote)
        assert error.value.code == 50013
        assert effects == []
        await channel.send_soundboard_sound(default)
        await env.settle()
        assert len(effects) == 1
        _set_channel_overwrite(env, voice_handle.id)
        await channel.send_soundboard_sound(remote)
        await env.settle()
        assert len(effects) == 2
        assert effects[-1].sound.id == remote.id

        guild.create_voice_channel("Disabled")
        disabled = guild.create_sound("disabled", available=False, sound_data=MP3)
        await env.settle()

        with pytest.raises(discord.HTTPException) as error:
            await bot.http.request(
                Route("POST", SEND_ROUTE, channel_id=text_handle.id),
                json={"sound_id": str(local.id)},
            )
        assert error.value.status == 400
        assert error.value.code == 50024
        with pytest.raises(discord.HTTPException) as error:
            await bot.http.request(
                Route("POST", SEND_ROUTE, channel_id=stage_handle.id),
                json={"sound_id": str(local.id)},
            )
        assert error.value.status == 400
        assert error.value.code == 50024
        with pytest.raises(discord.NotFound) as error:
            await bot.http.request(
                Route("POST", SEND_ROUTE, channel_id=123456789012345678),
                json={"sound_id": str(local.id)},
            )
        assert error.value.code == 10003
        with pytest.raises(discord.NotFound) as error:
            await bot.http.request(
                Route("POST", SEND_ROUTE, channel_id=voice_handle.id),
                json={"sound_id": "777777777777777777"},
            )
        assert error.value.code == 10097
        with pytest.raises(discord.NotFound) as error:
            await bot.http.request(
                Route("POST", SEND_ROUTE, channel_id=voice_handle.id),
                json={"sound_id": str(remote.id), "source_guild_id": "777777777777777777"},
            )
        assert error.value.code == 10004
        with pytest.raises(discord.HTTPException) as error:
            await bot.http.request(Route("POST", SEND_ROUTE, channel_id=voice_handle.id), json={})
        assert error.value.status == 400
        assert error.value.code == 50035
        with pytest.raises(discord.HTTPException) as error:
            await bot.http.request(
                Route("POST", SEND_ROUTE, channel_id=voice_handle.id),
                json={"sound_id": str(disabled.id)},
            )
        assert error.value.status == 400
        assert error.value.code == 50035
        with pytest.raises(mockcord.UnsupportedField) as error:
            await bot.http.request(
                Route("POST", SEND_ROUTE, channel_id=voice_handle.id),
                json={"sound_id": str(local.id), "unexpected": True},
            )
        assert error.value.fields == ["unexpected"]
        assert len(effects) == 2


async def test_pycord_sound_fixture_validation_is_atomic():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        await env.settle()
        expected_defaults = await bot.http.get_default_sounds()
        valid = guild.create_sound("valid", volume=0.25, emoji_name="🦆", sound_data=MP3)
        await env.settle()
        expected = await bot.http.get_all_guild_sounds(guild.id)
        assert expected["items"][0]["sound_id"] == str(valid.id)

        invalid = [
            {"name": "x"},
            {"name": "x" * 33},
            {"name": 1},
            {"name": "ok", "volume": True},
            {"name": "ok", "volume": "0.5"},
            {"name": "ok", "volume": -1},
            {"name": "ok", "volume": 2},
            {"name": "ok", "emoji_id": True},
            {"name": "ok", "emoji_id": 0},
            {"name": "ok", "emoji_id": 123456789012345678},
            {"name": "ok", "emoji_name": 3},
            {"name": "ok", "emoji_name": ""},
            {"name": "ok", "available": "yes"},
            {"name": "ok", "sound_data": "not bytes"},
            {"name": "ok", "sound_data": b""},
            {"name": "ok", "sound_data": b"x" * (512 * 1024 + 1)},
            {"name": "ok", "sound_data": b"not audio"},
            {"name": "ok", "sound_data": _make_mp3(200)},
            {"name": "ok", "sound_data": REAL_OPUS_5_3},
            {"name": "ok", "id": 0},
            {"name": "ok", "id": True},
            {"name": "ok", "id": valid.id},
        ]
        for kwargs in invalid:
            with pytest.raises(mockcord.SetupError):
                guild.create_sound(**kwargs)
            assert await bot.http.get_all_guild_sounds(guild.id) == expected
        invalid_defaults = [
            {"name": "x"},
            {"name": "ok", "id": 0},
            {"name": "ok", "id": -1},
            {"name": "ok", "id": True},
            {"name": "ok", "id": "1"},
            {"name": "ok", "volume": True},
            {"name": "ok", "volume": 2},
            {"name": "ok", "emoji_name": ""},
            {"name": "ok", "sound_data": b""},
            {"name": "ok", "sound_data": b"not audio"},
            {"name": "ok", "sound_data": _make_mp3(200)},
            {"name": "ok", "available": 1},
        ]
        for kwargs in invalid_defaults:
            with pytest.raises(mockcord.SetupError):
                env.create_default_sound(**kwargs)
            assert await bot.http.get_default_sounds() == expected_defaults
        env.create_default_sound("quack", id=1, emoji_name="🦆")
        with pytest.raises(mockcord.SetupError):
            env.create_default_sound("duplicate", id=1)
        recovered = guild.create_sound("recovered", id=1234)
        assert recovered.id == 1234
        assert (await bot.http.get_guild_sound(guild.id, 1234))["name"] == "recovered"


async def test_pycord_sound_duration_limit_accepts_mp3_and_ogg_within_limit():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        await env.settle()
        cached = bot.get_guild(guild.id)

        mp3 = _make_mp3(199)
        created = await cached.create_sound("mp3 limit", mp3)
        assert await created.file.read() == mp3

        tagged = _make_mp3(199, id3v2=True, id3v1=True)
        tagged_payload = await bot.http.request(
            Route("POST", SOUNDS_ROUTE, guild_id=guild.id),
            json={"name": "tagged mp3", "sound": _audio(tagged)},
        )
        assert tagged_payload["name"] == "tagged mp3"

        xing = _make_mp3_with_xing(199)
        xing_payload = await bot.http.request(
            Route("POST", SOUNDS_ROUTE, guild_id=guild.id),
            json={"name": "xing mp3", "sound": _audio(xing)},
        )
        assert xing_payload["name"] == "xing mp3"

        for name, data in (
            ("opus limit", REAL_OPUS_5_2),
            ("vorbis limit", REAL_VORBIS_5_2),
        ):
            payload = await bot.http.request(
                Route("POST", SOUNDS_ROUTE, guild_id=guild.id),
                json={"name": name, "sound": _audio(data, "audio/ogg")},
            )
            assert payload["name"] == name
            fetched = await bot.http.get_guild_sound(guild.id, int(payload["sound_id"]))
            assert fetched["name"] == name

        assert len((await bot.http.get_all_guild_sounds(guild.id))["items"]) == 5


async def test_pycord_real_encoder_audio_vectors_are_validated():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        await env.settle()
        accepted = (
            ("real mp3", REAL_MP3_5_2, "audio/mpeg"),
            ("real opus", REAL_OPUS_5_2, "audio/ogg"),
            ("real vorbis", REAL_VORBIS_5_2, "audio/ogg"),
            ("real opus long tags", REAL_OPUS_BIG_COMMENT, "audio/ogg"),
            ("real vorbis long tags", REAL_VORBIS_BIG_COMMENT, "audio/ogg"),
        )
        for name, data, mime in accepted:
            payload = await bot.http.request(
                Route("POST", SOUNDS_ROUTE, guild_id=guild.id),
                json={"name": name, "sound": _audio(data, mime)},
            )
            assert payload["name"] == name
        assert len((await bot.http.get_all_guild_sounds(guild.id))["items"]) == len(accepted)

        rejected = (
            ("real mp3 over", REAL_MP3_5_3, "audio/mpeg"),
            ("real opus over", REAL_OPUS_5_3, "audio/ogg"),
            ("real vorbis over", REAL_VORBIS_5_3, "audio/ogg"),
        )
        for name, data, mime in rejected:
            with pytest.raises(discord.HTTPException) as error:
                await bot.http.request(
                    Route("POST", SOUNDS_ROUTE, guild_id=guild.id),
                    json={"name": name, "sound": _audio(data, mime)},
                )
            assert error.value.status == 400
            assert error.value.code == 50035

        assert len((await bot.http.get_all_guild_sounds(guild.id))["items"]) == len(accepted)
        fixture_sound = guild.create_sound("real fixture", sound_data=REAL_MP3_5_2)
        assert fixture_sound.name == "real fixture"


async def test_pycord_sound_duration_limit_rejects_over_limit_audio_atomically():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        await env.settle()
        expected = await bot.http.get_all_guild_sounds(guild.id)
        expected_events = sum(
            1
            for kind, name, _payload in env.backend.transcript
            if kind == "GATEWAY" and name.startswith("GUILD_SOUNDBOARD_SOUND_")
        )
        expected_audit = len(env.backend.get_guild(guild.id).audit_log_entries)

        cases = (
            ("mp3 over", _make_mp3(200), "audio/mpeg"),
            ("xing over", _make_mp3_with_xing(200), "audio/mpeg"),
            ("opus over", REAL_OPUS_5_3, "audio/ogg"),
            ("vorbis over", REAL_VORBIS_5_3, "audio/ogg"),
        )
        for name, data, mime in cases:
            with pytest.raises(discord.HTTPException) as error:
                await bot.http.request(
                    Route("POST", SOUNDS_ROUTE, guild_id=guild.id),
                    json={"name": name, "sound": _audio(data, mime)},
                )
            assert error.value.status == 400
            assert error.value.code == 50035
            assert await bot.http.get_all_guild_sounds(guild.id) == expected
            assert (
                sum(
                    1
                    for kind, event, _payload in env.backend.transcript
                    if kind == "GATEWAY" and event.startswith("GUILD_SOUNDBOARD_SOUND_")
                )
                == expected_events
            )
            assert len(env.backend.get_guild(guild.id).audit_log_entries) == expected_audit


async def test_pycord_sound_audio_parsing_rejects_invalid_and_truncated_data():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        await env.settle()
        expected = await bot.http.get_all_guild_sounds(guild.id)
        valid_ogg = REAL_OPUS_5_2
        corrupt_ogg = bytearray(valid_ogg)
        corrupt_ogg[-1] ^= 0xFF
        missing_eos = _ogg_without_last_page(REAL_OPUS_5_2)
        cases = (
            ("not mp3", b"not mp3", "audio/mpeg"),
            ("not ogg", b"not ogg", "audio/ogg"),
            ("missing mp3 frames", _ID3V2_EMPTY, "audio/mpeg"),
            ("truncated mp3 frame", _make_mp3(1)[:-1], "audio/mpeg"),
            (
                "truncated id3v2",
                b"ID3\x04\x00\x00\x00\x00\x10\x00" + _MP3_FRAME,
                "audio/mpeg",
            ),
            (
                "invalid mp3 bitrate",
                bytes([0xFF, 0xFB, 0xF0, 0x00]) + b"\x00" * 100,
                "audio/mpeg",
            ),
            ("mp3 trailing garbage", _make_mp3(1) + b"junk", "audio/mpeg"),
            ("xing without audio frames", _make_mp3_with_xing(0), "audio/mpeg"),
            ("ogg signature only", b"OggS" + b"\x00" * 23, "audio/ogg"),
            ("truncated ogg page", valid_ogg[:-1], "audio/ogg"),
            ("ogg checksum mismatch", bytes(corrupt_ogg), "audio/ogg"),
            ("ogg missing eos", missing_eos, "audio/ogg"),
            (
                "ogg unsupported codec",
                _ogg_page(b"NotAnAudioCodec", header_type=0x02),
                "audio/ogg",
            ),
            ("ogg zero duration", _ogg_with_last_granule(REAL_OPUS_5_2, 312), "audio/ogg"),
            ("vorbis zero duration", _ogg_with_last_granule(REAL_VORBIS_5_2, 0), "audio/ogg"),
            ("mime mismatch", valid_ogg, "audio/mpeg"),
        )
        for name, data, mime in cases:
            with pytest.raises(discord.HTTPException) as error:
                await bot.http.request(
                    Route("POST", SOUNDS_ROUTE, guild_id=guild.id),
                    json={"name": name, "sound": _audio(data, mime)},
                )
            assert error.value.status == 400
            assert error.value.code == 50035
            assert await bot.http.get_all_guild_sounds(guild.id) == expected
        assert env.backend.get_guild(guild.id).audit_log_entries == []


async def test_pycord_sound_duration_permissions_and_stage_channel_regression():
    bot = discord.Bot(intents=discord.Intents.default())
    effects = []

    @bot.listen("on_voice_channel_effect_send")
    async def on_effect(effect):
        effects.append(effect)

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        stage_handle = guild.create_stage_channel("Stage")
        await env.settle()
        cached = bot.get_guild(guild.id)
        stage = bot.get_channel(stage_handle.id)
        assert isinstance(stage, discord.StageChannel)
        assert not hasattr(stage, "send_soundboard_sound")
        _connect_bot(env, guild.id, stage_handle.id)
        await env.settle()
        sound = await cached.create_sound("boop", MP3)

        with pytest.raises(discord.HTTPException) as error:
            await bot.http.request(
                Route("POST", SEND_ROUTE, channel_id=stage_handle.id),
                json={"sound_id": str(sound.id)},
            )
        assert error.value.status == 400
        assert error.value.code == 50024
        await env.settle()
        assert effects == []

        original = _bot_permissions(env, guild.id)
        _set_bot_permissions(env, guild.id, original & ~CREATE_EXPRESSIONS)
        with pytest.raises(discord.Forbidden) as error:
            await cached.create_sound("blocked", _make_mp3(200))
        assert error.value.code == 50013
        assert [item["sound_id"] for item in (await bot.http.get_all_guild_sounds(guild.id))["items"]] == [
            str(sound.id)
        ]


async def test_pycord_request_soundboard_sounds_answers_with_documented_events():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild("Requested")
        other = env.create_guild("Other")
        unknown_guild = 999999999999999999
        await env.settle()
        guild_sound = env.backend.create_soundboard_sound(
            guild.id, "guild sound", bot.user.id, sound_data=MP3
        )
        other_sound = env.backend.create_soundboard_sound(
            other.id, "other sound", bot.user.id, sound_data=MP3
        )
        await env.settle()

        before = len(env.backend.transcript)
        await bot.ws.request_soundboard_sounds([guild.id, unknown_guild])

        events = [
            payload
            for kind, name, payload in env.backend.transcript[before:]
            if kind == "GATEWAY" and name == "SOUNDBOARD_SOUNDS"
        ]
        assert len(events) == 1
        assert events[0]["guild_id"] == str(guild.id)
        assert len(events[0]["soundboard_sounds"]) == 1
        emitted = events[0]["soundboard_sounds"][0]
        assert emitted["name"] == "guild sound"
        assert emitted["sound_id"] == str(guild_sound.id)
        assert emitted["volume"] == 1.0
        assert emitted["emoji_id"] is None
        assert emitted["emoji_name"] is None
        assert emitted["available"] is True
        assert emitted["guild_id"] == str(guild.id)
        assert emitted["user"]["id"] == str(bot.user.id)
        assert "user_id" not in emitted
        assert all(item["sound_id"] != str(other_sound.id) for item in events[0]["soundboard_sounds"])

        assert bot.get_sound(guild_sound.id) is not None
        assert bot.get_sound(guild_sound.id).name == "guild sound"
        assert bot.get_sound(guild_sound.id).user.id == bot.user.id
