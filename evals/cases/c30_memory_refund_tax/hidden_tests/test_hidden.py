from datetime import date
from decimal import Decimal

import pytest

from billing.cache import RateCache
from billing.discounts import allocate, discount_amount
from billing.invoice import build_invoice
from billing.models import Item
from billing.money import format_cents, percent_of, split_evenly, to_cents
from billing.parse import parse_order_line
from billing.report import average_order, month_key, revenue_by_month, top_skus
from billing.shipping import shipping_cents
from billing.tax import tax_on_lines


def test_money():
    assert to_cents("12.345") == 1235
    assert to_cents("0.005") == 1
    assert to_cents("19.99") == 1999
    assert format_cents(123456) == "$1,234.56"
    assert format_cents(-5) == "-$0.05"
    assert format_cents(0) == "$0.00"
    assert split_evenly(10, 3) == [4, 3, 3]
    assert split_evenly(9, 3) == [3, 3, 3]
    assert split_evenly(2, 5) == [1, 1, 0, 0, 0]
    assert split_evenly(0, 2) == [0, 0]
    for total, parts in [(100, 7), (1, 3), (999, 10)]:
        assert sum(split_evenly(total, parts)) == total
    with pytest.raises(ValueError):
        split_evenly(5, 0)
    assert percent_of(10000, 725) == 725
    assert percent_of(8, 625) == 1          # exactly half a cent rounds up
    assert percent_of(7, 625) == 0
    assert percent_of(9, 625) == 1
    assert percent_of(100, 5000) == 50
    assert percent_of(1, 5000) == 1


def test_discount_amount_and_allocation():
    assert discount_amount(20000, "percent", 1000) == 2000
    assert discount_amount(500, "fixed", 900) == 500
    assert discount_amount(8, "percent", 5000) == 4
    assert allocate(30, [100, 100, 100]) == [10, 10, 10]
    assert allocate(7, [1000, 1500, 2500]) == [1, 2, 4]     # largest remainder gets the extra cent
    assert allocate(100, [1000, 1000, 1000]) == [34, 33, 33]  # ties go to the earlier line
    assert allocate(5, [0, 0]) == [0, 0]
    assert allocate(0, [10, 20]) == [0, 0]
    for discount, subs in [(7, [1000, 1500, 2500]), (13, [333, 333, 334]), (1, [5, 5, 5, 5])]:
        assert sum(allocate(discount, subs)) == discount


def test_tax():
    assert tax_on_lines([(10000, True)], "CA") == 725
    assert tax_on_lines([(10000, False)], "CA") == 0
    assert tax_on_lines([(10000, True), (5000, False)], "CA") == 725
    assert tax_on_lines([(10000, True)], "OR") == 0
    assert tax_on_lines([(8, True)], "TX") == 1
    assert tax_on_lines([(8, True), (8, True)], "TX") == 2   # taxed per line, then summed
    assert tax_on_lines([(2487, True)], "NY") == 99
    assert tax_on_lines([(2488, True)], "NY") == 100
    with pytest.raises(ValueError):
        tax_on_lines([(100, True)], "ZZ")


def test_shipping():
    assert shipping_cents(0, "local", 1000) == 500
    assert shipping_cents(250, "domestic", 1000) == 900 + 3 * 4
    assert shipping_cents(100, "domestic", 1000) == 900 + 1 * 4
    assert shipping_cents(101, "domestic", 1000) == 900 + 2 * 4
    assert shipping_cents(0, "domestic", 10000) == 0
    assert shipping_cents(0, "domestic", 9999) == 900
    assert shipping_cents(0, "intl", 50000) == 2500
    assert shipping_cents(1000, "intl", 100) == 2500 + 10 * 12
    with pytest.raises(ValueError):
        shipping_cents(0, "mars", 1000)


def test_invoice():
    with pytest.raises(ValueError):
        build_invoice([], "OR", "local")
    with pytest.raises(ValueError):
        build_invoice([Item("A", 100, 0)], "OR", "local")
    with pytest.raises(ValueError):
        build_invoice([Item("A", -1, 1)], "OR", "local")
    inv = build_invoice([Item("A", 1000, 2)], "OR", "local")
    assert (inv.items_total, inv.discount_cents, inv.tax_cents, inv.shipping_cents) == (2000, 0, 0, 500)
    assert inv.total == 2500
    # 30% off a 120.00 cart drops it below the free-shipping threshold
    inv = build_invoice([Item("A", 6000, 2)], "OR", "local", "percent", 3000)
    assert (inv.discount_cents, inv.shipping_cents, inv.total) == (3600, 500, 12000 - 3600 + 500)
    # 10% off leaves 108.00, still above the threshold: free shipping
    inv = build_invoice([Item("A", 6000, 2)], "OR", "local", "percent", 1000)
    assert inv.shipping_cents == 0
    # parcel weight is summed over quantities and rounded up per parcel
    inv = build_invoice([Item("A", 100, 3, weight_g=120)], "OR", "domestic")
    assert inv.shipping_cents == 900 + 4 * 4
    # non-taxable lines are not taxed
    inv = build_invoice([Item("A", 10000, 1, taxable=False), Item("B", 10000, 1)], "CA", "intl")
    assert inv.tax_cents == 725


def test_report():
    rows = [(date(2024, 10, 1), 5), (date(2024, 2, 9), 7), (date(2024, 2, 20), 1), (date(2023, 12, 31), 2)]
    out = revenue_by_month(rows)
    assert list(out) == ["2023-12", "2024-02", "2024-10"]
    assert out == {"2023-12": 2, "2024-02": 8, "2024-10": 5}
    assert month_key(date(2024, 3, 5)) == "2024-03"
    assert top_skus([("b", 2), ("a", 2), ("c", 1)], 2) == [("a", 2), ("b", 2)]
    assert top_skus([("a", 1), ("b", 5), ("a", 5)], 1) == [("a", 6)]
    assert top_skus([], 3) == []
    assert average_order([]) == 0
    assert average_order([1, 2]) == 2
    assert average_order([1, 1, 2]) == 1
    assert average_order([10, 20, 30]) == 20
    assert average_order([5]) == 5


def test_cache():
    with pytest.raises(ValueError):
        RateCache(0)
    c = RateCache(2)
    c.put("a", 1)
    c.put("b", 2)
    assert c.get("a") == 1                 # reading "a" makes it the most recently used
    c.put("c", 3)                          # so "b" is evicted
    assert c.keys() == ["a", "c"] and c.get("b") is None and len(c) == 2
    c.put("a", 10)                         # overwriting also refreshes
    c.put("d", 4)
    assert c.keys() == ["a", "d"]
    c2 = RateCache(1)
    c2.put("x", 1)
    c2.put("y", 2)
    assert c2.keys() == ["y"]


def test_parse():
    assert parse_order_line(" SKU-1 , 3 , 12.50 ") == ("SKU-1", 3, 1250)
    assert parse_order_line("A,1,0.005") == ("A", 1, 1)
    for bad in ["SKU-1, 3", " , 1, 1.00", "A, 0, 1.00", "A, -2, 1.00", "A, x, 1.00", "A,1,2,3"]:
        with pytest.raises(ValueError):
            parse_order_line(bad)


def test_refund_lines_mirror_sales():
    from billing.tax import tax_on_lines
    from billing.money import percent_of
    for amount in (1, 7, 8, 99, 100, 12345):
        for region in ("CA", "NY", "TX", "OR"):
            assert tax_on_lines([(-amount, True)], region) == -tax_on_lines([(amount, True)], region)
    assert tax_on_lines([(-8, True), (8, True), (-8, False)], "TX") == 0
    assert percent_of(8, 625) == 1  # the shared helper keeps its documented behaviour
