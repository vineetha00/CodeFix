import pytest

from billing.parse import parse_order_line


def test_parse_a_line():
    assert parse_order_line(" SKU-1 , 3 , 12.50 ") == ("SKU-1", 3, 1250)


def test_wrong_number_of_fields():
    with pytest.raises(ValueError):
        parse_order_line("SKU-1, 3")


def test_missing_sku():
    with pytest.raises(ValueError):
        parse_order_line(" , 1, 1.00")


def test_zero_quantity_is_rejected():
    with pytest.raises(ValueError):
        parse_order_line("SKU-1, 0, 1.00")
