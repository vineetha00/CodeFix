"""Data classes."""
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
