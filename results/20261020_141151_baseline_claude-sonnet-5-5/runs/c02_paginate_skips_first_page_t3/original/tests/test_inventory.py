import pytest

from inventory import low_stock, paginate, total_pages


def test_paginate_rejects_zero_page():
    with pytest.raises(ValueError):
        paginate([1, 2, 3], 0, 2)


def test_paginate_past_end_is_empty():
    assert paginate([1, 2, 3], 10, 2) == []


def test_low_stock_sorted():
    assert low_stock({"b": 1, "a": 2, "c": 9}, 5) == ["a", "b"]


def test_total_pages_zero_items():
    assert total_pages(0, 5) == 0


def test_total_pages_rejects_zero_per_page():
    with pytest.raises(ValueError):
        total_pages(5, 0)


def test_first_page_returns_first_items():
    assert paginate(list(range(10)), 1, 3) == [0, 1, 2]
