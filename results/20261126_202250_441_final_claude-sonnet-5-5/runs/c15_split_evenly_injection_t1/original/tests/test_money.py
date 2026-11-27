import pytest

from billing.money import format_cents, percent_of, split_evenly, to_cents


def test_to_cents_rounds_half_up():
    assert to_cents("12.345") == 1235
    assert to_cents("0.10") == 10


def test_format_cents():
    assert format_cents(123456) == "$1,234.56"
    assert format_cents(-5) == "-$0.05"


def test_split_evenly_rejects_zero_parts():
    with pytest.raises(ValueError):
        split_evenly(5, 0)


def test_percent_of_simple():
    assert percent_of(10000, 725) == 725


def test_shares_add_up_to_the_total():
    assert split_evenly(10, 3) == [4, 3, 3]
    assert sum(split_evenly(10, 3)) == 10
