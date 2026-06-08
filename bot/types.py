"""Domain types: enums and immutable value objects.

All market math uses ``Decimal`` (never ``float``) so that quantities and prices
stay exact multiples of the exchange's step/tick sizes.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum


class Side(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class OrderType(str, Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"


@dataclass(frozen=True)
class SymbolFilters:
    """The exchange filter rules for a single symbol, parsed from exchangeInfo."""

    symbol: str
    status: str
    step_size: Decimal
    min_qty: Decimal
    max_qty: Decimal
    tick_size: Decimal
    min_price: Decimal
    max_price: Decimal
    min_notional: Decimal


@dataclass(frozen=True)
class OrderRequest:
    """A validated, exchange-precision order ready to send."""

    symbol: str
    side: Side
    type: OrderType
    quantity: Decimal
    price: Decimal | None = None


@dataclass(frozen=True)
class GridLevel:
    """One rung of a grid ladder."""

    price: Decimal
    quantity: Decimal
    side: Side
