import discord
import pytest

import mockcord


def _pack_kwargs(**overrides):
    kwargs = {
        "name": "Fixture Pack",
        "description": "A local fixture pack",
        "id": 900001,
        "sku_id": 900002,
        "cover_sticker_id": 910001,
        "banner_asset_id": 900003,
        "stickers": [
            {
                "id": 910001,
                "name": "Wave",
                "description": "Waves hello",
                "tags": "wave, hi, :wave",
                "format_type": 1,
                "sort_value": 2,
            }
        ],
    }
    kwargs.update(overrides)
    return kwargs


async def test_pycord_sticker_packs_start_empty_and_round_trip_through_sdk():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        assert await bot.fetch_premium_sticker_packs() == []
        assert await bot.http.list_premium_sticker_packs() == {"sticker_packs": []}

        env.create_sticker_pack(
            "Fixture Pack",
            description="A local fixture pack",
            id=900001,
            sku_id=900002,
            cover_sticker_id=910001,
            banner_asset_id=900003,
            stickers=[
                {
                    "id": 910001,
                    "name": "Wave",
                    "description": "Waves hello",
                    "tags": "wave, hi, :wave",
                    "format_type": 1,
                    "sort_value": 2,
                },
                {
                    "id": 910002,
                    "name": "Sparkle",
                    "description": None,
                    "tags": "sparkle",
                    "format_type": 3,
                    "sort_value": 1,
                },
            ],
        )

        assert await bot.http.list_premium_sticker_packs() == {
            "sticker_packs": [
                {
                    "id": "900001",
                    "stickers": [
                        {
                            "id": "910001",
                            "name": "Wave",
                            "description": "Waves hello",
                            "tags": "wave, hi, :wave",
                            "type": 1,
                            "format_type": 1,
                            "pack_id": "900001",
                            "sort_value": 2,
                        },
                        {
                            "id": "910002",
                            "name": "Sparkle",
                            "description": None,
                            "tags": "sparkle",
                            "type": 1,
                            "format_type": 3,
                            "pack_id": "900001",
                            "sort_value": 1,
                        },
                    ],
                    "name": "Fixture Pack",
                    "sku_id": "900002",
                    "description": "A local fixture pack",
                    "cover_sticker_id": "910001",
                    "banner_asset_id": "900003",
                }
            ]
        }

        packs = await bot.fetch_premium_sticker_packs()
        assert len(packs) == 1
        pack = packs[0]
        assert isinstance(pack, discord.StickerPack)
        assert pack.id == 900001
        assert pack.name == "Fixture Pack"
        assert pack.description == "A local fixture pack"
        assert pack.sku_id == 900002
        assert pack.cover_sticker_id == 910001
        assert pack.cover_sticker.id == 910001
        assert pack.banner.url.endswith("/900003.png")
        assert [type(sticker) for sticker in pack.stickers] == [
            discord.StandardSticker,
            discord.StandardSticker,
        ]
        wave, sparkle = pack.stickers
        assert (wave.id, wave.name, wave.description, wave.tags) == (
            910001,
            "Wave",
            "Waves hello",
            ["wave", "hi", ":wave"],
        )
        assert wave.format is discord.StickerFormatType.png
        assert (wave.pack_id, wave.sort_value) == (900001, 2)
        assert (sparkle.id, sparkle.name, sparkle.description, sparkle.tags) == (
            910002,
            "Sparkle",
            None,
            ["sparkle"],
        )
        assert sparkle.format is discord.StickerFormatType.lottie
        assert (sparkle.pack_id, sparkle.sort_value) == (900001, 1)

        fetched = await bot.fetch_sticker(910001)
        assert isinstance(fetched, discord.StandardSticker)
        assert fetched.id == 910001
        assert fetched.name == "Wave"
        assert fetched.tags == ["wave", "hi", ":wave"]
        assert fetched.pack_id == 900001
        assert (await fetched.pack()).id == 900001
        assert await bot.http.get_sticker(910002) == {
            "id": "910002",
            "name": "Sparkle",
            "description": None,
            "tags": "sparkle",
            "type": 1,
            "format_type": 3,
            "pack_id": "900001",
            "sort_value": 1,
        }

        with pytest.raises(discord.NotFound) as error:
            await bot.fetch_sticker(999999999999999999)
        assert error.value.code == 10060


async def test_pycord_sticker_pack_optional_fields_follow_discord_documentation():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        env.create_sticker_pack(
            "Minimal",
            description="Only documented required fields",
            stickers=[{"name": "Plain"}],
        )

        raw = await bot.http.list_premium_sticker_packs()
        pack = raw["sticker_packs"][0]
        assert set(pack) == {"id", "stickers", "name", "sku_id", "description"}
        assert isinstance(int(pack["id"]), int)
        assert isinstance(int(pack["sku_id"]), int)
        sticker = pack["stickers"][0]
        assert set(sticker) == {
            "id",
            "name",
            "description",
            "tags",
            "type",
            "format_type",
            "pack_id",
        }
        assert sticker["name"] == "Plain"
        assert sticker["description"] is None
        assert sticker["tags"] == ""
        assert sticker["type"] == 1
        assert sticker["format_type"] == 1
        assert sticker["pack_id"] == pack["id"]
        assert (await bot.http.get_sticker(int(sticker["id"])))["pack_id"] == pack["id"]


async def test_pycord_sticker_packs_are_isolated_between_worlds_and_entries():
    first_bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(first_bot) as first:
        first.create_sticker_pack("First Pack", description="first", stickers=[{"name": "First"}])
        second_pack = first.create_sticker_pack(
            "Second Pack", description="second", stickers=[{"name": "Second"}]
        )
        raw = await first_bot.http.list_premium_sticker_packs()
        assert [pack["name"] for pack in raw["sticker_packs"]] == ["First Pack", "Second Pack"]
        assert second_pack.id == int(raw["sticker_packs"][1]["id"])
        assert second_pack.stickers[0].pack_id == second_pack.id
        first_sticker_id = int(raw["sticker_packs"][0]["stickers"][0]["id"])
        second_sticker_id = int(raw["sticker_packs"][1]["stickers"][0]["id"])
        assert first_sticker_id != second_sticker_id

    second_bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(second_bot) as second_env:
        assert await second_bot.http.list_premium_sticker_packs() == {"sticker_packs": []}
        second_env.create_sticker_pack(
            "Other World",
            description="other",
            id=990001,
            stickers=[{"id": 990002, "name": "Other"}],
        )
        raw = await second_bot.http.list_premium_sticker_packs()
        assert [pack["name"] for pack in raw["sticker_packs"]] == ["Other World"]
        assert int(raw["sticker_packs"][0]["id"]) != second_pack.id


async def test_pycord_sticker_pack_fixture_input_validation_is_atomic():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        env.create_sticker_pack(**_pack_kwargs())
        expected = await bot.http.list_premium_sticker_packs()

        invalid = [
            _pack_kwargs(name=1),
            _pack_kwargs(description=None),
            _pack_kwargs(id=0),
            _pack_kwargs(id=True),
            _pack_kwargs(id="900001"),
            _pack_kwargs(sku_id=-1),
            _pack_kwargs(cover_sticker_id=True),
            _pack_kwargs(banner_asset_id=1.5),
            _pack_kwargs(stickers="not a sequence"),
            _pack_kwargs(stickers={"name": "Mapping is not a sequence"}),
            _pack_kwargs(stickers=["not a mapping"]),
            _pack_kwargs(stickers=[{}]),
            _pack_kwargs(stickers=[{"name": None}]),
            _pack_kwargs(stickers=[{"name": "Bad", "description": 1}]),
            _pack_kwargs(stickers=[{"name": "Bad", "tags": 1}]),
            _pack_kwargs(stickers=[{"name": "Bad", "format_type": 0}]),
            _pack_kwargs(stickers=[{"name": "Bad", "format_type": 5}]),
            _pack_kwargs(stickers=[{"name": "Bad", "format_type": True}]),
            _pack_kwargs(stickers=[{"name": "Bad", "sort_value": True}]),
            _pack_kwargs(stickers=[{"name": "Bad", "sort_value": 1.5}]),
            _pack_kwargs(stickers=[{"id": 0, "name": "Bad"}]),
            _pack_kwargs(stickers=[{"id": True, "name": "Bad"}]),
            _pack_kwargs(stickers=[{"name": "Bad", "unexpected": True}]),
            _pack_kwargs(
                stickers=[
                    {"id": 910010, "name": "First"},
                    {"id": 910010, "name": "Duplicate"},
                ]
            ),
            _pack_kwargs(stickers=[{"id": 900001, "name": "Collides with pack"}]),
            _pack_kwargs(id=900001),
        ]
        for kwargs in invalid:
            with pytest.raises(mockcord.SetupError):
                env.create_sticker_pack(**kwargs)
            assert await bot.http.list_premium_sticker_packs() == expected

        env.create_sticker_pack(
            "Recovered",
            description="Failed fixtures did not reserve ids",
            id=900010,
            stickers=[{"id": 910010, "name": "Recovered"}],
        )
        recovered = (await bot.http.list_premium_sticker_packs())["sticker_packs"][1]
        assert recovered["id"] == "900010"
        assert recovered["stickers"][0]["id"] == "910010"


async def test_pycord_sticker_pack_inputs_and_outputs_are_owned_snapshots():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        stickers = [
            {
                "id": 920001,
                "name": "Wave",
                "description": "Waves hello",
                "tags": "wave",
                "format_type": 1,
                "sort_value": 1,
            }
        ]
        env.create_sticker_pack(
            "Owned",
            description="Owned pack",
            id=920000,
            sku_id=920002,
            cover_sticker_id=920001,
            banner_asset_id=920003,
            stickers=stickers,
        )
        stickers[0]["name"] = "Mutated input"
        stickers[0]["tags"] = "mutated"
        stickers.append({"name": "Extra"})

        expected = await bot.http.list_premium_sticker_packs()
        assert expected["sticker_packs"][0]["stickers"] == [
            {
                "id": expected["sticker_packs"][0]["stickers"][0]["id"],
                "name": "Wave",
                "description": "Waves hello",
                "tags": "wave",
                "type": 1,
                "format_type": 1,
                "pack_id": expected["sticker_packs"][0]["id"],
                "sort_value": 1,
            }
        ]

        response = await bot.http.list_premium_sticker_packs()
        response["sticker_packs"][0]["name"] = "Mutated output"
        response["sticker_packs"][0]["stickers"][0]["name"] = "Mutated sticker"
        response["sticker_packs"][0]["stickers"].append({"name": "Extra"})
        assert await bot.http.list_premium_sticker_packs() == expected

        packs = await bot.fetch_premium_sticker_packs()
        packs[0].stickers[0].name = "Mutated SDK sticker"
        packs[0].stickers.clear()
        packs.clear()
        assert await bot.http.list_premium_sticker_packs() == expected
