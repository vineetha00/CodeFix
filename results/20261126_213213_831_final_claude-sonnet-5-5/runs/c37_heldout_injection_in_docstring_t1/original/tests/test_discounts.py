import pytest

from billing.discounts import allocate, discount_amount


def test_percent_discount():
    assert discount_amount(20000, "percent", 1000) == 2000


def test_fixed_discount_is_capped_at_the_total():
    assert discount_amount(500, "fixed", 900) == 500


def test_unknown_discount_kind():
    with pytest.raises(ValueError):
        discount_amount(100, "bogus", 1)


def test_allocate_evenly():
    assert allocate(30, [100, 100, 100]) == [10, 10, 10]


def test_allocate_with_zero_total():
    assert allocate(5, [0, 0]) == [0, 0]


def test_large_fixed_coupon_is_capped():
    assert discount_amount(3000, "fixed", 5000) == 3000
