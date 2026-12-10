import pytest

from billing.tax import tax_on_lines


def test_unknown_region():
    with pytest.raises(ValueError):
        tax_on_lines([(100, True)], "ZZ")


def test_oregon_has_no_sales_tax():
    assert tax_on_lines([(10000, True)], "OR") == 0


def test_only_taxable_lines_are_taxed():
    assert tax_on_lines([(10000, True), (5000, False)], "CA") == 725
