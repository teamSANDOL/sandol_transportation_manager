from datetime import date

from app.daytype import DayClassifier


def test_classifies_weekday_and_weekend() -> None:
    c = DayClassifier()

    assert c.classify(date(2026, 12, 7)) == "weekday"
    assert c.classify(date(2026, 12, 5)) == "saturday"
    assert c.classify(date(2026, 12, 6)) == "sunday"


def test_public_and_substitute_holidays_are_holiday() -> None:
    c = DayClassifier()

    assert c.classify(date(2026, 12, 25)) == "holiday"
    # 삼일절이 일요일이라 3월 2일 월요일이 대체공휴일이다.
    assert c.classify(date(2026, 3, 2)) == "holiday"


def test_holiday_wins_over_weekend() -> None:
    assert DayClassifier().classify(date(2026, 9, 26)) == "holiday"


def test_extra_holidays_cover_late_announced_days() -> None:
    day = date(2026, 12, 8)

    assert DayClassifier().classify(day) == "weekday"
    assert DayClassifier(frozenset({day})).classify(day) == "holiday"
