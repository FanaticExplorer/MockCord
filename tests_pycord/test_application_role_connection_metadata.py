import copy

import discord
import pytest

import mockcord


def _record(key: str = "score", **overrides):
    record = {
        "type": 1,
        "key": key,
        "name": "Score",
        "description": "Player score",
    }
    record.update(overrides)
    return record


def _record_without(field: str):
    record = _record()
    del record[field]
    return record


async def test_pycord_role_connection_metadata_initially_empty_and_round_trips():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        application_id = env.backend.application_id
        assert await bot.http.get_application_role_connection_metadata_records(application_id) == []

        records = [
            _record(
                key="account_age",
                type=1,
                name="Account age",
                name_localizations={"fr": "Âge du compte", "de": "Kontoalter"},
                description="Days since account creation",
                description_localizations={"fr": "Jours depuis la création du compte"},
            ),
            _record(type=7, key="verified", name="Verified", description="Whether verified"),
        ]
        saved = await bot.http.update_application_role_connection_metadata_records(application_id, records)
        assert saved == records
        assert await bot.http.get_application_role_connection_metadata_records(application_id) == records

        parsed = await bot.fetch_role_connection_metadata_records()
        assert [record.key for record in parsed] == ["account_age", "verified"]
        assert parsed[0].type is discord.ApplicationRoleConnectionMetadataType.integer_less_than_or_equal
        assert parsed[0].name_localizations == {"fr": "Âge du compte", "de": "Kontoalter"}

        with pytest.raises(discord.NotFound) as error:
            await bot.http.get_application_role_connection_metadata_records(application_id + 1)
        assert error.value.code == 10002


async def test_pycord_role_connection_metadata_replaces_and_clears_records():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        application_id = env.backend.application_id
        first = [_record(key="first"), _record(key="second")]
        await bot.http.update_application_role_connection_metadata_records(application_id, first)

        replacement = [_record(type=3, key="replacement", name="Replacement")]
        saved = await bot.http.update_application_role_connection_metadata_records(
            application_id, replacement
        )
        assert saved == replacement
        assert await bot.http.get_application_role_connection_metadata_records(application_id) == replacement

        cleared = await bot.http.update_application_role_connection_metadata_records(application_id, [])
        assert cleared == []
        assert await bot.http.get_application_role_connection_metadata_records(application_id) == []


async def test_pycord_role_connection_metadata_accepts_five_records_and_rejects_six():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        application_id = env.backend.application_id
        original = [_record(key="original")]
        await bot.http.update_application_role_connection_metadata_records(application_id, original)

        six = [_record(key=f"record_{index}") for index in range(6)]
        with pytest.raises(discord.HTTPException) as error:
            await bot.http.update_application_role_connection_metadata_records(application_id, six)
        assert error.value.status == 400
        assert error.value.code == 50035
        assert await bot.http.get_application_role_connection_metadata_records(application_id) == original

        five = [
            _record(
                key=f"record_{index}",
                name="N" * 100,
                description="D" * 200,
            )
            for index in range(5)
        ]
        assert (
            await bot.http.update_application_role_connection_metadata_records(application_id, five) == five
        )
        assert len(await bot.http.get_application_role_connection_metadata_records(application_id)) == 5


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param({"type": 1}, id="body-not-array"),
        pytest.param(["not an object"], id="item-not-object"),
        pytest.param([_record_without("type")], id="missing-type"),
        pytest.param([_record_without("key")], id="missing-key"),
        pytest.param([_record_without("name")], id="missing-name"),
        pytest.param([_record_without("description")], id="missing-description"),
        pytest.param([_record(type=0)], id="type-zero"),
        pytest.param([_record(type=9)], id="type-nine"),
        pytest.param([_record(type=True)], id="type-bool"),
        pytest.param([_record(type="1")], id="type-string"),
        pytest.param([_record(key="")], id="key-empty"),
        pytest.param([_record(key="UPPER")], id="key-uppercase"),
        pytest.param([_record(key="has-dash")], id="key-dash"),
        pytest.param([_record(key="a" * 51)], id="key-too-long"),
        pytest.param([_record(key=1)], id="key-not-string"),
        pytest.param([_record(name="")], id="name-empty"),
        pytest.param([_record(name="n" * 101)], id="name-too-long"),
        pytest.param([_record(description="")], id="description-empty"),
        pytest.param([_record(description="d" * 201)], id="description-too-long"),
        pytest.param([_record(name_localizations="fr")], id="name-localizations-not-object"),
        pytest.param([_record(name_localizations={"xx": "Nom"})], id="name-localization-unknown-locale"),
        pytest.param([_record(name_localizations={"fr": 1})], id="name-localization-not-string"),
        pytest.param([_record(name_localizations={"fr": "n" * 101})], id="name-localization-too-long"),
        pytest.param(
            [_record(description_localizations={"xx": "Description"})],
            id="description-localization-unknown-locale",
        ),
        pytest.param(
            [_record(description_localizations={"fr": "d" * 201})],
            id="description-localization-too-long",
        ),
    ],
)
async def test_pycord_role_connection_metadata_rejects_invalid_update(payload):
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        application_id = env.backend.application_id
        original = [_record(key="original")]
        await bot.http.update_application_role_connection_metadata_records(application_id, original)

        with pytest.raises(discord.HTTPException) as error:
            await bot.http.update_application_role_connection_metadata_records(application_id, payload)
        assert error.value.status == 400
        assert error.value.code == 50035
        assert await bot.http.get_application_role_connection_metadata_records(application_id) == original


async def test_pycord_role_connection_metadata_rejects_unknown_field():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        application_id = env.backend.application_id
        original = [_record(key="original")]
        await bot.http.update_application_role_connection_metadata_records(application_id, original)

        with pytest.raises(mockcord.UnsupportedField) as error:
            await bot.http.update_application_role_connection_metadata_records(
                application_id, [_record(key="unknown", extra="value")]
            )
        assert error.value.fields == ["extra"]
        assert await bot.http.get_application_role_connection_metadata_records(application_id) == original


async def test_pycord_role_connection_metadata_detaches_inputs_and_outputs():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        application_id = env.backend.application_id
        payload = [
            _record(
                key="owned",
                name_localizations={"fr": "Nom"},
                description_localizations={"de": "Beschreibung"},
            )
        ]
        expected = copy.deepcopy(payload)
        saved = await bot.http.update_application_role_connection_metadata_records(application_id, payload)

        payload[0]["name"] = "Mutated input"
        payload[0]["name_localizations"]["fr"] = "Nom modifié"
        payload[0]["description_localizations"]["de"] = "Geändert"
        payload.append(_record(key="extra"))
        assert await bot.http.get_application_role_connection_metadata_records(application_id) == expected

        saved[0]["name"] = "Mutated output"
        saved[0]["name_localizations"]["fr"] = "Nom modifié"
        saved[0]["description_localizations"]["de"] = "Geändert"
        saved.append(_record(key="extra"))
        assert await bot.http.get_application_role_connection_metadata_records(application_id) == expected

        fetched = await bot.http.get_application_role_connection_metadata_records(application_id)
        fetched[0]["key"] = "mutated_get"
        fetched[0]["name_localizations"]["fr"] = "Nom modifié"
        assert await bot.http.get_application_role_connection_metadata_records(application_id) == expected


async def test_pycord_role_connection_metadata_instances_are_isolated():
    first_bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(first_bot) as first:
        first_application_id = first.backend.application_id
        first_records = [_record(key="first")]
        await first_bot.http.update_application_role_connection_metadata_records(
            first_application_id, first_records
        )
        assert (
            await first_bot.http.get_application_role_connection_metadata_records(first_application_id)
            == first_records
        )

    second_bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(second_bot) as second:
        second_application_id = second.backend.application_id
        assert (
            await second_bot.http.get_application_role_connection_metadata_records(second_application_id)
            == []
        )
        second_records = [_record(key="second")]
        await second_bot.http.update_application_role_connection_metadata_records(
            second_application_id, second_records
        )
        assert (
            await second_bot.http.get_application_role_connection_metadata_records(second_application_id)
            == second_records
        )
