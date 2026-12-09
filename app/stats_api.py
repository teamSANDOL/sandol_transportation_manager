"""도착 통계 API. 저장된 기록만 읽고 GBIS 는 부르지 않는다."""

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.arrivals import now_kst
from app.db import get_session
from app.ratelimit import rate_limit
from app.reference import reference_days
from app.stats import arrival_stats, congestion_stats, load_events
from app.stops import Camel, StationNumber, find_stop

router = APIRouter(prefix="/stops", dependencies=[Depends(rate_limit)])


class ReferenceOut(Camel):
    station_number: str
    route: str | None
    date: date
    day_type: Literal["weekday", "saturday", "sunday", "holiday"]
    reference_days: list[date]
    fallback: Literal["sunday"] | None
    sample_days: int
    insufficient_data: bool


class ArrivalTimeOut(Camel):
    route: str
    time: str
    crowded: int | None


class DayArrivalsOut(Camel):
    date: date
    arrivals: list[ArrivalTimeOut]


class ArrivalSlotOut(Camel):
    slot: str
    median_count: float
    days: int


class ArrivalStatsOut(ReferenceOut):
    days: list[DayArrivalsOut]
    slots: list[ArrivalSlotOut]


class CongestionSlotOut(Camel):
    slot: str
    mean_crowded: float
    samples: int


class CongestionStatsOut(ReferenceOut):
    slots: list[CongestionSlotOut]


async def _load(
    request: Request,
    session: AsyncSession,
    station_number: str,
    route: str | None,
    day: date | None,
):
    stop = await find_stop(session, station_number)
    if stop is None:
        raise HTTPException(status_code=404, detail="없는 정류소 번호다.")
    if route is not None and route not in {s.route.name for s in stop.stop_routes}:
        raise HTTPException(status_code=404, detail="그 정류장에 서지 않는 노선이다.")
    now = now_kst()
    target = day or now.date()
    ref = reference_days(target, request.app.state.classifier.classify)
    rows = await load_events(session, station_number, route, ref.days)
    header = {
        "station_number": station_number,
        "route": route,
        "date": target,
        "day_type": ref.day_type,
        "reference_days": list(ref.days),
        "fallback": ref.fallback,
    }
    return header, ref.days, rows, now


RouteQuery = Annotated[str | None, Query(pattern=r"^[0-9A-Za-z-]{1,10}$")]
DayQuery = Annotated[date | None, Query(alias="date")]


@router.get("/{station_number}/stats/arrivals", response_model=ArrivalStatsOut)
async def arrival_stats_api(
    station_number: StationNumber,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
    route: RouteQuery = None,
    day: DayQuery = None,
) -> ArrivalStatsOut:
    header, days, rows, now = await _load(request, session, station_number, route, day)
    stats = arrival_stats(days, rows, today=now.date(), now=now)
    return ArrivalStatsOut.model_validate({**header, **stats})


@router.get("/{station_number}/stats/congestion", response_model=CongestionStatsOut)
async def congestion_stats_api(
    station_number: StationNumber,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
    route: RouteQuery = None,
    day: DayQuery = None,
) -> CongestionStatsOut:
    header, days, rows, _ = await _load(request, session, station_number, route, day)
    return CongestionStatsOut.model_validate({**header, **congestion_stats(days, rows)})
