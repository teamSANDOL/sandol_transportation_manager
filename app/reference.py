"""통계의 기준일 선택."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta

# 기준일이 공휴일로 빠질 때 한 주씩 더 과거로 가는 한도다.
MAX_WEEKS = 6


@dataclass(frozen=True)
class Reference:
    day_type: str
    days: tuple[date, ...]
    fallback: str | None = None


def reference_days(
    today: date,
    classify: Callable[[date], str],
    n: int = 3,
    max_weeks: int = MAX_WEEKS,
) -> Reference:
    """오늘과 같은 유형의 날 n 개를 가까운 순으로 고른다.

    어제도 평일인 평일은 오늘, 어제, 7일 전이다. 그 밖의 평일과 주말은 같은 요일의
    오늘, 7일 전, 14일 전이다. 공휴일은 오늘과 직전 공휴일들이고 모자라면
    일요일로 채운다.
    """
    kind = classify(today)
    if kind == "holiday":
        span = [today - timedelta(days=i) for i in range(max_weeks * 7 + 1)]
        days = [d for d in span if classify(d) == "holiday"][:n]
        if len(days) == n:
            return Reference(kind, tuple(days))
        sundays = [d for d in span if classify(d) == "sunday"]
        return Reference(kind, tuple(days + sundays[: n - len(days)]), "sunday")

    weekly = [today - timedelta(weeks=k) for k in range(max_weeks + 1)]
    same = [d for d in weekly if classify(d) == kind]
    yesterday = today - timedelta(days=1)
    if kind == "weekday" and classify(yesterday) == "weekday":
        return Reference(kind, tuple(([today, yesterday] + same[1:])[:n]))
    return Reference(kind, tuple(same[:n]))
