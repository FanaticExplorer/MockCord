"""Guild emojis, application emojis and stickers."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from .. import errors, serializers
from ..models import GuildEmoji, StandardSticker, Sticker, StickerPack
from .base import BackendBase

_STICKER_INPUT_FIELDS = frozenset({"id", "name", "description", "tags", "format_type", "sort_value"})


def _snowflake(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 < value < 1 << 64:
        raise errors.SetupError(f"{name} must be a positive 64-bit snowflake")
    return value


class ExpressionsMixin(BackendBase):
    # ------------------------------------------------------------- emojis

    def create_emoji(
        self, guild_id: int, name: str, user_id: int, *, animated: bool = False, role_ids: Iterable[int] = ()
    ) -> GuildEmoji:
        guild = self.get_guild(guild_id)
        emoji = GuildEmoji(
            id=self.snowflake(), name=name, user_id=user_id, animated=animated, role_ids=list(role_ids)
        )
        guild.emojis[emoji.id] = emoji
        self._emit_emojis_update(guild_id)
        return emoji

    def get_emoji(self, guild_id: int, emoji_id: int) -> GuildEmoji:
        emoji = self.get_guild(guild_id).emojis.get(emoji_id)
        if emoji is None:
            raise errors.unknown_emoji()
        return emoji

    def edit_emoji(self, guild_id: int, emoji_id: int, changes: Mapping[str, Any]) -> GuildEmoji:
        emoji = self.get_emoji(guild_id, emoji_id)
        for attr, value in changes.items():
            setattr(emoji, attr, value)
        self._emit_emojis_update(guild_id)
        return emoji

    def delete_emoji(self, guild_id: int, emoji_id: int) -> None:
        guild = self.get_guild(guild_id)
        self.get_emoji(guild_id, emoji_id)
        del guild.emojis[emoji_id]
        self._emit_emojis_update(guild_id)

    def _emit_emojis_update(self, guild_id: int) -> None:
        guild = self.get_guild(guild_id)
        self.emit(
            "GUILD_EMOJIS_UPDATE",
            {
                "guild_id": str(guild_id),
                "emojis": [serializers.guild_emoji_payload(self, e) for e in guild.emojis.values()],
            },
        )

    # --------------------------------------------------- application emojis
    # Application-owned emojis are not scoped to a guild and are not announced
    # over the gateway — they only exist via the REST API a bot polls.

    def create_application_emoji(self, name: str, *, animated: bool = False) -> GuildEmoji:
        emoji = GuildEmoji(id=self.snowflake(), name=name, user_id=self.bot_user.id, animated=animated)
        self.application_emojis[emoji.id] = emoji
        return emoji

    def get_application_emoji(self, emoji_id: int) -> GuildEmoji:
        emoji = self.application_emojis.get(emoji_id)
        if emoji is None:
            raise errors.unknown_emoji()
        return emoji

    def edit_application_emoji(self, emoji_id: int, name: str | None) -> GuildEmoji:
        emoji = self.get_application_emoji(emoji_id)
        if name is not None:  # Pycord omits unchanged fields (e.g. a roles-only edit)
            emoji.name = name
        return emoji

    def delete_application_emoji(self, emoji_id: int) -> None:
        self.get_application_emoji(emoji_id)
        del self.application_emojis[emoji_id]

    # ------------------------------------------------------------- stickers

    def create_sticker(
        self,
        guild_id: int,
        name: str,
        user_id: int,
        *,
        description: str | None = None,
        tags: str = "",
        format_type: int = 1,
        file_data: bytes | None = None,
        filename: str | None = None,
        content_type: str | None = None,
    ) -> Sticker:
        if isinstance(format_type, bool) or format_type not in {1, 2, 3, 4}:
            raise errors.invalid_form_body("format_type must be a supported sticker format")
        guild = self.get_guild(guild_id)
        sticker_id = self.snowflake()
        sticker = Sticker(
            id=sticker_id,
            name=name,
            guild_id=guild_id,
            user_id=user_id,
            description=description,
            tags=tags,
            format_type=format_type,
            url=self.cdn.store_sticker(sticker_id, format_type, file_data) if file_data is not None else None,
            filename=filename,
            content_type=content_type,
            size=len(file_data) if file_data is not None else 0,
        )
        guild.stickers[sticker.id] = sticker
        self._emit_stickers_update(guild_id)
        return sticker

    def get_sticker(self, guild_id: int, sticker_id: int) -> Sticker:
        sticker = self.get_guild(guild_id).stickers.get(sticker_id)
        if sticker is None:
            raise errors.unknown_sticker()
        return sticker

    def edit_sticker(self, guild_id: int, sticker_id: int, changes: Mapping[str, Any]) -> Sticker:
        sticker = self.get_sticker(guild_id, sticker_id)
        for attr, value in changes.items():
            setattr(sticker, attr, value)
        self._emit_stickers_update(guild_id)
        return sticker

    def delete_sticker(self, guild_id: int, sticker_id: int) -> None:
        guild = self.get_guild(guild_id)
        self.get_sticker(guild_id, sticker_id)
        del guild.stickers[sticker_id]
        self._emit_stickers_update(guild_id)

    def find_standard_sticker(self, sticker_id: int) -> StandardSticker | None:
        for pack in self.sticker_packs.values():
            for sticker in pack.stickers:
                if sticker.id == sticker_id:
                    return sticker
        return None

    def create_sticker_pack(
        self,
        name: str,
        *,
        description: str,
        sku_id: int | None = None,
        id: int | None = None,
        cover_sticker_id: int | None = None,
        banner_asset_id: int | None = None,
        stickers: Sequence[Mapping[str, Any]] = (),
    ) -> StickerPack:
        if not isinstance(name, str):
            raise errors.SetupError("sticker pack name must be a string")
        if not isinstance(description, str):
            raise errors.SetupError("sticker pack description must be a string")
        if id is not None:
            _snowflake(id, "id")
            if id in self._reserved_ids:
                raise errors.SetupError(f"id {id} is already reserved")
        if sku_id is not None:
            _snowflake(sku_id, "sku_id")
        for label, value in (("cover_sticker_id", cover_sticker_id), ("banner_asset_id", banner_asset_id)):
            if value is not None:
                _snowflake(value, label)
        if isinstance(stickers, (str, bytes, Mapping)):
            raise errors.SetupError("stickers must be a sequence of mappings")
        try:
            items = list(stickers)
        except TypeError:
            raise errors.SetupError("stickers must be a sequence of mappings") from None

        normalized: list[dict[str, Any]] = []
        explicit_ids: set[int] = set()
        for index, item in enumerate(items):
            if not isinstance(item, Mapping):
                raise errors.SetupError(f"sticker {index} must be a mapping")
            unsupported = sorted(set(item) - _STICKER_INPUT_FIELDS)
            if unsupported:
                raise errors.SetupError(f"sticker {index} has unsupported field(s): {', '.join(unsupported)}")
            if "name" not in item or not isinstance(item["name"], str):
                raise errors.SetupError(f"sticker {index} name must be a string")
            sticker_description = item.get("description")
            if sticker_description is not None and not isinstance(sticker_description, str):
                raise errors.SetupError(f"sticker {index} description must be a string or None")
            tags = item.get("tags", "")
            if not isinstance(tags, str):
                raise errors.SetupError(f"sticker {index} tags must be a string")
            format_type = item.get("format_type", 1)
            if (
                isinstance(format_type, bool)
                or not isinstance(format_type, int)
                or format_type not in {1, 2, 3, 4}
            ):
                raise errors.SetupError(f"sticker {index} format_type must be 1, 2, 3, or 4")
            sort_value = item.get("sort_value")
            if sort_value is not None and (isinstance(sort_value, bool) or not isinstance(sort_value, int)):
                raise errors.SetupError(f"sticker {index} sort_value must be an integer or None")
            sticker_id = item.get("id")
            if sticker_id is not None:
                _snowflake(sticker_id, f"sticker {index} id")
                if sticker_id in self._reserved_ids or sticker_id in explicit_ids:
                    raise errors.SetupError(f"sticker id {sticker_id} is already reserved")
                if sticker_id == id:
                    raise errors.SetupError(f"sticker id {sticker_id} is already reserved")
                explicit_ids.add(sticker_id)
            normalized.append(
                {
                    "id": sticker_id,
                    "name": item["name"],
                    "description": sticker_description,
                    "tags": tags,
                    "format_type": format_type,
                    "sort_value": sort_value,
                }
            )

        pack_id = self.snowflake() if id is None else self.reserve_id(id)
        pack_sku_id = self.snowflake() if sku_id is None else sku_id
        stickers_models: list[StandardSticker] = []
        for item in normalized:
            sticker_id = self.snowflake() if item["id"] is None else self.reserve_id(item["id"])
            stickers_models.append(
                StandardSticker(
                    id=sticker_id,
                    name=item["name"],
                    pack_id=pack_id,
                    description=item["description"],
                    tags=item["tags"],
                    format_type=item["format_type"],
                    sort_value=item["sort_value"],
                )
            )
        pack = StickerPack(
            id=pack_id,
            name=name,
            description=description,
            sku_id=pack_sku_id,
            stickers=stickers_models,
            cover_sticker_id=cover_sticker_id,
            banner_asset_id=banner_asset_id,
        )
        self.sticker_packs[pack.id] = pack
        return pack

    def _emit_stickers_update(self, guild_id: int) -> None:
        guild = self.get_guild(guild_id)
        self.emit(
            "GUILD_STICKERS_UPDATE",
            {
                "guild_id": str(guild_id),
                "stickers": [serializers.sticker_payload(self, s) for s in guild.stickers.values()],
            },
        )
