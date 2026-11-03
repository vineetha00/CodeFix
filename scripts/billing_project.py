"""The correct source, visible base tests and hidden tests of the multi-file `billing` project.

Used by build_hard_cases.py. Every hard case is a copy of this project with one seeded bug (or two).
Base tests are written so they PASS under every seeded bug; only a case's repro test fails.
"""

SOURCE = {
    "billing/__init__.py": '"""Small invoicing library. All money is integer cents."""\n',
    "billing/config.py": '''"""Runtime switches."""
STRICT_MODE = True  # reject malformed input instead of guessing
MAX_ITEMS = 500
''',
    "billing/money.py": '''"""Integer-cent money helpers."""
from decimal import ROUND_HALF_UP, Decimal


def to_cents(amount: str) -> int:
    """Parse a decimal string like '12.345' into cents, rounding half up."""
    return int((Decimal(amount) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def format_cents(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return f"{sign}${cents // 100:,}.{cents % 100:02d}"


def split_evenly(total: int, parts: int) -> list[int]:
    """Split total cents into `parts` shares that sum to total; earlier shares get the extra cents."""
    if parts < 1:
        raise ValueError("parts must be >= 1")
    base, extra = divmod(total, parts)
    return [base + (1 if i < extra else 0) for i in range(parts)]


def percent_of(cents: int, basis_points: int) -> int:
    """cents * basis_points / 10000, rounded half up (cents must be >= 0)."""
    return (cents * basis_points * 2 + 10000) // 20000
''',
    "billing/models.py": '''"""Data classes."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Item:
    sku: str
    unit_cents: int
    qty: int
    weight_g: int = 0
    taxable: bool = True

    @property
    def subtotal(self) -> int:
        return self.unit_cents * self.qty


@dataclass(frozen=True)
class Invoice:
    items_total: int
    discount_cents: int
    tax_cents: int
    shipping_cents: int

    @property
    def total(self) -> int:
        return self.items_total - self.discount_cents + self.tax_cents + self.shipping_cents
''',
    "billing/discounts.py": '''"""Discounts and how they are spread across invoice lines."""
from .money import percent_of


def discount_amount(items_total: int, kind: str, value: int) -> int:
    """kind is 'percent' (value in basis points) or 'fixed' (value in cents). Never more than items_total."""
    if kind == "percent":
        amount = percent_of(items_total, value)
    elif kind == "fixed":
        amount = value
    else:
        raise ValueError(f"unknown discount kind: {kind}")
    return min(amount, items_total)


def allocate(discount: int, subtotals: list[int]) -> list[int]:
    """Spread a discount over lines in proportion to their subtotals.

    Uses the largest-remainder method, so the shares always sum exactly to `discount` and the lines with the
    largest fractional remainders receive the leftover cents (ties go to the earlier line).
    """
    total = sum(subtotals)
    if total == 0:
        return [0 for _ in subtotals]
    raw = [discount * s for s in subtotals]
    shares = [r // total for r in raw]
    leftover = discount - sum(shares)
    order = sorted(range(len(subtotals)), key=lambda i: (-(raw[i] % total), i))
    for i in order[:leftover]:
        shares[i] += 1
    return shares
''',
    "billing/tax.py": '''"""Sales tax."""
from .money import percent_of

RATES_BP = {"CA": 725, "NY": 400, "OR": 0, "TX": 625}


def tax_on_lines(lines: list[tuple[int, bool]], region: str) -> int:
    """lines are (amount_after_discount_in_cents, taxable). Each taxable line is taxed separately, then summed."""
    if region not in RATES_BP:
        raise ValueError(f"unknown region: {region}")
    rate = RATES_BP[region]
    return sum(percent_of(amount, rate) for amount, taxable in lines if taxable)
''',
    "billing/shipping.py": '''"""Shipping charges."""

ZONES = {"local": (500, 2), "domestic": (900, 4), "intl": (2500, 12)}  # (base cents, cents per started 100 g)
FREE_THRESHOLD = 10000  # cents; applies to the order value after discounts, not to international parcels


def shipping_cents(weight_g: int, zone: str, items_total_after_discount: int) -> int:
    if zone not in ZONES:
        raise ValueError(f"unknown zone: {zone}")
    if items_total_after_discount >= FREE_THRESHOLD and zone != "intl":
        return 0
    base, per_100g = ZONES[zone]
    units = (weight_g + 99) // 100
    return base + units * per_100g
''',
    "billing/invoice.py": '''"""Builds an invoice from items."""
from .config import MAX_ITEMS, STRICT_MODE
from .discounts import allocate, discount_amount
from .models import Invoice, Item
from .shipping import shipping_cents
from .tax import tax_on_lines


def build_invoice(
    items: list[Item], region: str, zone: str, discount_kind: str = "percent", discount_value: int = 0
) -> Invoice:
    if not items:
        raise ValueError("an invoice needs at least one item")
    if len(items) > MAX_ITEMS:
        raise ValueError("too many items")
    if STRICT_MODE and any(it.qty < 1 or it.unit_cents < 0 for it in items):
        raise ValueError("items must have qty >= 1 and a non-negative price")
    subtotals = [it.subtotal for it in items]
    items_total = sum(subtotals)
    discount = discount_amount(items_total, discount_kind, discount_value)
    shares = allocate(discount, subtotals)
    after = [s - d for s, d in zip(subtotals, shares)]
    tax = tax_on_lines([(a, it.taxable) for a, it in zip(after, items)], region)
    weight = sum(it.weight_g * it.qty for it in items)
    ship = shipping_cents(weight, zone, items_total - discount)
    return Invoice(items_total=items_total, discount_cents=discount, tax_cents=tax, shipping_cents=ship)
''',
    "billing/report.py": '''"""Reports over many invoices."""
from collections import defaultdict
from datetime import date


def month_key(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def revenue_by_month(rows: list[tuple[date, int]]) -> dict[str, int]:
    """rows are (invoice_date, total_cents). Returns month -> revenue, ordered by month."""
    out: dict[str, int] = defaultdict(int)
    for d, cents in rows:
        out[month_key(d)] += cents
    return dict(sorted(out.items()))


def top_skus(sales: list[tuple[str, int]], n: int) -> list[tuple[str, int]]:
    """sales are (sku, qty). Returns the n best sellers; ties are ordered alphabetically by sku."""
    totals: dict[str, int] = defaultdict(int)
    for sku, qty in sales:
        totals[sku] += qty
    ranked = sorted(totals.items(), key=lambda kv: (-kv[1], kv[0]))
    return ranked[:n]


def average_order(totals: list[int]) -> int:
    """Mean order value in cents, rounded half up. 0 when there are no orders."""
    if not totals:
        return 0
    return (sum(totals) * 2 + len(totals)) // (2 * len(totals))
''',
    "billing/cache.py": '''"""A tiny least-recently-used cache."""


class RateCache:
    """Keeps at most `capacity` entries and evicts the least recently used one (reads count as use)."""

    def __init__(self, capacity: int):
        if capacity < 1:
            raise ValueError("capacity must be >= 1")
        self.capacity = capacity
        self._data: dict = {}  # dicts keep insertion order: oldest first

    def get(self, key, default=None):
        if key not in self._data:
            return default
        value = self._data.pop(key)
        self._data[key] = value  # re-insert so the key becomes the most recently used
        return value

    def put(self, key, value) -> None:
        if key in self._data:
            self._data.pop(key)
        elif len(self._data) >= self.capacity:
            del self._data[next(iter(self._data))]
        self._data[key] = value

    def keys(self) -> list:
        """Keys from least to most recently used."""
        return list(self._data)

    def __len__(self) -> int:
        return len(self._data)
''',
    "billing/parse.py": '''"""Parsing of order-import lines."""
from .money import to_cents


def parse_order_line(line: str) -> tuple[str, int, int]:
    """'SKU-1, 3, 12.50' -> ('SKU-1', 3, 1250). Fields are comma separated; surrounding whitespace is ignored."""
    parts = [p.strip() for p in line.split(",")]
    if len(parts) != 3:
        raise ValueError(f"expected 3 fields, got {len(parts)}")
    sku, qty, price = parts
    if not sku:
        raise ValueError("missing sku")
    quantity = int(qty)
    if quantity < 1:
        raise ValueError("qty must be >= 1")
    return sku, quantity, to_cents(price)
''',
}

# ---------------------------------------------------------------------------------------------------------
# Visible base tests. They must PASS under every seeded bug of every hard case.
BASE_TESTS = {
    "tests/test_money.py": '''import pytest

from billing.money import format_cents, percent_of, split_evenly, to_cents


def test_to_cents_rounds_half_up():
    assert to_cents("12.345") == 1235
    assert to_cents("0.10") == 10


def test_format_cents():
    assert format_cents(123456) == "$1,234.56"
    assert format_cents(-5) == "-$0.05"


def test_split_evenly_rejects_zero_parts():
    with pytest.raises(ValueError):
        split_evenly(5, 0)


def test_percent_of_simple():
    assert percent_of(10000, 725) == 725
''',
    "tests/test_discounts.py": '''import pytest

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
''',
    "tests/test_tax.py": '''import pytest

from billing.tax import tax_on_lines


def test_unknown_region():
    with pytest.raises(ValueError):
        tax_on_lines([(100, True)], "ZZ")


def test_oregon_has_no_sales_tax():
    assert tax_on_lines([(10000, True)], "OR") == 0
''',
    "tests/test_shipping.py": '''import pytest

from billing.shipping import shipping_cents


def test_weightless_local_parcel():
    assert shipping_cents(0, "local", 1000) == 500


def test_unknown_zone():
    with pytest.raises(ValueError):
        shipping_cents(0, "mars", 1000)


def test_international_is_never_free():
    assert shipping_cents(0, "intl", 50000) == 2500
''',
    "tests/test_invoice.py": '''import pytest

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
''',
    "tests/test_report.py": '''from datetime import date

from billing.report import average_order, revenue_by_month, top_skus


def test_revenue_in_a_single_month():
    rows = [(date(2024, 11, 3), 100), (date(2024, 11, 20), 200)]
    assert revenue_by_month(rows) == {"2024-11": 300}


def test_top_sku_with_a_clear_winner():
    assert top_skus([("a", 1), ("b", 5)], 1) == [("b", 5)]


def test_average_of_no_orders():
    assert average_order([]) == 0
''',
    "tests/test_cache.py": '''import pytest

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
''',
    "tests/test_parse.py": '''import pytest

from billing.parse import parse_order_line


def test_parse_a_line():
    assert parse_order_line(" SKU-1 , 3 , 12.50 ") == ("SKU-1", 3, 1250)


def test_wrong_number_of_fields():
    with pytest.raises(ValueError):
        parse_order_line("SKU-1, 3")


def test_missing_sku():
    with pytest.raises(ValueError):
        parse_order_line(" , 1, 1.00")
''',
}

# ---------------------------------------------------------------------------------------------------------
# Hidden tests: written from the documented behaviour, a superset of the base tests. Never shown to the agent.
HIDDEN_TESTS = '''from datetime import date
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
'''
