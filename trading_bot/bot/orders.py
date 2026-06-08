"""Order placement: build payloads and submit MARKET / LIMIT orders.

This is the single path every order flows through (including each grid level), so
validation, payload construction, and logging stay consistent.
"""

from decimal import Decimal
from typing import Any

from .client import BinanceFuturesClient
from .types import OrderRequest, OrderType, Side
from .validators import validate_order


def place_market(
    client: BinanceFuturesClient, symbol: str, side: Side, quantity: Decimal
) -> dict[str, Any]:
    """Validate and place a MARKET order."""
    request = validate_order(client, symbol, side, OrderType.MARKET, quantity)
    return _submit(client, request)


def place_limit(
    client: BinanceFuturesClient,
    symbol: str,
    side: Side,
    quantity: Decimal,
    price: Decimal,
) -> dict[str, Any]:
    """Validate and place a LIMIT order (GTC)."""
    request = validate_order(client, symbol, side, OrderType.LIMIT, quantity, price)
    return _submit(client, request)


def _submit(client: BinanceFuturesClient, request: OrderRequest) -> dict[str, Any]:
    response = client.new_order(**_build_payload(request))
    return _result(request, response)


def _build_payload(request: OrderRequest) -> dict[str, str]:
    payload = {
        "symbol": request.symbol,
        "side": request.side.value,
        "type": request.type.value,
        "quantity": _format(request.quantity),
    }
    if request.type is OrderType.LIMIT and request.price is not None:
        payload["price"] = _format(request.price)
        payload["timeInForce"] = "GTC"
    return payload


def _result(request: OrderRequest, response: dict[str, Any]) -> dict[str, Any]:
    """Project the response down to the fields the CLI prints. NEW counts as success."""
    return {
        "request": request,
        "orderId": response.get("orderId"),
        "status": response.get("status"),
        "executedQty": response.get("executedQty"),
        "avgPrice": response.get("avgPrice"),
        "raw": response,
    }


def _format(value: Decimal) -> str:
    """Decimal -> plain string (no scientific notation) for the API payload."""
    return format(value, "f")
