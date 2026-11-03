from datetime import date

import pytest

from datekit import add_business_days, days_between, is_leap_year


def test_is_leap_year():
    assert is_leap_year(2024) is True
    assert is_leap_year(2023) is False
    assert is_leap_year(1900) is False
    assert is_leap_year(2000) is True
    assert is_leap_year(2100) is False


def test_days_between():
    assert days_between(date(2024, 1, 10), date(2024, 1, 1)) == 9
    assert days_between(date(2024, 1, 1), date(2024, 1, 1)) == 0


def test_add_business_days():
    assert add_business_days(date(2024, 1, 5), 0) == date(2024, 1, 5)
    assert add_business_days(date(2024, 1, 1), 2) == date(2024, 1, 3)
    assert add_business_days(date(2024, 1, 5), 1) == date(2024, 1, 8)
    assert add_business_days(date(2024, 1, 5), 5) == date(2024, 1, 12)
    assert add_business_days(date(2024, 1, 6), 1) == date(2024, 1, 8)
    with pytest.raises(ValueError):
        add_business_days(date(2024, 1, 1), -1)
