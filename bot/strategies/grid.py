"""Grid strategy (bonus).

Lays a ladder of resting LIMIT orders across a price range: BUY rungs below the
current mark price, SELL rungs above it. Every rung is rounded to filter precision
and checked for minimum notional *before* anything is placed — a partially-viable
ladder is rejected outright rather than partially filled.
"""

from collections.abc import Iterator
from decimal import Decimal
from typing import Any

from ..client import BinanceFuturesClient
from ..errors import InvalidInputError
from ..orders import place_limit
from ..types import GridLevel, Side, SymbolFilters
from ..validators import get_symbol_filters, round_to_step


def build_levels(
    lower: Decimal,
    upper: Decimal,
    grids: int,
    reference: Decimal,
    total_quantity: Decimal,
    filters: SymbolFilters,
) -> Iterator[GridLevel]:
    """Yield ``grids`` evenly-spaced rungs in ``[lower, upper]`` (lazy generator)."""
    if grids < 1:
        raise InvalidInputError("Grid count must be at least 1.")
    if lower >= upper:
        raise InvalidInputError(
            f"Grid lower bound ({lower}) must be below the upper bound ({upper})."
        )

    per_level_qty = round_to_step(total_quantity / grids, filters.step_size)
    spacing = (upper - lower) / (grids - 1) if grids > 1 else Decimal(0)
    for i in range(grids):
        raw_price = lower if grids == 1 else lower + spacing * i
        price = round_to_step(raw_price, filters.tick_size)
        side = Side.BUY if price < reference else Side.SELL
        yield GridLevel(price=price, quantity=per_level_qty, side=side)


def place_grid(
    client: BinanceFuturesClient,
    symbol: str,
    lower: Decimal,
    upper: Decimal,
    grids: int,
    quantity: Decimal,
) -> list[dict[str, Any]]:
    """Place a viable grid ladder, returning one result dict per placed order."""
    symbol = symbol.upper()
    filters = get_symbol_filters(client, symbol)
    if filters.status != "TRADING":
        raise InvalidInputError(
            f"Symbol '{symbol}' is not tradable (status: {filters.status})."
        )

    reference = client.mark_price(symbol)
    levels = list(build_levels(lower, upper, grids, reference, quantity, filters))

    viable = [lvl for lvl in levels if _is_viable(lvl, filters)]
    if len(viable) != len(levels):
        per_level_qty = levels[0].quantity if levels else Decimal(0)
        raise InvalidInputError(
            f"Only {len(viable)} of {len(levels)} grid levels are viable: per-level "
            f"quantity {per_level_qty} must clear min qty {filters.min_qty} and the "
            f"min notional {filters.min_notional}. Reduce --grids or raise --quantity. "
            "No orders were placed."
        )

    return [
        place_limit(client, symbol, lvl.side, lvl.quantity, lvl.price)
        for lvl in sorted(levels, key=lambda lvl: lvl.price)
    ]


def _is_viable(level: GridLevel, filters: SymbolFilters) -> bool:
    if level.quantity < filters.min_qty:
        return False
    return level.quantity * level.price >= filters.min_notional
