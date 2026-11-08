"""Builds an invoice from items."""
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
