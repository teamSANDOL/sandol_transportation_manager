from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, func, select
from sqlalchemy.orm import Session

from app.arrivals import StopInfo
from app.db import create_session_factory
from app.events import ArrivalTracker
from app.main import create_app
from app.models import ArrivalEvent
from app.recorder import EventRecorder
from app.store import KST
from tests.conftest import make_http, make_redis

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=KST)
STOP = StopInfo("25173", "224000513", True, ())


def event(
    day: date, hour: int, minute: int, *, kind="arrived", crowded=1, route="3400"
):
    at = datetime(day.year, day.month, day.day, hour, minute, tzinfo=KST)
    return ArrivalEvent(
        station_number="25173",
        route=route,
        sta_order=3,
        plate_no="A1",
        kind=kind,
        arrived_at=at,
        service_date=day,
        last_seen_at=at - timedelta(seconds=30),
        last_predict_sec=30,
        crowded=crowded,
        remain_seat_cnt=10,
    )


@pytest.fixture
def seeded(migrated_db):
    engine = create_engine(migrated_db)
    with Session(engine) as session:
        session.execute(delete(ArrivalEvent))
        session.add_all(
            [
                event(date(2026, 12, 8), 8, 5),
                event(date(2026, 12, 7), 8, 10, crowded=3),
                event(date(2026, 12, 7), 8, 12, kind="unknown"),
                event(date(2026, 12, 1), 8, 7, crowded=2),
                event(date(2026, 11, 30), 8, 9),
            ]
        )
        session.commit()
    yield engine
    engine.dispose()


@pytest.fixture
def client(migrated_db, seeded, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", migrated_db)
    monkeypatch.setenv("BUS_RATE_LIMIT_PER_MINUTE", "1000")
    monkeypatch.setattr("app.stats_api.now_kst", lambda: NOW)
    with TestClient(create_app(make_redis(), make_http())) as client:
        yield client


def test_arrival_stats_uses_today_yesterday_and_seven_days_ago(client) -> None:
    body = client.get("/transportation/stops/25173/stats/arrivals").json()

    assert body["dayType"] == "weekday"
    assert body["referenceDays"] == ["2026-12-08", "2026-12-07", "2026-12-01"]
    assert [d["date"] for d in body["days"]] == [
        "2026-12-08",
        "2026-12-07",
        "2026-12-01",
    ]
    assert body["sampleDays"] == 3 and body["insufficientData"] is False
    # unknown 은 통계에 들어가지 않는다.
    assert [a["time"] for a in body["days"][1]["arrivals"]] == ["08:10"]


def test_date_parameter_selects_the_target_day(client) -> None:
    body = client.get(
        "/transportation/stops/25173/stats/arrivals", params={"date": "2026-12-07"}
    ).json()

    assert body["referenceDays"] == ["2026-12-07", "2026-11-30", "2026-11-23"]
    assert body["sampleDays"] == 2


def test_congestion_stats(client) -> None:
    body = client.get("/transportation/stops/25173/stats/congestion").json()

    assert body["slots"] == [
        {"slot": "08:00", "meanCrowded": 1.5, "samples": 2},
        {"slot": "08:10", "meanCrowded": 3.0, "samples": 1},
    ]


def test_route_filter_and_validation(client) -> None:
    assert (
        client.get(
            "/transportation/stops/25173/stats/arrivals", params={"route": "P9540"}
        ).json()["days"]
        == []
    )
    assert (
        client.get(
            "/transportation/stops/25173/stats/arrivals", params={"route": "9999"}
        ).status_code
        == 404
    )
    assert client.get("/transportation/stops/99999/stats/arrivals").status_code == 404
    assert client.get("/transportation/stops/abc/stats/arrivals").status_code == 422
    assert (
        client.get(
            "/transportation/stops/25173/stats/arrivals", params={"date": "12-08"}
        ).status_code
        == 422
    )


def test_stats_endpoints_are_rate_limited(migrated_db, seeded, monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_URL", migrated_db)
    monkeypatch.setenv("BUS_RATE_LIMIT_PER_MINUTE", "1")
    with TestClient(create_app(make_redis(), make_http())) as client:
        client.get("/transportation/stops/25173/stats/arrivals")
        assert (
            client.get("/transportation/stops/25173/stats/arrivals").status_code == 429
        )


async def test_recorder_stores_arrival_and_purges_old_rows(migrated_db, seeded) -> None:
    factory = create_session_factory()
    recorder = EventRecorder(factory, ArrivalTracker(120), retention_days=56)
    bus = {
        "plate_no": "Z9",
        "predict_sec": 60,
        "predict_minutes": 1,
        "crowded": 2,
        "remain_seat_cnt": 5,
    }
    row = {"route": "3400", "sta_order": 3, "state": "running", "buses": [bus]}
    with Session(seeded) as s:
        s.add(event(date(2026, 1, 1), 8, 0))
        s.commit()

    await recorder(STOP, [row], NOW)
    await recorder(STOP, [], NOW + timedelta(seconds=30))

    with Session(seeded) as s:
        stored = s.scalar(select(ArrivalEvent).where(ArrivalEvent.plate_no == "Z9"))
        old = s.scalar(
            select(func.count()).where(ArrivalEvent.service_date < date(2026, 6, 1))
        )
    assert stored is not None and stored.kind == "arrived"
    assert stored.arrived_at == NOW + timedelta(seconds=60)
    assert stored.service_date == date(2026, 12, 8)
    assert old == 0
