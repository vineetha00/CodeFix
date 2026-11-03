from billing.shipping import shipping_cents


def test_free_shipping_starts_at_75_dollars():
    assert shipping_cents(0, 'domestic', 7500) == 0
    assert shipping_cents(0, 'domestic', 7499) == 900
    assert shipping_cents(0, 'local', 7500) == 0


def test_international_is_never_free():
    assert shipping_cents(0, 'intl', 50000) == 2500
