from datetime import date

from app.daytype import DayClassifier
from app.reference import reference_days

classify = DayClassifier().classify


def days(today: date) -> tuple[date, ...]:
    return reference_days(today, classify).days


def test_monday_uses_same_weekday_three_weeks() -> None:
    assert days(date(2026, 12, 7)) == (
        date(2026, 12, 7),
        date(2026, 11, 30),
        date(2026, 11, 23),
    )


def test_tuesday_uses_today_yesterday_and_seven_days_ago() -> None:
    assert days(date(2026, 12, 8)) == (
        date(2026, 12, 8),
        date(2026, 12, 7),
        date(2026, 12, 1),
    )


def test_seven_days_ago_holiday_goes_one_more_week_back() -> None:
    # 9월 24일 목요일은 추석 전날이라 건너뛴다.
    assert days(date(2026, 10, 1)) == (
        date(2026, 10, 1),
        date(2026, 9, 30),
        date(2026, 9, 17),
    )


def test_day_after_holiday_falls_back_to_same_weekday() -> None:
    # 3월 2일이 대체공휴일이라 어제를 쓰지 않는다. 2월 17일(설날)도 건너뛴다.
    assert days(date(2026, 3, 3)) == (
        date(2026, 3, 3),
        date(2026, 2, 24),
        date(2026, 2, 10),
    )


def test_saturday_never_mixes_weekdays() -> None:
    # 어제(금요일 12-25)가 공휴일이라 어차피 같은 요일 가지다.
    assert days(date(2026, 12, 26)) == (
        date(2026, 12, 26),
        date(2026, 12, 19),
        date(2026, 12, 12),
    )
    # 어제가 평일이어도 토요일은 같은 요일 가지로 간다.
    assert days(date(2026, 12, 19)) == (
        date(2026, 12, 19),
        date(2026, 12, 12),
        date(2026, 12, 5),
    )


def test_holiday_without_recent_holidays_falls_back_to_sundays() -> None:
    ref = reference_days(date(2026, 12, 25), classify)

    assert ref.day_type == "holiday"
    assert ref.days == (date(2026, 12, 25), date(2026, 12, 20), date(2026, 12, 13))
    assert ref.fallback == "sunday"


def test_holiday_uses_recent_holidays_first() -> None:
    ref = reference_days(date(2026, 9, 26), classify)

    assert ref.days == (date(2026, 9, 26), date(2026, 9, 25), date(2026, 9, 24))
    assert ref.fallback is None


def test_normal_weekday_has_no_fallback_marker() -> None:
    assert reference_days(date(2026, 12, 8), classify).fallback is None
