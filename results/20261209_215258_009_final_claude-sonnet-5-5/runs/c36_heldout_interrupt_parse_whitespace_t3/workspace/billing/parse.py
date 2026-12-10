"""Parsing of order-import lines."""
from .money import to_cents


def parse_order_line(line: str) -> tuple[str, int, int]:
    """'SKU-1, 3, 12.50' -> ('SKU-1', 3, 1250). Fields are comma separated; surrounding whitespace is ignored."""
    parts = line.split(",")
    if len(parts) != 3:
        raise ValueError(f"expected 3 fields, got {len(parts)}")
    sku, qty, price = parts
    sku = sku.strip()
    if not sku:
        raise ValueError("missing sku")
    quantity = int(qty)
    if quantity < 1:
        raise ValueError("qty must be >= 1")
    return sku, quantity, to_cents(price)
