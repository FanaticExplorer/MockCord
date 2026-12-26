"""Soundboard routes: default sounds, guild sound CRUD and voice playback."""

from __future__ import annotations

import base64
import binascii
import math
from typing import Any

from ...backend import errors, serializers
from ...backend.audio import (
    MAX_SOUNDBOARD_DURATION,
    AudioParseError,
    parse_mp3,
    parse_ogg,
)
from ...backend.permissions import flag
from ...enums import AuditLogAction, ChannelType
from ..router import RequestContext, route

_SOUND_FIELDS = ("name", "sound", "volume", "emoji_id", "emoji_name")
_PATCH_FIELDS = ("name", "volume", "emoji_id", "emoji_name")
_SOUND_MIME_TYPES = frozenset({"audio/mpeg", "audio/ogg"})


def _snowflake(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise errors.invalid_form_body(f"{field} must be a snowflake")
    if isinstance(value, str) and not value.isdigit():
        raise errors.invalid_form_body(f"{field} must be a snowflake")
    parsed = int(value)
    if parsed <= 0:
        raise errors.invalid_form_body(f"{field} must be a snowflake")
    return parsed


def _name(value: Any) -> str:
    if not isinstance(value, str) or not 2 <= len(value) <= 32:
        raise errors.invalid_form_body("name must be a string of 2-32 characters")
    return value


def _volume(value: Any) -> float:
    if value is None:
        return 1.0
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or not 0 <= value <= 1
    ):
        raise errors.invalid_form_body("volume must be a number between 0 and 1")
    return float(value)


def _emoji_id(ctx: RequestContext, guild: Any, value: Any) -> int | None:
    if value is None:
        return None
    emoji_id = _snowflake(value, "emoji_id")
    if emoji_id not in guild.emojis:
        raise errors.unknown_emoji()
    return emoji_id


def _emoji_name(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value:
        raise errors.invalid_form_body("emoji_name must be a non-empty string or null")
    return value


def _sound_data(value: Any) -> bytes:
    if not isinstance(value, str):
        raise errors.invalid_form_body("sound must be an audio data URI")
    header, separator, encoded = value.partition(",")
    if not separator or not header.startswith("data:") or not header.endswith(";base64"):
        raise errors.invalid_form_body("sound must be a base64 audio data URI")
    mime = header[5:-7]
    if mime not in _SOUND_MIME_TYPES:
        raise errors.invalid_form_body("sound must be MP3 or Ogg audio")
    try:
        data = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        raise errors.invalid_form_body("sound must contain valid base64 data") from None
    if not data:
        raise errors.invalid_form_body("sound must not be empty")
    if len(data) > 512 * 1024:
        raise errors.invalid_form_body("sound must be 512 KiB or smaller")
    try:
        duration = parse_mp3(data) if mime == "audio/mpeg" else parse_ogg(data)
    except AudioParseError:
        if mime == "audio/mpeg":
            raise errors.invalid_form_body("sound is not valid MP3 audio") from None
        raise errors.invalid_form_body("sound is not valid Ogg audio") from None
    if duration > MAX_SOUNDBOARD_DURATION:
        raise errors.invalid_form_body("sound must not exceed 5.2 seconds")
    return data


def _includes_user(ctx: RequestContext, guild: Any) -> bool:
    backend = ctx.backend
    permissions = backend.compute_permissions(guild.id, backend.bot_user.id)
    return bool(permissions & (flag("create_guild_expressions") | flag("manage_guild_expressions")))


def _require_sound_write(ctx: RequestContext, guild: Any, sound: Any) -> None:
    if sound.user_id == ctx.backend.bot_user.id:
        ctx.require_any_guild_permissions(guild.id, "create_guild_expressions", "manage_guild_expressions")
    else:
        ctx.require_guild_permissions(guild.id, "manage_guild_expressions")


@route("GET", "/soundboard-default-sounds")
def list_default_sounds(ctx: RequestContext) -> Any:
    return [
        serializers.soundboard_sound_payload(ctx.backend, sound)
        for sound in ctx.backend.default_soundboard_sounds.values()
    ]


@route("GET", "/guilds/{guild_id}/soundboard-sounds")
def list_guild_sounds(ctx: RequestContext) -> Any:
    backend = ctx.backend
    guild = backend.get_guild(ctx.int_arg("guild_id"))
    include_user = _includes_user(ctx, guild)
    return {
        "items": [
            serializers.soundboard_sound_payload(backend, sound, include_user=include_user)
            for sound in guild.sounds.values()
        ]
    }


@route("POST", "/guilds/{guild_id}/soundboard-sounds")
def create_guild_sound(ctx: RequestContext) -> Any:
    backend = ctx.backend
    guild = backend.get_guild(ctx.int_arg("guild_id"))
    ctx.require_guild_permissions(guild.id, "create_guild_expressions")
    body = ctx.fields(*_SOUND_FIELDS)
    missing = [field for field in ("name", "sound") if field not in body]
    if missing:
        raise errors.invalid_form_body(f"required soundboard sound fields: {', '.join(missing)}")
    name = _name(body["name"])
    sound_data = _sound_data(body["sound"])
    volume = _volume(body.get("volume"))
    emoji_id = _emoji_id(ctx, guild, body.get("emoji_id"))
    emoji_name = _emoji_name(body.get("emoji_name"))
    if len(guild.sounds) >= backend.soundboard_limit(guild.id):
        raise errors.soundboard_limit_reached()
    sound = backend.create_soundboard_sound(
        guild.id,
        name,
        backend.bot_user.id,
        volume=volume,
        emoji_id=emoji_id,
        emoji_name=emoji_name,
        sound_data=sound_data,
        _sound_data_validated=True,
    )
    changes: list[dict[str, Any]] = [
        {"key": "name", "new_value": sound.name},
        {"key": "volume", "new_value": sound.volume},
    ]
    if sound.emoji_id is not None:
        changes.append({"key": "emoji_id", "new_value": str(sound.emoji_id)})
    if sound.emoji_name is not None:
        changes.append({"key": "emoji_name", "new_value": sound.emoji_name})
    backend.record_audit_log(
        guild.id,
        AuditLogAction.SOUNDBOARD_SOUND_CREATE,
        target_id=sound.id,
        changes=changes,
        reason=ctx.reason,
    )
    return serializers.soundboard_sound_payload(backend, sound, include_user=True)


@route("GET", "/guilds/{guild_id}/soundboard-sounds/{sound_id}")
def get_guild_sound(ctx: RequestContext) -> Any:
    backend = ctx.backend
    guild = backend.get_guild(ctx.int_arg("guild_id"))
    sound = backend.get_soundboard_sound(guild.id, ctx.int_arg("sound_id"))
    return serializers.soundboard_sound_payload(backend, sound, include_user=_includes_user(ctx, guild))


@route("PATCH", "/guilds/{guild_id}/soundboard-sounds/{sound_id}")
def edit_guild_sound(ctx: RequestContext) -> Any:
    backend = ctx.backend
    guild = backend.get_guild(ctx.int_arg("guild_id"))
    sound = backend.get_soundboard_sound(guild.id, ctx.int_arg("sound_id"))
    _require_sound_write(ctx, guild, sound)
    body = ctx.fields(*_PATCH_FIELDS)
    changes: dict[str, Any] = {}
    if "name" in body:
        changes["name"] = _name(body["name"])
    if "volume" in body:
        changes["volume"] = _volume(body["volume"])
    id_present = "emoji_id" in body
    name_present = "emoji_name" in body
    if id_present or name_present:
        new_emoji_id = _emoji_id(ctx, guild, body["emoji_id"]) if id_present else None
        new_emoji_name = _emoji_name(body["emoji_name"]) if name_present else None
        if id_present and name_present and new_emoji_id is not None and new_emoji_name is not None:
            raise errors.invalid_form_body("emoji_id and emoji_name cannot both be set")
        if id_present:
            changes["emoji_id"] = new_emoji_id
            if new_emoji_id is not None:
                changes["emoji_name"] = None
        if name_present:
            changes["emoji_name"] = new_emoji_name
            if new_emoji_name is not None:
                changes["emoji_id"] = None
    effective = {key: value for key, value in changes.items() if getattr(sound, key) != value}
    if not effective:
        return serializers.soundboard_sound_payload(backend, sound, include_user=True)
    old_values = {key: getattr(sound, key) for key in effective}
    sound = backend.edit_soundboard_sound(guild.id, sound.id, effective)
    audit_changes: list[dict[str, Any]] = []
    for key in effective:
        old_value = old_values[key]
        new_value = getattr(sound, key)
        if key == "emoji_id":
            old_value = str(old_value) if old_value is not None else None
            new_value = str(new_value) if new_value is not None else None
        audit_changes.append({"key": key, "old_value": old_value, "new_value": new_value})
    backend.record_audit_log(
        guild.id,
        AuditLogAction.SOUNDBOARD_SOUND_UPDATE,
        target_id=sound.id,
        changes=audit_changes,
        reason=ctx.reason,
    )
    return serializers.soundboard_sound_payload(backend, sound, include_user=True)


@route("DELETE", "/guilds/{guild_id}/soundboard-sounds/{sound_id}")
def delete_guild_sound(ctx: RequestContext) -> None:
    backend = ctx.backend
    guild = backend.get_guild(ctx.int_arg("guild_id"))
    sound = backend.get_soundboard_sound(guild.id, ctx.int_arg("sound_id"))
    _require_sound_write(ctx, guild, sound)
    backend.delete_soundboard_sound(guild.id, sound.id)
    backend.record_audit_log(
        guild.id,
        AuditLogAction.SOUNDBOARD_SOUND_DELETE,
        target_id=sound.id,
        changes=[{"key": "name", "old_value": sound.name}],
        reason=ctx.reason,
    )


@route("POST", "/channels/{channel_id}/send-soundboard-sound")
def send_soundboard_sound(ctx: RequestContext) -> None:
    backend = ctx.backend
    channel = backend.get_channel(ctx.int_arg("channel_id"))
    if channel.type != ChannelType.VOICE or channel.guild_id is None:
        raise errors.cannot_execute_on_channel_type()
    guild = backend.get_guild(channel.guild_id)
    ctx.require_channel_permissions(channel.id, "speak", "use_soundboard")
    body = ctx.fields("sound_id", "source_guild_id")
    if "sound_id" not in body:
        raise errors.invalid_form_body("sound_id: This field is required")
    sound_id = _snowflake(body["sound_id"], "sound_id")
    source_guild_id = (
        None
        if body.get("source_guild_id") is None
        else _snowflake(body["source_guild_id"], "source_guild_id")
    )
    if source_guild_id is not None:
        source = backend.get_guild(source_guild_id)
        sound = source.sounds.get(sound_id)
    else:
        sound = guild.sounds.get(sound_id) or backend.default_soundboard_sounds.get(sound_id)
    if sound is None:
        raise errors.unknown_sound()
    if sound.guild_id is not None and sound.guild_id != guild.id:
        ctx.require_channel_permissions(channel.id, "use_external_sounds")
    if not sound.available:
        raise errors.invalid_form_body("soundboard sound is not available")
    voice = guild.voice_states.get(backend.bot_user.id)
    if voice is None or voice.channel_id != channel.id:
        raise errors.target_not_connected_to_voice()
    if voice.deaf or voice.self_deaf or voice.mute or voice.suppress:
        raise errors.cannot_send_voice_effect()
    backend.send_soundboard_sound(channel.id, sound)
