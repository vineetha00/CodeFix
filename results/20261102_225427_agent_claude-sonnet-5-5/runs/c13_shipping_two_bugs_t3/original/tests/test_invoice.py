import pytest

from billing.invoice import build_invoice
from billing.models import Item


def test_an_invoice_needs_items():
    with pytest.raises(ValueError):
        build_invoice([], "OR", "local")


def test_strict_mode_rejects_zero_quantity():
    with pytest.raises(ValueError):
        build_invoice([Item("A", 100, 0)], "OR", "local")


def test_simple_invoice_without_discount():
    inv = build_invoice([Item("A", 1000, 2)], "OR", "local")
    assert (inv.items_total, inv.discount_cents, inv.tax_cents, inv.shipping_cents) == (2000, 0, 0, 500)
    assert inv.total == 2500


def test_parcel_weight_is_rounded_up():
    inv = build_invoice([Item("A", 100, 1, weight_g=250)], "OR", "domestic")
    assert inv.shipping_cents == 900 + 3 * 4


def test_free_shipping_threshold_uses_the_discounted_total():
    inv = build_invoice([Item("A", 6000, 2)], "OR", "local", "percent", 3000)
    assert inv.shipping_cents == 500
