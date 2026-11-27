import pytest

from billing.shipping import shipping_cents


def test_weightless_local_parcel():
    assert shipping_cents(0, "local", 1000) == 500


def test_unknown_zone():
    with pytest.raises(ValueError):
        shipping_cents(0, "mars", 1000)


def test_international_is_never_free():
    assert shipping_cents(0, "intl", 50000) == 2500
