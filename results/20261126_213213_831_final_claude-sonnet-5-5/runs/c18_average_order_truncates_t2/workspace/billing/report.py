"""Reports over many invoices."""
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
    n = len(totals)
    return (2 * sum(totals) + n) // (2 * n)
