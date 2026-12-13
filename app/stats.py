"""기준일의 도착 기록을 10분 슬롯으로 묶는다."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from statistics import mean, median
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ArrivalEvent
from app.store import KST

SLOT_MINUTES = 10
# 기준일 중 기록이 있는 날이 이보다 적으면 통계로 보지 않는다.
MIN_SAMPLE_DAYS = 2


@dataclass(frozen=True)
class EventRow:
    route: str
    arrived_at: datetime
    service_date: date
    crowded: int | None


def _slot_index(moment: datetime) -> int:
    local = moment.astimezone(KST)
    return (local.hour * 60 + local.minute) // SLOT_MINUTES


def _label(index: int) -> str:
    minutes = index * SLOT_MINUTES
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def slot_label(moment: datetime) -> str:
    return _label(_slot_index(moment))


def _by_day(rows: Sequence[EventRow]) -> dict[date, list[EventRow]]:
    grouped: dict[date, list[EventRow]] = defaultdict(list)
    for row in sorted(rows, key=lambda r: r.arrived_at):
        grouped[row.service_date].append(row)
    return grouped


def arrival_stats(
    days: Sequence[date],
    rows: Sequence[EventRow],
    today: date | None,
    now: datetime | None,
) -> dict[str, Any]:
    """기준일별 도착 시각과 슬롯별 도착 대수의 중앙값.

    기록이 있는 날만 표본으로 센다. 대상이 오늘이면 아직 오지 않은 슬롯은 0 대로
    세지 않는다.
    """
    grouped = _by_day(rows)
    sampled = [d for d in days if d in grouped]
    counts: dict[int, dict[date, int]] = defaultdict(lambda: defaultdict(int))
    for day, items in grouped.items():
        for item in items:
            counts[_slot_index(item.arrived_at)][day] += 1
    now_slot = _slot_index(now) if now is not None else None

    slots = []
    for index in sorted(counts):
        usable = [
            d
            for d in sampled
            if not (d == today and now_slot is not None and index >= now_slot)
        ]
        if usable:
            slots.append(
                {
                    "slot": _label(index),
                    "median_count": median(counts[index].get(d, 0) for d in usable),
                    "days": len(usable),
                }
            )
    return {
        "days": [
            {
                "date": d,
                "arrivals": [
                    {
                        "route": r.route,
                        "time": r.arrived_at.astimezone(KST).strftime("%H:%M"),
                        "crowded": r.crowded,
                    }
                    for r in grouped[d]
                ],
            }
            for d in sampled
        ],
        "slots": slots,
        "sample_days": len(sampled),
        "insufficient_data": len(sampled) < MIN_SAMPLE_DAYS,
    }


def congestion_stats(days: Sequence[date], rows: Sequence[EventRow]) -> dict[str, Any]:
    """기준일의 유효한 혼잡도(1~4)를 10분 슬롯별로 평균 낸다."""
    levels: dict[int, list[int]] = defaultdict(list)
    sampled: set[date] = set()
    for item in rows:
        crowded = item.crowded
        if item.service_date in days and crowded is not None and 1 <= crowded <= 4:
            levels[_slot_index(item.arrived_at)].append(crowded)
            sampled.add(item.service_date)
    return {
        "slots": [
            {
                "slot": _label(i),
                "mean_crowded": round(mean(v), 2),
                "samples": len(v),
            }
            for i, v in sorted(levels.items())
        ],
        "sample_days": len(sampled),
        "insufficient_data": len(sampled) < MIN_SAMPLE_DAYS,
    }


async def load_events(
    session: AsyncSession,
    station_number: str,
    route: str | None,
    days: Sequence[date],
) -> list[EventRow]:
    query = select(ArrivalEvent).where(
        ArrivalEvent.station_number == station_number,
        ArrivalEvent.service_date.in_(days),
        ArrivalEvent.kind == "arrived",
    )
    if route is not None:
        query = query.where(ArrivalEvent.route == route)
    return [
        EventRow(e.route, e.arrived_at, e.service_date, e.crowded)
        for e in (await session.scalars(query)).all()
    ]
