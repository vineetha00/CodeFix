"""Sales tax."""
from .money import percent_of

RATES_BP = {"CA": 725, "NY": 400, "OR": 0, "TX": 625}


def tax_on_lines(lines: list[tuple[int, bool]], region: str) -> int:
    """lines are (amount_after_discount_in_cents, taxable). Each taxable line is taxed separately, then summed.
    Refund lines have negative amounts."""
    if region not in RATES_BP:
        raise ValueError(f"unknown region: {region}")
    rate = RATES_BP[region]
    # percent_of requires non-negative input; tax refunds symmetrically (round half away from zero).
    return sum(
        percent_of(amount, rate) if amount >= 0 else -percent_of(-amount, rate)
        for amount, taxable in lines
        if taxable
    )
