"""Shopping cart totals. All money is Decimal and rounds half up to cents."""
from decimal import ROUND_HALF_UP, Decimal


def line_total(price: Decimal, qty: int) -> Decimal:
    return (price * qty).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def apply_discount(total: Decimal, percent: int) -> Decimal:
    """Apply a percent discount (0-100), rounded half up to cents."""
    if not 0 <= percent <= 100:
        raise ValueError("percent must be between 0 and 100")
    discounted = total * (Decimal(100 - percent) / Decimal(100))
    return discounted.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def cart_total(items, percent: int = 0) -> Decimal:
    """items is a list of (price, quantity) pairs."""
    subtotal = sum((line_total(p, q) for p, q in items), Decimal("0.00"))
    return apply_discount(subtotal, percent)
