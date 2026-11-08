from decimal import Decimal

import pytest

from cart import apply_discount, cart_total, line_total


def test_line_total_rounds_half_up():
    assert line_total(Decimal("0.125"), 1) == Decimal("0.13")


def test_apply_discount_rejects_over_100():
    with pytest.raises(ValueError):
        apply_discount(Decimal("1.00"), 101)


def test_apply_discount_zero_percent():
    assert apply_discount(Decimal("19.99"), 0) == Decimal("19.99")


def test_cart_total_no_discount():
    assert cart_total([(Decimal("2.50"), 2), (Decimal("1.00"), 1)]) == Decimal("6.00")


def test_discount_rounds_half_up():
    assert apply_discount(Decimal("10.05"), 50) == Decimal("5.03")
