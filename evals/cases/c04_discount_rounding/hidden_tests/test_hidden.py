from decimal import Decimal

import pytest

from cart import apply_discount, cart_total, line_total


def test_line_total():
    assert line_total(Decimal("0.125"), 1) == Decimal("0.13")
    assert line_total(Decimal("2.50"), 2) == Decimal("5.00")


def test_apply_discount():
    assert apply_discount(Decimal("10.05"), 50) == Decimal("5.03")
    assert apply_discount(Decimal("19.99"), 0) == Decimal("19.99")
    assert apply_discount(Decimal("100.00"), 100) == Decimal("0.00")
    assert apply_discount(Decimal("0.50"), 50) == Decimal("0.25")
    with pytest.raises(ValueError):
        apply_discount(Decimal("1.00"), 101)


def test_cart_total():
    assert cart_total([(Decimal("2.50"), 2), (Decimal("1.00"), 1)]) == Decimal("6.00")
    assert cart_total([(Decimal("10.05"), 1)], 50) == Decimal("5.03")
