import fakeredis
from sqlalchemy.exc import SQLAlchemyError

from app.arrivals import ArrivalService
from app.store import QuotaStore
from tests.test_arrivals import GUARD, ON_DEMAND, STOP, Clock, FakeGbis


def build(recorder):
    redis = fakeredis.FakeAsyncRedis(
        server=fakeredis.FakeServer(), decode_responses=True
    )
    quota = QuotaStore(redis, ("k1",), GUARD.quota_threshold)
    clock = Clock()
    return ArrivalService(
        redis, FakeGbis(), quota, GUARD, ON_DEMAND, clock, recorder=recorder
    ), clock


async def test_poll_hands_arrivals_to_recorder() -> None:
    seen = []

    async def recorder(stop, arrivals, now):
        seen.append((stop.station_number, arrivals, now))

    service, clock = build(recorder)

    await service.poll(STOP)

    assert seen[0][0] == "25173" and seen[0][2] == clock.now
    assert {a["route"] for a in seen[0][1]} >= {"3400", "P9540"}


async def test_on_demand_request_does_not_record() -> None:
    seen = []

    async def recorder(stop, arrivals, now):
        seen.append(stop)

    service, _ = build(recorder)

    await service.arrivals(STOP)

    assert seen == []


async def test_recorder_db_failure_is_logged_not_raised() -> None:
    async def recorder(stop, arrivals, now):
        raise SQLAlchemyError("db down")

    service, _ = build(recorder)

    await service.poll(STOP)

    assert (await service.status())["lastPolledAt"] is not None
