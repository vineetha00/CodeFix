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


def test_coupon_is_spread_so_the_taxable_line_gets_the_right_share():
    items = [Item("A", 1000, 1, taxable=False), Item("B", 1500, 1, taxable=False), Item("C", 2500, 1)]
    inv = build_invoice(items, "CA", "local", "fixed", 21)
    assert inv.tax_cents == 180
