"""지하철 시간표 API. 시간표만 준다. 실시간 도착은 다루지 않는다."""

from datetime import date, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from app.arrivals import now_kst
from app.ratelimit import rate_limit
from app.stops import Camel
from app.subway import DayType, TimetableUnavailable, day_type_of

router = APIRouter(prefix="/subway", dependencies=[Depends(rate_limit)])

STATION_NAME = "정왕"
MAX_DAYS_AHEAD = 366


class TrainOut(Camel):
    line: str
    direction: Literal["up", "down"]
    dep: str
    arr: str
    dest: str


class TimetableOut(Camel):
    station: str
    date: date
    day_type: DayType
    # 자료가 없어 다른 요일 구분의 시간표로 대신했으면 그 구분이다.
    source_day_type: DayType
    fetched_at: str
    stale: bool
    version: str
    trains: list[TrainOut]


@router.get("/timetable", response_model=TimetableOut)
async def timetable(
    request: Request,
    response: Response,
    day: Annotated[date | None, Query(alias="date")] = None,
    day_type: Annotated[DayType | None, Query(alias="dayType")] = None,
) -> TimetableOut | Response:
    """date(기본 오늘, KST)의 정왕역 시간표.

    공휴일은 서버가 알 수 없으므로 앱이 dayType=holiday 로 넘긴다.
    """
    today = now_kst().date()
    target = day or today
    if abs(target - today) > timedelta(days=MAX_DAYS_AHEAD):
        raise HTTPException(status_code=422, detail="조회할 수 없는 날짜다.")
    try:
        result = await request.app.state.subway.timetable(
            day_type or day_type_of(target)
        )
    except TimetableUnavailable:
        raise HTTPException(
            status_code=503, detail="지하철 시간표를 가져오지 못했다."
        ) from None
    etag = f'"{result.version}"'
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag})
    response.headers["ETag"] = etag
    return TimetableOut(
        station=STATION_NAME,
        date=target,
        day_type=result.day_type,  # type: ignore[arg-type]
        source_day_type=result.source_day_type,  # type: ignore[arg-type]
        fetched_at=result.fetched_at.isoformat(),
        stale=result.stale,
        version=result.version,
        trains=[TrainOut(**t) for t in result.trains],  # type: ignore[arg-type]
    )
