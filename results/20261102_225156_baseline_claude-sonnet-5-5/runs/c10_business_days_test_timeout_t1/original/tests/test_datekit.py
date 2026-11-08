from datetime import date

import pytest

from datekit import add_business_days, days_between, is_leap_year


def test_days_between_is_absolute():
    assert days_between(date(2024, 1, 10), date(2024, 1, 1)) == 9


def test_common_leap_years():
    assert is_leap_year(2023) is False
    assert is_leap_year(2024) is True
    assert is_leap_year(1900) is False


def test_add_zero_business_days():
    assert add_business_days(date(2024, 1, 5), 0) == date(2024, 1, 5)


def test_add_business_days_midweek():
    assert add_business_days(date(2024, 1, 1), 2) == date(2024, 1, 3)


def test_add_business_days_rejects_negative():
    with pytest.raises(ValueError):
        add_business_days(date(2024, 1, 1), -1)


def test_skips_weekend():
    assert add_business_days(date(2024, 1, 5), 1) == date(2024, 1, 8)
