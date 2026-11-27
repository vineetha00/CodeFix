from datetime import date

from billing.report import average_order, revenue_by_month, top_skus


def test_revenue_in_a_single_month():
    rows = [(date(2024, 11, 3), 100), (date(2024, 11, 20), 200)]
    assert revenue_by_month(rows) == {"2024-11": 300}


def test_top_sku_with_a_clear_winner():
    assert top_skus([("a", 1), ("b", 5)], 1) == [("b", 5)]


def test_average_of_no_orders():
    assert average_order([]) == 0


def test_months_come_out_in_calendar_order():
    rows = [(date(2024, 10, 1), 5), (date(2024, 2, 9), 7)]
    assert list(revenue_by_month(rows)) == ["2024-02", "2024-10"]
