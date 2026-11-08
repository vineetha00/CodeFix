"""Date helpers."""
from datetime import date, timedelta


def is_leap_year(year: int) -> bool:
    """Gregorian leap-year rule."""
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def days_between(a: date, b: date) -> int:
    """Absolute number of days between two dates."""
    return abs((b - a).days)


def add_business_days(start: date, n: int) -> date:
    """Add n business days (Mon-Fri) to start. n must be >= 0."""
    if n < 0:
        raise ValueError("n must be >= 0")
    current = start
    remaining = n
    while remaining > 0:
        current += timedelta(days=1)
        if current.weekday() <= 5:
            remaining -= 1
    return current
