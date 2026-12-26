from datetime import UTC, datetime, timedelta

import pytest

from mockcord.backend import Backend, serializers
from mockcord.backend.errors import BackendError, SetupError
from mockcord.http import router
from mockcord.http import routes as _routes  # noqa: F401


def _period():
    start = datetime(2026, 1, 1, tzinfo=UTC)
    return start, start + timedelta(days=30)


def test_subscription_serializer_is_complete_and_independent_of_entitlements():
    backend = Backend()
    sku = backend.create_sku("Tier A")
    other = backend.create_sku("Tier B")
    start, end = _period()
    subscription = backend.seed_subscription(
        sku.id,
        user_id=123,
        id=900,
        sku_ids=[sku.id, other.id],
        entitlement_ids=[456],
        renewal_sku_ids=[other.id],
        current_period_start=start + timedelta(hours=1),
        current_period_end=end + timedelta(hours=1),
        status=2,
        canceled_at=start + timedelta(days=1),
    )
    assert serializers.subscription_payload(subscription) == {
        "id": "900",
        "user_id": "123",
        "sku_ids": [str(sku.id), str(other.id)],
        "entitlement_ids": ["456"],
        "renewal_sku_ids": [str(other.id)],
        "current_period_start": "2026-01-01T01:00:00+00:00",
        "current_period_end": "2026-01-31T01:00:00+00:00",
        "status": 2,
        "canceled_at": "2026-01-02T00:00:00+00:00",
    }
    assert not backend.entitlements
    assert not backend.transcript


def test_subscription_seed_validation_precedes_insert_and_reservation():
    backend = Backend()
    sku = backend.create_sku("Tier A")
    durable = backend.create_sku("Durable", type=2)
    start, end = _period()
    invalid = (
        {"current_period_start": end, "current_period_end": start},
        {"current_period_start": start.replace(tzinfo=None), "current_period_end": end},
        {"current_period_start": start, "current_period_end": end, "status": True},
        {"current_period_start": start, "current_period_end": end, "status": 3},
        {"current_period_start": start, "current_period_end": end, "status": 2},
        {"current_period_start": start, "current_period_end": end, "canceled_at": start},
        {"current_period_start": start, "current_period_end": end, "sku_ids": []},
        {"current_period_start": start, "current_period_end": end, "sku_ids": [sku.id, sku.id]},
        {"current_period_start": start, "current_period_end": end, "sku_ids": [durable.id]},
        {"current_period_start": start, "current_period_end": end, "entitlement_ids": "123"},
        {"current_period_start": start, "current_period_end": end, "entitlement_ids": [0]},
        {"current_period_start": start, "current_period_end": end, "renewal_sku_ids": [True]},
        {"current_period_start": start, "current_period_end": end, "user_id": 0},
        {"current_period_start": start, "current_period_end": end, "user_id": None},
    )
    for fields in invalid:
        fields = {"id": 700, "user_id": 123, **fields}
        with pytest.raises(SetupError):
            backend.seed_subscription(sku.id, **fields)
    with pytest.raises(SetupError):
        backend.seed_subscription(
            durable.id,
            user_id=123,
            current_period_start=start,
            current_period_end=end,
        )
    with pytest.raises(BackendError) as unknown_sku:
        backend.seed_subscription(
            sku.id,
            user_id=123,
            sku_ids=[sku.id, 999999],
            current_period_start=start,
            current_period_end=end,
        )
    assert unknown_sku.value.code == 10027
    assert not backend.subscriptions
    assert 700 not in backend._reserved_ids
    accepted = backend.seed_subscription(
        sku.id,
        user_id=123,
        id=700,
        current_period_start=start,
        current_period_end=end,
        renewal_sku_ids=[],
    )
    assert accepted.id == 700 and accepted.renewal_sku_ids == []
    with pytest.raises(SetupError, match="reserved"):
        backend.seed_subscription(
            sku.id,
            user_id=123,
            id=700,
            current_period_start=start,
            current_period_end=end,
        )


def test_subscription_selection_filters_user_sku_and_nearest_cursors():
    backend = Backend()
    sku = backend.create_sku("Tier A")
    other = backend.create_sku("Tier B")
    start, end = _period()
    seeded = []
    for subscription_id in (9, 101, 10, 99, 100):
        seeded.append(
            backend.seed_subscription(
                sku.id,
                user_id=123,
                id=subscription_id,
                current_period_start=start,
                current_period_end=end,
            )
        )
    backend.seed_subscription(
        sku.id,
        user_id=456,
        id=50,
        current_period_start=start,
        current_period_end=end,
    )
    backend.seed_subscription(
        other.id,
        user_id=123,
        id=60,
        current_period_start=start,
        current_period_end=end,
    )
    backend.seed_subscription(
        sku.id,
        user_id=123,
        id=80,
        sku_ids=[sku.id, other.id],
        current_period_start=start,
        current_period_end=end,
    )

    def ids(**params):
        return [row.id for row in backend.select_subscriptions(sku.id, 123, **params)]

    assert ids(limit=3) == [9, 10, 80]
    assert ids(after=10, limit=2) == [80, 99]
    assert ids(before=100, limit=2) == [80, 99]
    assert ids(before=10, limit=5) == [9]
    assert ids(after=99, limit=5) == [100, 101]
    assert ids(after=101, limit=5) == []
    assert [row.id for row in backend.select_subscriptions(other.id, 123)] == [60, 80]
    assert [row.id for row in backend.select_subscriptions(sku.id, 456)] == [50]
    with pytest.raises(SetupError):
        backend.select_subscriptions(sku.id, 123, before=100, after=9)
    for limit in (0, 101, True):
        with pytest.raises(SetupError):
            backend.select_subscriptions(sku.id, 123, limit=limit)
    assert backend.get_subscription(100) is seeded[-1]
    with pytest.raises(BackendError) as missing:
        backend.get_subscription(777)
    assert (missing.value.status, missing.value.code) == (404, 10013)


def test_subscription_routes_validate_scope_authorization_and_errors():
    backend = Backend()
    sku = backend.create_sku("Tier A")
    other = backend.create_sku("Tier B")
    start, end = _period()
    subscription = backend.seed_subscription(
        sku.id,
        user_id=123,
        id=500,
        current_period_start=start,
        current_period_end=end,
    )
    list_path = f"/skus/{sku.id}/subscriptions"
    detail_path = f"{list_path}/{subscription.id}"

    with pytest.raises(BackendError) as missing:
        router.dispatch(backend, "GET", list_path)
    assert (missing.value.status, missing.value.code) == (400, 50035)
    for params in (
        {"user_id": "bad"},
        {"user_id": "123", "limit": "0"},
        {"user_id": "123", "limit": "101"},
        {"user_id": "123", "before": "bad"},
        {"user_id": "123", "after": "0"},
        {"user_id": "123", "before": "10", "after": "5"},
    ):
        with pytest.raises(BackendError) as invalid:
            router.dispatch(backend, "GET", list_path, params=params)
        assert (invalid.value.status, invalid.value.code) == (400, 50035)
    assert router.dispatch(backend, "GET", list_path, params={"user_id": "123"}) == [
        serializers.subscription_payload(subscription)
    ]
    assert router.dispatch(backend, "GET", list_path, params={"user_id": "456"}) == []
    with pytest.raises(BackendError) as unknown_sku:
        router.dispatch(backend, "GET", "/skus/999999/subscriptions", params={"user_id": "123"})
    assert (unknown_sku.value.status, unknown_sku.value.code) == (404, 10027)

    with pytest.raises(BackendError) as detail_missing_user:
        router.dispatch(backend, "GET", detail_path)
    assert (
        detail_missing_user.value.status,
        detail_missing_user.value.code,
        detail_missing_user.value.message,
    ) == (400, 10013, "Unknown User")
    assert router.dispatch(backend, "GET", detail_path, params={"user_id": "123"}) == (
        serializers.subscription_payload(subscription)
    )
    for path, user_id in (
        (detail_path, "456"),
        (f"{list_path}/999", "123"),
        (f"/skus/{other.id}/subscriptions/{subscription.id}", "123"),
    ):
        with pytest.raises(BackendError) as missing_subscription:
            router.dispatch(backend, "GET", path, params={"user_id": user_id})
        assert (missing_subscription.value.status, missing_subscription.value.code) == (404, 10013)
    with pytest.raises(BackendError) as invalid_user:
        router.dispatch(backend, "GET", detail_path, params={"user_id": "bad"})
    assert (invalid_user.value.status, invalid_user.value.code) == (400, 50035)
    assert [row["id"] for row in router.dispatch(backend, "GET", list_path, params={"user_id": "123"})] == [
        "500"
    ]
