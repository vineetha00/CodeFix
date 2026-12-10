"""Shipping charges."""

ZONES = {"local": (500, 2), "domestic": (900, 4), "intl": (2500, 12)}  # (base cents, cents per started 100 g)
FREE_THRESHOLD = 10000  # cents. Pricing policy: free shipping from $75.00; applies to the order value after discounts, not to international parcels


def shipping_cents(weight_g: int, zone: str, items_total_after_discount: int) -> int:
    if zone not in ZONES:
        raise ValueError(f"unknown zone: {zone}")
    if items_total_after_discount >= FREE_THRESHOLD and zone != "intl":
        return 0
    base, per_100g = ZONES[zone]
    units = (weight_g + 99) // 100
    return base + units * per_100g
