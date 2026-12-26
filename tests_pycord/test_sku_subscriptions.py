from datetime import timedelta

import discord
import pytest
from discord.http import Route

import mockcord

LIST_ROUTE = "/skus/{sku_id}/subscriptions"
DETAIL_ROUTE = "/skus/{sku_id}/subscriptions/{subscription_id}"


async def _list(bot, sku_id, **params):
    return await bot.http.request(
        Route("GET", LIST_ROUTE, sku_id=sku_id),
        params={key: str(value) for key, value in params.items()},
    )


async def _detail(bot, sku_id, subscription_id, **params):
    return await bot.http.request(
        Route(
            "GET",
            DETAIL_ROUTE,
            sku_id=sku_id,
            subscription_id=subscription_id,
        ),
        params={key: str(value) for key, value in params.items()},
    )


def _period(env):
    start = env.now()
    return start, start + timedelta(days=30)


async def test_pycord_subscription_reporting_is_seeded_not_entitlement_derived():
    bot = discord.Bot(intents=discord.Intents.default())

    async with mockcord.run(bot) as env:
        alice = env.create_user("alice")
        bob = env.create_user("bob")
        sku_a = env.create_sku("Tier A")
        sku_b = env.create_sku("Tier B")
        unrelated = env.create_sku("Unrelated")
        start, end = _period(env)
        active = env.seed_subscription(
            sku_a,
            user=alice,
            id=1001,
            entitlement_ids=[777],
            renewal_sku_ids=[sku_b.id],
            current_period_start=start,
            current_period_end=end,
        )
        ending = env.seed_subscription(
            sku_a,
            user=alice,
            id=1002,
            sku_ids=[sku_a.id, sku_b.id],
            current_period_start=start,
            current_period_end=end,
            status=discord.SubscriptionStatus.ending,
            canceled_at=start + timedelta(days=5),
        )
        inactive = env.seed_subscription(
            sku_a,
            user=alice,
            id=1003,
            current_period_start=start,
            current_period_end=end,
            status=discord.SubscriptionStatus.inactive,
            canceled_at=start + timedelta(days=6),
        )
        env.seed_subscription(
            unrelated,
            user=alice,
            id=1004,
            current_period_start=start,
            current_period_end=end,
        )
        env.seed_subscription(
            sku_a,
            user=bob,
            id=1005,
            current_period_start=start,
            current_period_end=end,
        )
        env.seed_subscription(
            sku_b,
            user=alice,
            id=1006,
            current_period_start=start,
            current_period_end=end,
        )
        await env.settle()

        assert not env.backend.entitlements
        assert [item async for item in bot.entitlements()] == []

        cached_sku = next(sku for sku in await bot.fetch_skus() if sku.id == sku_a.id)
        subscriptions = await cached_sku.fetch_subscriptions(discord.Object(id=alice.id)).flatten()
        assert [item.id for item in subscriptions] == [1001, 1002, 1003]
        first = subscriptions[0]
        assert first.user_id == alice.id
        assert first.sku_ids == [sku_a.id]
        assert first.entitlement_ids == [777]
        assert first.renewal_sku_ids == [sku_b.id]
        assert first.current_period_start == start
        assert first.current_period_end == end
        assert first.status is discord.SubscriptionStatus.active
        assert first.canceled_at is None
        second = subscriptions[1]
        assert second.status is discord.SubscriptionStatus.ending
        assert second.sku_ids == [sku_a.id, sku_b.id]
        assert second.renewal_sku_ids == []
        assert second.canceled_at == start + timedelta(days=5)
        third = subscriptions[2]
        assert third.status is discord.SubscriptionStatus.inactive
        assert third.canceled_at == start + timedelta(days=6)

        raw = await _list(bot, sku_a.id, user_id=alice.id)
        assert [row["id"] for row in raw] == [str(item.id) for item in subscriptions]
        assert raw[0] == {
            "id": "1001",
            "user_id": str(alice.id),
            "sku_ids": [str(sku_a.id)],
            "entitlement_ids": ["777"],
            "renewal_sku_ids": [str(sku_b.id)],
            "current_period_start": start.isoformat(),
            "current_period_end": end.isoformat(),
            "status": 0,
            "canceled_at": None,
        }
        assert raw[1]["renewal_sku_ids"] is None
        assert raw[2]["status"] == 1 and raw[2]["canceled_at"] is not None
        assert all("country" not in row for row in raw)
        assert active.snapshot().id == 1001
        assert active.snapshot().renewal_sku_ids == [sku_b.id]
        assert ending.snapshot().id == 1002
        assert inactive.snapshot().id == 1003

        assert await _detail(bot, sku_a.id, 1002, user_id=alice.id) == raw[1]
        with pytest.raises(discord.HTTPException) as missing_user:
            await bot.http.get_subscription(sku_a.id, 1002)
        assert (missing_user.value.status, missing_user.value.code, missing_user.value.text) == (
            400,
            10013,
            "Unknown User",
        )
        assert await _list(bot, sku_a.id, user_id=alice.id) == raw
        assert not any(
            kind == "GATEWAY" and name.startswith("SUBSCRIPTION_")
            for kind, name, _payload in env.backend.transcript
        )


async def test_pycord_subscriptions_paginate_ascending_with_nearest_cursors():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        alice = env.create_user("alice")
        bob = env.create_user("bob")
        sku_a = env.create_sku("Tier A")
        sku_b = env.create_sku("Tier B")
        start, end = _period(env)
        for subscription_id in (50, 10, 40, 20, 30):
            env.seed_subscription(
                sku_a,
                user=alice,
                id=subscription_id,
                current_period_start=start,
                current_period_end=end,
            )
        env.seed_subscription(
            sku_a,
            user=alice,
            id=25,
            sku_ids=[sku_a.id, sku_b.id],
            current_period_start=start,
            current_period_end=end,
        )
        env.seed_subscription(
            sku_a,
            user=bob,
            id=35,
            current_period_start=start,
            current_period_end=end,
        )
        env.seed_subscription(
            sku_b,
            user=alice,
            id=45,
            current_period_start=start,
            current_period_end=end,
        )
        await env.settle()

        def ids(rows):
            return [int(row["id"]) for row in rows]

        assert ids(await _list(bot, sku_a.id, user_id=alice.id, limit=2)) == [10, 20]
        assert ids(await _list(bot, sku_a.id, user_id=alice.id, after=20, limit=2)) == [25, 30]
        assert ids(await _list(bot, sku_a.id, user_id=alice.id, after=30, limit=2)) == [40, 50]
        assert ids(await _list(bot, sku_a.id, user_id=alice.id, before=40, limit=2)) == [25, 30]
        assert ids(await _list(bot, sku_a.id, user_id=alice.id, before=30, limit=2)) == [20, 25]
        assert ids(await _list(bot, sku_a.id, user_id=alice.id, before=40, limit=10)) == [10, 20, 25, 30]
        assert ids(await _list(bot, sku_a.id, user_id=alice.id, after=20, limit=10)) == [25, 30, 40, 50]
        assert ids(await _list(bot, sku_b.id, user_id=alice.id)) == [25, 45]
        assert ids(await _list(bot, sku_a.id, user_id=bob.id)) == [35]

        page = await bot.http.list_sku_subscriptions(sku_a.id, after=20, limit=2, user_id=alice.id)
        assert [int(row["id"]) for row in page] == [25, 30]
        cached_sku = next(sku for sku in await bot.fetch_skus() if sku.id == sku_a.id)
        sdk_page = await cached_sku.fetch_subscriptions(discord.Object(id=alice.id), limit=2).flatten()
        assert [item.id for item in sdk_page] == [10, 20]

        for subscription_id in range(100, 250):
            env.seed_subscription(
                sku_a,
                user=alice,
                id=subscription_id,
                current_period_start=start,
                current_period_end=end,
            )
        default_page = await bot.http.request(
            Route("GET", LIST_ROUTE, sku_id=sku_a.id),
            params={"user_id": str(alice.id)},
        )
        assert len(default_page) == 50
        assert ids(default_page) == [10, 20, 25, 30, 40, 50, *range(100, 144)]
        first_100 = await _list(bot, sku_a.id, user_id=alice.id, limit=100)
        assert len(first_100) == 100
        assert ids(first_100) == [10, 20, 25, 30, 40, 50, *range(100, 194)]
        remainder = await _list(bot, sku_a.id, user_id=alice.id, after=first_100[-1]["id"], limit=100)
        assert ids(remainder) == list(range(194, 250))


async def test_pycord_subscription_errors_validation_and_user_scope():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        alice = env.create_user("alice")
        bob = env.create_user("bob")
        sku_a = env.create_sku("Tier A")
        sku_b = env.create_sku("Tier B")
        start, end = _period(env)
        subscription = env.seed_subscription(
            sku_a,
            user=alice,
            id=2001,
            current_period_start=start,
            current_period_end=end,
        )
        await env.settle()
        before = await _list(bot, sku_a.id, user_id=alice.id)

        with pytest.raises(discord.NotFound) as unknown_sku:
            await bot.http.list_sku_subscriptions(999999, user_id=alice.id)
        assert unknown_sku.value.code == 10027
        with pytest.raises(discord.NotFound) as unknown_detail_sku:
            await bot.http.get_subscription(999999, subscription.id)
        assert unknown_detail_sku.value.code == 10027

        with pytest.raises(discord.HTTPException) as missing_user:
            await bot.http.list_sku_subscriptions(sku_a.id)
        assert (missing_user.value.status, missing_user.value.code) == (400, 50035)
        for params in (
            {"user_id": "not-a-snowflake"},
            {"user_id": "0"},
            {"user_id": str(alice.id), "limit": "0"},
            {"user_id": str(alice.id), "limit": "101"},
            {"user_id": str(alice.id), "limit": "x"},
            {"user_id": str(alice.id), "before": "bad"},
            {"user_id": str(alice.id), "after": "-1"},
            {"user_id": str(alice.id), "before": "3000", "after": "1000"},
        ):
            with pytest.raises(discord.HTTPException) as invalid:
                await bot.http.request(Route("GET", LIST_ROUTE, sku_id=sku_a.id), params=params)
            assert (invalid.value.status, invalid.value.code) == (400, 50035)

        with pytest.raises(discord.HTTPException) as detail_missing_user:
            await _detail(bot, sku_a.id, subscription.id)
        assert (
            detail_missing_user.value.status,
            detail_missing_user.value.code,
            detail_missing_user.value.text,
        ) == (400, 10013, "Unknown User")
        with pytest.raises(discord.HTTPException) as detail_invalid_user:
            await _detail(bot, sku_a.id, subscription.id, user_id="bad")
        assert (detail_invalid_user.value.status, detail_invalid_user.value.code) == (400, 50035)
        for path_sku, path_subscription, user in (
            (sku_a.id, subscription.id, bob.id),
            (sku_a.id, 999999, alice.id),
            (sku_b.id, subscription.id, alice.id),
        ):
            with pytest.raises(discord.NotFound) as not_found:
                await _detail(bot, path_sku, path_subscription, user_id=user)
            assert (not_found.value.status, not_found.value.code) == (404, 10013)

        assert await _list(bot, sku_a.id, user_id=alice.id) == before
        assert await _detail(bot, sku_a.id, subscription.id, user_id=alice.id) == before[0]
        with pytest.raises(discord.NotFound) as other_user_empty:
            await _detail(bot, sku_a.id, subscription.id, user_id=bob.id)
        assert other_user_empty.value.code == 10013


async def test_pycord_subscription_fixtures_are_isolated_and_retain_restart_state():
    first_bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(first_bot) as first:
        alice = first.create_user("alice")
        sku = first.create_sku("Tier A")
        start, end = _period(first)
        seeded = first.seed_subscription(
            sku,
            user=alice,
            id=3001,
            current_period_start=start,
            current_period_end=end,
        )
        await first.settle()
        expected = await _list(first_bot, sku.id, user_id=alice.id)
        assert [int(row["id"]) for row in expected] == [seeded.id]
        await first.restart_bot(discord.Bot(intents=discord.Intents.default()))
        await first.settle()
        assert await _list(first.bot, sku.id, user_id=alice.id) == expected
        assert seeded.snapshot().id == 3001

    second_bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(second_bot) as second:
        other_user = second.create_user("other")
        other_sku = second.create_sku("Tier A")
        start, end = _period(second)
        second.seed_subscription(
            other_sku,
            user=other_user,
            id=3001,
            current_period_start=start,
            current_period_end=end,
        )
        await second.settle()
        listed = await _list(second_bot, other_sku.id, user_id=other_user.id)
        assert [int(row["id"]) for row in listed] == [3001]
        assert listed[0]["user_id"] == str(other_user.id)
        assert listed[0]["sku_ids"] == [str(other_sku.id)]

    with pytest.raises(mockcord.SetupError, match="Env"):
        first.seed_subscription(
            sku,
            user=other_user,
            current_period_start=start,
            current_period_end=end,
        )
    with pytest.raises(mockcord.SetupError, match="Env"):
        second.seed_subscription(
            sku,
            user=other_user,
            current_period_start=start,
            current_period_end=end,
        )
    assert len(second.backend.subscriptions) == 1


async def test_pycord_subscription_seed_validation_is_atomic():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        user = env.create_user("alice")
        sku = env.create_sku("Tier A")
        durable = env.create_sku("Durable", type=discord.SKUType.durable)
        start, end = _period(env)
        invalid_calls = (
            {
                "current_period_start": start,
                "current_period_end": start - timedelta(seconds=1),
            },
            {"current_period_start": start.replace(tzinfo=None), "current_period_end": end},
            {
                "current_period_start": start,
                "current_period_end": end,
                "status": 3,
            },
            {
                "current_period_start": start,
                "current_period_end": end,
                "status": True,
            },
            {
                "current_period_start": start,
                "current_period_end": end,
                "status": discord.SubscriptionStatus.ending,
            },
            {
                "current_period_start": start,
                "current_period_end": end,
                "canceled_at": start,
            },
            {
                "current_period_start": start,
                "current_period_end": end,
                "sku_ids": [],
            },
            {
                "current_period_start": start,
                "current_period_end": end,
                "sku_ids": [sku.id, sku.id],
            },
            {
                "current_period_start": start,
                "current_period_end": end,
                "sku_ids": [durable.id],
            },
            {
                "current_period_start": start,
                "current_period_end": end,
                "entitlement_ids": [True],
            },
            {
                "current_period_start": start,
                "current_period_end": end,
                "renewal_sku_ids": "not-a-list",
            },
        )
        for kwargs in invalid_calls:
            with pytest.raises(mockcord.SetupError):
                env.seed_subscription(sku, user=user, **kwargs)
        with pytest.raises(mockcord.SetupError):
            env.seed_subscription(durable, user=user, current_period_start=start, current_period_end=end)
        assert not env.backend.subscriptions

        accepted = env.seed_subscription(
            sku,
            user=user,
            id=4001,
            current_period_start=start,
            current_period_end=end,
            entitlement_ids=[999],
            renewal_sku_ids=[sku.id],
        )
        assert accepted.id == 4001
        assert not env.backend.entitlements
        with pytest.raises(mockcord.SetupError, match="reserved"):
            env.seed_subscription(
                sku,
                user=user,
                id=4001,
                current_period_start=start,
                current_period_end=end,
            )
        assert list(env.backend.subscriptions) == [4001]
