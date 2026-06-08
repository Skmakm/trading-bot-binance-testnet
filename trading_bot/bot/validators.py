"""Filter-aware validation.

Validates and rounds order inputs against the symbol's exchange filters
(``LOT_SIZE``, ``PRICE_FILTER``, ``MIN_NOTIONAL``) using ``Decimal`` math, so a
request that would be rejected for precision or notional reasons fails fast here
with a friendly message rather than at the API.
"""

from __future__ import annotations

from decimal import Decimal

from .client import BinanceFuturesClient
from .errors import InvalidInputError
from .types import OrderRequest, OrderType, Side, SymbolFilters


def round_to_step(value: Decimal, step: Decimal) -> Decimal:
    """Floor ``value`` to the nearest valid multiple of ``step`` (exact Decimal)."""
    if step <= 0:
        return value
    rounded = (value // step) * step
    return rounded.quantize(step)  # align the exponent to the step for clean output


def get_symbol_filters(client: BinanceFuturesClient, symbol: str) -> SymbolFilters:
    """Extract the filter rules for ``symbol`` from cached exchangeInfo."""
    info = client.exchange_info()
    entry = next((s for s in info.get("symbols", []) if s["symbol"] == symbol), None)
    if entry is None:
        raise InvalidInputError(f"Unknown symbol '{symbol}' on Futures Testnet.")

    by_type = {f["filterType"]: f for f in entry.get("filters", [])}
    lot = by_type.get("LOT_SIZE", {})
    price = by_type.get("PRICE_FILTER", {})
    notional = by_type.get("MIN_NOTIONAL") or by_type.get("NOTIONAL") or {}

    return SymbolFilters(
        symbol=symbol,
        status=entry.get("status", "UNKNOWN"),
        step_size=Decimal(lot.get("stepSize", "0")),
        min_qty=Decimal(lot.get("minQty", "0")),
        max_qty=Decimal(lot.get("maxQty", "0")),
        tick_size=Decimal(price.get("tickSize", "0")),
        min_price=Decimal(price.get("minPrice", "0")),
        max_price=Decimal(price.get("maxPrice", "0")),
        min_notional=Decimal(notional.get("notional") or notional.get("minNotional") or "0"),
    )


def validate_order(
    client: BinanceFuturesClient,
    symbol: str,
    side: Side,
    order_type: OrderType,
    quantity: Decimal,
    price: Decimal | None = None,
) -> OrderRequest:
    """Validate + round an order, returning an exchange-precision OrderRequest."""
    symbol = symbol.upper()
    filters = get_symbol_filters(client, symbol)
    if filters.status != "TRADING":
        raise InvalidInputError(
            f"Symbol '{symbol}' is not tradable (status: {filters.status})."
        )

    qty = _validate_quantity(quantity, filters)

    validated_price: Decimal | None = None
    if order_type is OrderType.LIMIT:
        if price is None:
            raise InvalidInputError("LIMIT orders require a --price.")
        validated_price = _validate_price(price, filters)

    reference = validated_price if validated_price is not None else client.mark_price(symbol)
    _validate_notional(qty, reference, filters)

    return OrderRequest(
        symbol=symbol, side=side, type=order_type, quantity=qty, price=validated_price
    )


def _validate_quantity(quantity: Decimal, filters: SymbolFilters) -> Decimal:
    qty = round_to_step(quantity, filters.step_size)
    if qty < filters.min_qty:
        raise InvalidInputError(
            f"Quantity {quantity} rounds to {qty}, below the minimum "
            f"{filters.min_qty} for {filters.symbol}."
        )
    if filters.max_qty > 0 and qty > filters.max_qty:
        raise InvalidInputError(
            f"Quantity {qty} exceeds the maximum {filters.max_qty} for {filters.symbol}."
        )
    return qty


def _validate_price(price: Decimal, filters: SymbolFilters) -> Decimal:
    px = round_to_step(price, filters.tick_size)
    if filters.min_price > 0 and px < filters.min_price:
        raise InvalidInputError(
            f"Price {px} is below the minimum {filters.min_price} for {filters.symbol}."
        )
    if filters.max_price > 0 and px > filters.max_price:
        raise InvalidInputError(
            f"Price {px} is above the maximum {filters.max_price} for {filters.symbol}."
        )
    return px


def _validate_notional(quantity: Decimal, reference_price: Decimal, filters: SymbolFilters) -> None:
    notional = quantity * reference_price
    if filters.min_notional > 0 and notional < filters.min_notional:
        raise InvalidInputError(
            f"Notional {notional:.4f} (qty {quantity} x price {reference_price}) is below "
            f"the minimum {filters.min_notional} for {filters.symbol}. "
            "Increase quantity or price."
        )
