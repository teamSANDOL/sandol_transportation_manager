"""정류장과 노선 테이블."""

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    Text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Stop(Base):
    __tablename__ = "stops"

    id: Mapped[int] = mapped_column(primary_key=True)
    station_number: Mapped[str] = mapped_column(Text, unique=True)
    station_id: Mapped[str] = mapped_column(Text, unique=True)
    name: Mapped[str] = mapped_column(Text)
    priority: Mapped[int] = mapped_column(SmallInteger)
    polled: Mapped[bool] = mapped_column(Boolean)

    stop_routes: Mapped[list["StopRoute"]] = relationship(
        back_populates="stop", order_by="(StopRoute.route_id, StopRoute.sta_order)"
    )


class Route(Base):
    __tablename__ = "routes"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(Text, unique=True)
    # 01 문서 개요표의 경유지 1, 2. 표에 없는 노선은 null 이다.
    via: Mapped[str | None] = mapped_column(Text)


class StopRoute(Base):
    __tablename__ = "stop_routes"
    __table_args__ = (CheckConstraint("direction IN ('commute', 'return', 'both')"),)

    # 같은 노선이 한 정류장에 두 번 서면(회차 전후) sta_order 가 다른 두 행이다.
    stop_id: Mapped[int] = mapped_column(ForeignKey("stops.id"), primary_key=True)
    route_id: Mapped[int] = mapped_column(ForeignKey("routes.id"), primary_key=True)
    sta_order: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    direction: Mapped[str] = mapped_column(Text)
    gbis_route_id: Mapped[str] = mapped_column(Text)
    dest_name: Mapped[str] = mapped_column(Text)

    stop: Mapped[Stop] = relationship(back_populates="stop_routes")
    route: Mapped[Route] = relationship()


class ArrivalEvent(Base):
    """버스가 정류장에서 사라진 한 번. 통계는 kind 가 arrived 인 행만 쓴다."""

    __tablename__ = "arrival_events"
    __table_args__ = (
        CheckConstraint("kind IN ('arrived', 'unknown')"),
        Index("ix_arrival_events_lookup", "station_number", "service_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # 정류장 행이 바뀌어도 기록은 남도록 FK 를 걸지 않는다.
    station_number: Mapped[str] = mapped_column(Text)
    route: Mapped[str] = mapped_column(Text)
    sta_order: Mapped[int] = mapped_column(SmallInteger)
    plate_no: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    arrived_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    service_date: Mapped[date] = mapped_column(Date)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_predict_sec: Mapped[int] = mapped_column(Integer)
    crowded: Mapped[int | None] = mapped_column(SmallInteger)
    remain_seat_cnt: Mapped[int | None] = mapped_column(SmallInteger)
