import pytest

from billing.cache import RateCache


def test_capacity_must_be_positive():
    with pytest.raises(ValueError):
        RateCache(0)


def test_put_and_get():
    c = RateCache(2)
    c.put("a", 1)
    assert c.get("a") == 1
    assert c.get("missing", "d") == "d"


def test_oldest_entry_is_evicted_when_full():
    c = RateCache(2)
    c.put("a", 1)
    c.put("b", 2)
    c.put("c", 3)
    assert c.keys() == ["b", "c"]
