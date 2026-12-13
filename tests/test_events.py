from datetime import datetime, timedelta

from app.events import ArrivalTracker
from app.store import KST

T0 = datetime(2026, 12, 8, 8, 0, tzinfo=KST)


def bus(plate: str | None, sec: int | None, crowded: int | None = 1) -> dict:
    return {
        "plate_no": plate,
        "predict_sec": sec,
        "predict_minutes": None if sec is None else sec // 60,
        "crowded": crowded,
        "remain_seat_cnt": 12,
    }


def arrivals(*buses: dict, route: str = "3400", sta_order: int = 3) -> list[dict]:
    return [
        {
            "route": route,
            "sta_order": sta_order,
            "state": "running",
            "buses": list(buses),
        }
    ]


def test_first_poll_only_observes() -> None:
    tracker = ArrivalTracker(120)

    assert tracker.update("25173", arrivals(bus("A1", 300)), T0) == []


def test_bus_that_disappears_near_the_stop_is_arrived() -> None:
    tracker = ArrivalTracker(120)
    tracker.update("25173", arrivals(bus("A1", 90, crowded=2)), T0)

    events = tracker.update("25173", [], T0 + timedelta(seconds=30))

    assert len(events) == 1
    event = events[0]
    assert (event.kind, event.route, event.plate_no) == ("arrived", "3400", "A1")
    assert event.arrived_at == T0 + timedelta(seconds=90)
    assert (event.last_seen_at, event.last_predict_sec) == (T0, 90)
    assert (event.crowded, event.remain_seat_cnt) == (2, 12)


def test_bus_that_disappears_far_from_the_stop_is_unknown() -> None:
    tracker = ArrivalTracker(120)
    tracker.update("25173", arrivals(bus("A1", 600)), T0)

    events = tracker.update("25173", [], T0 + timedelta(seconds=30))

    assert [e.kind for e in events] == ["unknown"]


def test_threshold_is_inclusive() -> None:
    tracker = ArrivalTracker(120)
    tracker.update("25173", arrivals(bus("A1", 120)), T0)

    assert tracker.update("25173", [], T0)[0].kind == "arrived"


def test_bus_still_listed_is_not_an_event_and_keeps_latest_prediction() -> None:
    tracker = ArrivalTracker(120)
    tracker.update("25173", arrivals(bus("A1", 300)), T0)
    tracker.update("25173", arrivals(bus("A1", 60)), T0 + timedelta(seconds=30))

    events = tracker.update("25173", [], T0 + timedelta(seconds=60))

    assert events[0].last_predict_sec == 60
    assert events[0].last_seen_at == T0 + timedelta(seconds=30)


def test_buses_without_plate_or_prediction_are_ignored() -> None:
    tracker = ArrivalTracker(120)
    tracker.update("25173", arrivals(bus(None, 60), bus("A2", None)), T0)

    assert tracker.update("25173", [], T0) == []


def test_minutes_are_used_when_seconds_are_missing() -> None:
    tracker = ArrivalTracker(120)
    row = {
        "plate_no": "A1",
        "predict_sec": None,
        "predict_minutes": 1,
        "crowded": 1,
        "remain_seat_cnt": None,
    }
    tracker.update("25173", arrivals(row), T0)

    assert tracker.update("25173", [], T0)[0].last_predict_sec == 60


def test_stops_and_routes_are_tracked_separately() -> None:
    tracker = ArrivalTracker(120)
    tracker.update("25173", arrivals(bus("A1", 60)), T0)
    tracker.update("25174", arrivals(bus("A1", 60)), T0)

    events = tracker.update("25173", [], T0)

    assert [e.station_number for e in events] == ["25173"]
    assert tracker.update("25174", arrivals(bus("A1", 30)), T0) == []


def test_same_plate_on_a_later_trip_is_a_new_event() -> None:
    tracker = ArrivalTracker(120)
    tracker.update("25173", arrivals(bus("A1", 60)), T0)
    first = tracker.update("25173", [], T0)
    later = T0 + timedelta(hours=1)
    tracker.update("25173", arrivals(bus("A1", 45)), later)
    second = tracker.update("25173", [], later)

    assert len(first) == len(second) == 1
    assert second[0].arrived_at == later + timedelta(seconds=45)
