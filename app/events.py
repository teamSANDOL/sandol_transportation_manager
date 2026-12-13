"""조회 결과를 이어서 보고 버스가 정류장에 도착한 순간을 추론한다.

GBIS 는 도착 사건이 아니라 예측만 준다. 목록에서 사라진 버스의 마지막 예측이 임계값
이하이면 도착, 크면 결행이나 누락일 수 있어 unknown 으로 남긴다.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal


@dataclass(frozen=True)
class DetectedArrival:
    station_number: str
    route: str
    sta_order: int
    plate_no: str
    kind: Literal["arrived", "unknown"]
    arrived_at: datetime
    last_seen_at: datetime
    last_predict_sec: int
    crowded: int | None
    remain_seat_cnt: int | None


@dataclass(frozen=True)
class _Seen:
    seen_at: datetime
    predict_sec: int
    crowded: int | None
    remain_seat_cnt: int | None


def _predict_sec(bus: dict[str, Any]) -> int | None:
    if bus.get("predict_sec") is not None:
        return bus["predict_sec"]
    minutes = bus.get("predict_minutes")
    return None if minutes is None else minutes * 60


class ArrivalTracker:
    """정류장별로 직전 조회에 보인 버스를 기억한다. 재시작하면 잊는다."""

    def __init__(self, threshold_seconds: int) -> None:
        self._threshold = threshold_seconds
        self._seen: dict[str, dict[tuple[str, int, str], _Seen]] = {}

    def update(
        self, station_number: str, arrivals: list[dict[str, Any]], now: datetime
    ) -> list[DetectedArrival]:
        """이번 조회 결과를 넣고, 이번에 사라진 버스를 사건으로 돌려준다."""
        current: dict[tuple[str, int, str], _Seen] = {}
        for arrival in arrivals:
            for bus in arrival["buses"]:
                sec = _predict_sec(bus)
                if bus.get("plate_no") is None or sec is None:
                    continue
                key = (arrival["route"], arrival["sta_order"], bus["plate_no"])
                current[key] = _Seen(
                    now, sec, bus.get("crowded"), bus.get("remain_seat_cnt")
                )
        gone = {
            k: v
            for k, v in self._seen.get(station_number, {}).items()
            if k not in current
        }
        self._seen[station_number] = current
        return [self._event(station_number, k, v) for k, v in gone.items()]

    def _event(
        self, station_number: str, key: tuple[str, int, str], seen: _Seen
    ) -> DetectedArrival:
        route, sta_order, plate_no = key
        return DetectedArrival(
            station_number=station_number,
            route=route,
            sta_order=sta_order,
            plate_no=plate_no,
            kind="arrived" if seen.predict_sec <= self._threshold else "unknown",
            arrived_at=seen.seen_at + timedelta(seconds=seen.predict_sec),
            last_seen_at=seen.seen_at,
            last_predict_sec=seen.predict_sec,
            crowded=seen.crowded,
            remain_seat_cnt=seen.remain_seat_cnt,
        )
