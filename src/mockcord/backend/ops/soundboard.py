"""Guild and default soundboard sound state."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from .. import audio, errors, serializers
from ..models import SoundboardSound
from .base import BackendBase

MAX_SOUND_BYTES = 512 * 1024
_TIER_LIMITS = {0: 8, 1: 24, 2: 36, 3: 48}


def _fixture_name(value: Any, label: str = "name") -> str:
    if not isinstance(value, str) or not 2 <= len(value) <= 32:
        raise errors.SetupError(f"{label} must be a string of 2-32 characters")
    return value


def _fixture_volume(value: Any) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or not 0 <= value <= 1
    ):
        raise errors.SetupError("volume must be a finite number between 0 and 1")
    return float(value)


def _fixture_emoji_id(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise errors.SetupError("emoji_id must be a positive snowflake or None")
    return value


def _fixture_emoji_name(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value:
        raise errors.SetupError("emoji_name must be a non-empty string or None")
    return value


def _fixture_sound_data(value: Any, *, validate_audio: bool = True) -> bytes | None:
    if value is None:
        return None
    if not isinstance(value, (bytes, bytearray)):
        raise errors.SetupError("sound_data must be bytes or None")
    data = bytes(value)
    if not 0 < len(data) <= MAX_SOUND_BYTES:
        raise errors.SetupError("sound_data must be between 1 byte and 512 KiB")
    if validate_audio:
        try:
            audio.validate_soundboard_audio(data)
        except audio.AudioParseError:
            raise errors.SetupError(
                "sound_data must be valid MP3 or Ogg audio no longer than 5.2 seconds"
            ) from None
    return data


class SoundboardMixin(BackendBase):
    def soundboard_limit(self, guild_id: int) -> int:
        guild = self.get_guild(guild_id)
        if "MORE_SOUNDBOARD" in guild.features:
            return 96
        return _TIER_LIMITS.get(guild.premium_tier, 8)

    def get_soundboard_sound(self, guild_id: int, sound_id: int) -> SoundboardSound:
        sound = self.get_guild(guild_id).sounds.get(sound_id)
        if sound is None:
            raise errors.unknown_sound()
        return sound

    def create_soundboard_sound(
        self,
        guild_id: int,
        name: str,
        user_id: int,
        *,
        volume: float = 1.0,
        emoji_id: int | None = None,
        emoji_name: str | None = None,
        sound_data: bytes | None = None,
        available: bool = True,
        id: int | None = None,
        _sound_data_validated: bool = False,
    ) -> SoundboardSound:
        guild = self.get_guild(guild_id)
        _fixture_name(name)
        normalized_volume = _fixture_volume(volume)
        normalized_emoji_id = _fixture_emoji_id(emoji_id)
        normalized_emoji_name = _fixture_emoji_name(emoji_name)
        if normalized_emoji_id is not None and normalized_emoji_id not in guild.emojis:
            raise errors.SetupError("emoji_id must belong to the guild")
        if user_id not in self.users:
            raise errors.SetupError("sound user must exist")
        if not isinstance(available, bool):
            raise errors.SetupError("available must be a boolean")
        data = _fixture_sound_data(sound_data, validate_audio=not _sound_data_validated)
        sound_id = self.snowflake() if id is None else self.reserve_id(id)
        sound = SoundboardSound(
            id=sound_id,
            name=name,
            volume=normalized_volume,
            emoji_id=normalized_emoji_id,
            emoji_name=normalized_emoji_name,
            guild_id=guild_id,
            user_id=user_id,
            available=available,
        )
        guild.sounds[sound_id] = sound
        if data is not None:
            self.cdn.store_sound(sound_id, data)
        self.emit(
            "GUILD_SOUNDBOARD_SOUND_CREATE",
            serializers.soundboard_sound_payload(self, sound, include_user=True),
        )
        return sound

    def edit_soundboard_sound(
        self, guild_id: int, sound_id: int, changes: Mapping[str, Any]
    ) -> SoundboardSound:
        sound = self.get_soundboard_sound(guild_id, sound_id)
        unknown = changes.keys() - {"name", "volume", "emoji_id", "emoji_name"}
        if unknown:
            raise errors.invalid_form_body("Unknown soundboard sound field")
        for attr, value in changes.items():
            setattr(sound, attr, value)
        self.emit(
            "GUILD_SOUNDBOARD_SOUND_UPDATE",
            serializers.soundboard_sound_payload(self, sound, include_user=True),
        )
        return sound

    def delete_soundboard_sound(self, guild_id: int, sound_id: int) -> SoundboardSound:
        sound = self.get_soundboard_sound(guild_id, sound_id)
        del self.get_guild(guild_id).sounds[sound_id]
        self.emit(
            "GUILD_SOUNDBOARD_SOUND_DELETE",
            {"sound_id": str(sound_id), "guild_id": str(guild_id)},
        )
        return sound

    def create_default_soundboard_sound(
        self,
        name: str,
        *,
        id: int | None = None,
        volume: float = 1.0,
        emoji_id: int | None = None,
        emoji_name: str | None = None,
        sound_data: bytes | None = None,
        available: bool = True,
    ) -> SoundboardSound:
        _fixture_name(name)
        normalized_volume = _fixture_volume(volume)
        normalized_emoji_id = _fixture_emoji_id(emoji_id)
        normalized_emoji_name = _fixture_emoji_name(emoji_name)
        if not isinstance(available, bool):
            raise errors.SetupError("available must be a boolean")
        data = _fixture_sound_data(sound_data)
        sound_id = self.snowflake() if id is None else self.reserve_id(id)
        if sound_id in self.default_soundboard_sounds:
            raise errors.SetupError("default sound id is already in use")
        sound = SoundboardSound(
            id=sound_id,
            name=name,
            volume=normalized_volume,
            emoji_id=normalized_emoji_id,
            emoji_name=normalized_emoji_name,
            available=available,
        )
        self.default_soundboard_sounds[sound_id] = sound
        if data is not None:
            self.cdn.store_sound(sound_id, data)
        return sound

    def send_soundboard_sound(self, channel_id: int, sound: SoundboardSound) -> None:
        channel = self.get_channel(channel_id)
        self.emit(
            "VOICE_CHANNEL_EFFECT_SEND",
            serializers.voice_channel_effect_sound_payload(self, channel, sound, self.bot_user.id),
        )
