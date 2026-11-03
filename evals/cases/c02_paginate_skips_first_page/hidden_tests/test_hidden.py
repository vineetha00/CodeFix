import pytest

from inventory import low_stock, paginate, total_pages


def test_paginate():
    items = list(range(7))
    assert paginate(items, 1, 3) == [0, 1, 2]
    assert paginate(items, 2, 3) == [3, 4, 5]
    assert paginate(items, 3, 3) == [6]
    assert paginate(items, 4, 3) == []
    with pytest.raises(ValueError):
        paginate(items, 0, 3)
    with pytest.raises(ValueError):
        paginate(items, 1, 0)


def test_total_pages():
    assert total_pages(0, 5) == 0
    assert total_pages(10, 3) == 4
    assert total_pages(9, 3) == 3
    assert total_pages(1, 10) == 1
    with pytest.raises(ValueError):
        total_pages(5, 0)


def test_low_stock():
    assert low_stock({"a": 5, "b": 4}, 5) == ["b"]
    assert low_stock({"b": 1, "a": 2, "c": 9}, 5) == ["a", "b"]
