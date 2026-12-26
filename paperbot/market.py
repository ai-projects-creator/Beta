"""US stock market calendar: which days are trading days, and how the series counts them."""
from __future__ import annotations

from datetime import date, timedelta

FIRST_DAY = date(2026, 12, 14)  # the robots' first live trading day


def _easter(y: int) -> date:
    a, b, c = y % 19, y // 100, y % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    k = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * k) // 451
    n = h + k - 7 * m + 114
    return date(y, n // 31, n % 31 + 1)


def _nth(y: int, month: int, weekday: int, n: int) -> date:
    first = date(y, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def holidays(y: int) -> set[date]:
    """New York Stock Exchange holidays. A Sunday holiday moves to Monday, a Saturday one to Friday (except New Year)."""
    out = {_nth(y, 1, 0, 3), _nth(y, 2, 0, 3), _easter(y) - timedelta(days=2), _nth(y, 6, 0, 1) - timedelta(days=7),
           _nth(y, 9, 0, 1), _nth(y, 11, 3, 4)}
    for d in (date(y, 1, 1), date(y, 6, 19), date(y, 7, 4), date(y, 12, 25)):
        if d.weekday() == 6:
            d += timedelta(days=1)
        elif d.weekday() == 5:
            if d.month == 1:
                continue
            d -= timedelta(days=1)
        out.add(d)
    return out


def is_open(d: date) -> bool:
    return d.weekday() < 5 and d not in holidays(d.year)


def day_number(d: date) -> int:
    """Trading days since the start, counting the first one as day 1."""
    return sum(is_open(FIRST_DAY + timedelta(days=i)) for i in range((d - FIRST_DAY).days + 1))


def week_number(monday: date) -> int:
    return (monday - FIRST_DAY).days // 7 + 1


def month_number(d: date) -> int:
    return (d.year - FIRST_DAY.year) * 12 + d.month - FIRST_DAY.month + 1


def month_end(d: date) -> date:
    return (d.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


def short(d: date) -> str:
    return d.strftime("%d.%m.%y")
