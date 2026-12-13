"""날짜 유형 분류. 공휴일은 대체공휴일까지 holidays 패키지가 안다."""

from datetime import date
from typing import Literal

import holidays

DayType = Literal["weekday", "saturday", "sunday", "holiday"]

_BY_WEEKDAY: tuple[DayType, ...] = (
    "weekday",
    "weekday",
    "weekday",
    "weekday",
    "weekday",
    "saturday",
    "sunday",
)


class DayClassifier:
    def __init__(self, extra_holidays: frozenset[date] = frozenset()) -> None:
        self._kr = holidays.KR()
        self._extra = extra_holidays

    def classify(self, day: date) -> DayType:
        """공휴일이면 요일과 무관하게 holiday 다."""
        if day in self._kr or day in self._extra:
            return "holiday"
        return _BY_WEEKDAY[day.weekday()]
