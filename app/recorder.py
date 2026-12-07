"""자동 조회 결과에서 찾은 도착 기록을 DB 에 쌓고 오래된 것을 지운다."""

from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.arrivals import StopInfo
from app.events import ArrivalTracker
from app.models import ArrivalEvent
from app.store import KST


class EventRecorder:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        tracker: ArrivalTracker,
        retention_days: int,
    ) -> None:
        self._sessions = session_factory
        self._tracker = tracker
        self._retention = timedelta(days=retention_days)
        self._purged_on: date | None = None

    async def __call__(
        self, stop: StopInfo, arrivals: list[dict[str, Any]], now: datetime
    ) -> None:
        detected = self._tracker.update(stop.station_number, arrivals, now)
        today = now.astimezone(KST).date()
        if not detected and self._purged_on == today:
            return
        async with self._sessions() as session:
            session.add_all(
                ArrivalEvent(
                    station_number=d.station_number,
                    route=d.route,
                    sta_order=d.sta_order,
                    plate_no=d.plate_no,
                    kind=d.kind,
                    arrived_at=d.arrived_at,
                    service_date=d.arrived_at.astimezone(KST).date(),
                    last_seen_at=d.last_seen_at,
                    last_predict_sec=d.last_predict_sec,
                    crowded=d.crowded,
                    remain_seat_cnt=d.remain_seat_cnt,
                )
                for d in detected
            )
            if self._purged_on != today:
                await session.execute(
                    delete(ArrivalEvent).where(
                        ArrivalEvent.service_date < today - self._retention
                    )
                )
            await session.commit()
        self._purged_on = today
