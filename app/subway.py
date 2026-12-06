"""정왕역 지하철 시간표. TAGO 에서 받아 Redis 에 두고 하루에 한 번만 갱신한다."""

import asyncio
import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Literal

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.arrivals import now_kst
from app.tago import TagoClient, TagoError

log = logging.getLogger(__name__)

DayType = Literal["weekday", "saturday", "holiday"]
DAY_CODES: dict[str, str] = {"weekday": "01", "saturday": "02", "holiday": "03"}
# 한국공학대역이 따로 없어 정왕역이 학교 최근접 역이다. (TAGO 역 ID, 노선 이름)
STATIONS = (("MTRKR4455", "4호선"), ("MTRKRK1K257", "수인분당선"))
DIRECTIONS = {"U": "up", "D": "down"}
REFRESH_AFTER = timedelta(hours=24)
RETRY_AFTER = timedelta(hours=1)
# 새로 받은 열차 수가 직전 정상본의 이 비율 밑이면 데이터 오류로 보고 버린다.
MIN_KEEP_RATIO = 0.5
# 만료돼도 갱신이 계속 실패하는 동안 마지막 정상본을 줄 수 있게 남기는 시간(초)이다.
KEEP_SECONDS = 14 * 86400


class TimetableUnavailable(Exception):
    """TAGO 를 부를 수 없고 쓸 cache 도 없다."""


@dataclass(frozen=True)
class TimetableResult:
    day_type: str
    source_day_type: str
    fetched_at: datetime
    stale: bool
    version: str
    trains: list[dict[str, str]]


def day_type_of(day: date) -> DayType:
    """요일만으로 정한다. 공휴일은 알 수 없어 호출하는 쪽이 holiday 를 넘겨야 한다."""
    return (
        "weekday",
        "weekday",
        "weekday",
        "weekday",
        "weekday",
        "saturday",
        "holiday",
    )[day.weekday()]


def _time(raw: Any) -> str | None:
    text = str(raw or "")
    if len(text) != 6 or not text.isdigit():
        return None
    return f"{text[:2]}:{text[2:4]}:{text[4:]}"


def _trains(
    rows: list[dict[str, Any]], line: str, up_down: str
) -> list[dict[str, str]]:
    trains = []
    for row in rows:
        dep, arr = _time(row.get("depTime")), _time(row.get("arrTime"))
        if dep is None:
            continue
        trains.append(
            {
                "line": line,
                "direction": DIRECTIONS[up_down],
                "dep": dep,
                "arr": arr or dep,
                "dest": str(row.get("endSubwayStationNm", "")),
            }
        )
    return trains


class SubwayService:
    def __init__(
        self,
        redis: Redis,
        tago: TagoClient,
        keys: tuple[str, ...],
        clock=now_kst,
    ) -> None:
        self._redis = redis
        self._tago = tago
        self._keys = keys
        self._clock = clock
        self._lock = asyncio.Lock()

    async def timetable(self, day_type: DayType) -> TimetableResult:
        """day_type 의 하루 시간표. 토요일 자료가 없으면 일요일 자료를 대신 준다."""
        used = day_type
        trains, fetched_at, stale = await self._load(used)
        if not trains and day_type == "saturday":
            # TAGO 에 토요일(02) 자료가 없다. 일요일(03) 대체가 맞는지는 확인 전이다.
            used = "holiday"
            trains, fetched_at, stale = await self._load(used)
        trains.sort(key=lambda t: (t["dep"], t["line"], t["direction"]))
        version = hashlib.sha1(
            json.dumps(trains, ensure_ascii=False).encode()
        ).hexdigest()[:16]
        return TimetableResult(day_type, used, fetched_at, stale, version, trains)

    async def _load(self, day_type: str) -> tuple[list[dict[str, str]], datetime, bool]:
        trains: list[dict[str, str]] = []
        oldest: datetime | None = None
        stale = False
        for station_id, line in STATIONS:
            for up_down in DIRECTIONS:
                payload, is_stale = await self._one(station_id, line, day_type, up_down)
                trains.extend(payload["trains"])
                stale = stale or is_stale
                fetched = datetime.fromisoformat(payload["fetchedAt"])
                oldest = fetched if oldest is None else min(oldest, fetched)
        return trains, oldest or self._clock(), stale

    async def _one(
        self, station_id: str, line: str, day_type: str, up_down: str
    ) -> tuple[dict[str, Any], bool]:
        name = f"subway:{station_id}:{DAY_CODES[day_type]}:{up_down}"
        try:
            cached = await self._read(name)
            if cached is not None and self._clock() < self._due(cached):
                return cached, "nextTry" in cached
            async with self._lock:
                cached = await self._read(name)
                if cached is not None and self._clock() < self._due(cached):
                    return cached, "nextTry" in cached
                return await self._refresh(
                    name, station_id, line, day_type, up_down, cached
                )
        except RedisError:
            raise TimetableUnavailable("redis") from None

    async def _refresh(
        self,
        name: str,
        station_id: str,
        line: str,
        day_type: str,
        up_down: str,
        cached: dict[str, Any] | None,
    ) -> tuple[dict[str, Any], bool]:
        now = self._clock()
        try:
            if not self._keys:
                raise TagoError("no key")
            rows = await self._tago.timetable(
                station_id, DAY_CODES[day_type], up_down, self._keys[0]
            )
            trains = _trains(rows, line, up_down)
            if cached is not None and len(trains) < MIN_KEEP_RATIO * len(
                cached["trains"]
            ):
                raise TagoError(f"count dropped {len(cached['trains'])}->{len(trains)}")
        except TagoError as error:
            log.warning("지하철 시간표 갱신 실패 %s: %s", name, error)
            if cached is None:
                raise TimetableUnavailable(str(error)) from None
            cached["nextTry"] = (now + RETRY_AFTER).isoformat()
            await self._redis.set(name, json.dumps(cached), ex=KEEP_SECONDS)
            return cached, True
        payload = {"fetchedAt": now.isoformat(), "trains": trains}
        await self._redis.set(name, json.dumps(payload), ex=KEEP_SECONDS)
        return payload, False

    @staticmethod
    def _due(payload: dict[str, Any]) -> datetime:
        due = datetime.fromisoformat(payload["fetchedAt"]) + REFRESH_AFTER
        retry = payload.get("nextTry")
        return max(due, datetime.fromisoformat(retry)) if retry else due

    async def _read(self, name: str) -> dict[str, Any] | None:
        raw = await self._redis.get(name)
        return None if raw is None else json.loads(raw)
