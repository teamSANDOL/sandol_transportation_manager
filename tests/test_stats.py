from datetime import date, datetime

from app.stats import EventRow, arrival_stats, congestion_stats, slot_label
from app.store import KST

D1, D2, D3 = date(2026, 12, 8), date(2026, 12, 7), date(2026, 12, 1)


def row(day: date, hour: int, minute: int, crowded: int | None = 1, route="3400"):
    return EventRow(
        route,
        datetime(day.year, day.month, day.day, hour, minute, tzinfo=KST),
        day,
        crowded,
    )


def test_slot_label_is_ten_minute_bucket() -> None:
    assert slot_label(datetime(2026, 12, 8, 7, 59, tzinfo=KST)) == "07:50"
    assert slot_label(datetime(2026, 12, 8, 0, 0, tzinfo=KST)) == "00:00"


def test_arrival_stats_lists_times_per_day_in_order() -> None:
    rows = [row(D2, 8, 20), row(D2, 8, 5), row(D3, 8, 10)]

    stats = arrival_stats([D1, D2, D3], rows, today=None, now=None)

    assert [d["date"] for d in stats["days"]] == [D2, D3]
    assert [a["time"] for a in stats["days"][0]["arrivals"]] == ["08:05", "08:20"]
    assert stats["sample_days"] == 2 and stats["insufficient_data"] is False


def test_slot_median_counts_zero_for_days_with_data_but_no_bus() -> None:
    rows = [row(D2, 8, 5), row(D2, 8, 6), row(D3, 9, 0)]

    slots = {s["slot"]: s for s in arrival_stats([D2, D3], rows, None, None)["slots"]}

    # 8시 슬롯: D2 는 2대, D3 는 0대라 중앙값은 1 이다.
    assert slots["08:00"]["median_count"] == 1
    assert slots["09:00"]["median_count"] == 0.5


def test_single_day_is_insufficient() -> None:
    stats = arrival_stats([D1, D2], [row(D2, 8, 5)], None, None)

    assert stats["sample_days"] == 1 and stats["insufficient_data"] is True


def test_no_rows_is_insufficient_and_empty() -> None:
    stats = arrival_stats([D1, D2, D3], [], None, None)

    assert stats["days"] == [] and stats["slots"] == []
    assert stats["insufficient_data"] is True


def test_today_slots_from_now_on_do_not_count_as_zero() -> None:
    now = datetime(2026, 12, 8, 8, 30, tzinfo=KST)
    rows = [row(D1, 8, 5), row(D2, 8, 40), row(D2, 8, 50), row(D3, 8, 45)]

    slots = {s["slot"]: s for s in arrival_stats([D1, D2, D3], rows, D1, now)["slots"]}

    # 08:40 슬롯은 아직 오지 않은 시간이라 오늘(D1)을 세지 않는다. D2=1, D3=1.
    assert slots["08:40"]["median_count"] == 1
    assert slots["08:40"]["days"] == 2


def test_route_filter_is_applied_by_caller_rows_only() -> None:
    rows = [row(D2, 8, 5, route="3400"), row(D3, 8, 5, route="P9540")]

    stats = arrival_stats([D2, D3], rows, None, None)

    assert {a["route"] for d in stats["days"] for a in d["arrivals"]} == {
        "3400",
        "P9540",
    }


def test_congestion_means_known_levels_per_slot() -> None:
    rows = [
        row(D2, 8, 5, 1),
        row(D2, 8, 7, 4),
        row(D3, 8, 9, None),
        row(D3, 8, 12, 0),
        row(D3, 8, 13, -1),
        row(D3, 8, 14, 5),
    ]

    stats = congestion_stats([D2, D3], rows)

    assert stats["slots"] == [
        {"slot": "08:00", "mean_crowded": 2.5, "samples": 2},
    ]
    assert stats["sample_days"] == 1
    assert stats["insufficient_data"] is True


def test_congestion_without_known_levels_is_insufficient_and_empty() -> None:
    stats = congestion_stats([D2, D3], [row(D2, 8, 5, None), row(D3, 8, 5, 0)])

    assert stats == {"slots": [], "sample_days": 0, "insufficient_data": True}
