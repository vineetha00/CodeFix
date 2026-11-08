"""Inventory helpers."""


def paginate(items: list, page: int, per_page: int) -> list:
    """Return the items on a 1-indexed page."""
    if page < 1 or per_page < 1:
        raise ValueError("page and per_page must be >= 1")
    start = (page - 1) * per_page
    return items[start : start + per_page]


def total_pages(n_items: int, per_page: int) -> int:
    """Number of pages needed to show n_items, including a partial last page."""
    if per_page < 1:
        raise ValueError("per_page must be >= 1")
    return (n_items + per_page - 1) // per_page


def low_stock(stock: dict, threshold: int) -> list:
    """Names whose quantity is strictly below threshold, sorted alphabetically."""
    return sorted(name for name, qty in stock.items() if qty < threshold)
