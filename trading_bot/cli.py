"""CLI entry point for the Binance Futures Testnet trading bot.

Parses input, dispatches to a handler, prints request/response summaries, and maps
outcomes to exit codes. It only ever catches our typed errors, so the user never
sees a raw stack trace.

Exit codes:
    0  success
    1  API / network failure
    2  invalid input or missing configuration
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from decimal import Decimal, InvalidOperation
from typing import Any

from bot.client import BinanceFuturesClient
from bot.errors import (
    ConfigError,
    InvalidInputError,
    NetworkError,
    OrderError,
    TradingBotError,
)
from bot.logging_config import configure_logging, get_logger
from bot.orders import place_limit, place_market
from bot.strategies.grid import place_grid
from bot.types import OrderType, Side

EXIT_OK = 0
EXIT_FAILURE = 1
EXIT_INVALID = 2


# --- argparse type coercers (raise -> argparse exits 2) ---------------------

def _positive_decimal(raw: str) -> Decimal:
    try:
        value = Decimal(raw)
    except InvalidOperation:
        raise argparse.ArgumentTypeError(f"'{raw}' is not a valid number")
    if not value.is_finite() or value <= 0:
        raise argparse.ArgumentTypeError(f"must be a positive finite number, got {raw}")
    return value


def _positive_int(raw: str) -> int:
    try:
        value = int(raw)
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{raw}' is not a valid integer")
    if value < 1:
        raise argparse.ArgumentTypeError(f"must be >= 1, got {raw}")
    return value


def _side(raw: str) -> Side:
    try:
        return Side(raw.upper())
    except ValueError:
        raise argparse.ArgumentTypeError("side must be BUY or SELL")


def _order_type(raw: str) -> OrderType:
    try:
        return OrderType(raw.upper())
    except ValueError:
        raise argparse.ArgumentTypeError("type must be MARKET or LIMIT")


# --- handlers ---------------------------------------------------------------

def _run_market(client: BinanceFuturesClient, args: argparse.Namespace) -> None:
    _print_request("MARKET", args.symbol, args.side, args.quantity)
    _print_result(place_market(client, args.symbol, args.side, args.quantity))


def _run_limit(client: BinanceFuturesClient, args: argparse.Namespace) -> None:
    _print_request("LIMIT", args.symbol, args.side, args.quantity, args.price)
    _print_result(place_limit(client, args.symbol, args.side, args.quantity, args.price))


def _run_grid(client: BinanceFuturesClient, args: argparse.Namespace) -> None:
    print("\n=== GRID REQUEST ===")
    print(f"  symbol   : {args.symbol.upper()}")
    print(f"  range    : {args.lower} .. {args.upper}")
    print(f"  grids    : {args.grids}")
    print(f"  quantity : {args.quantity} (total)")
    results = place_grid(
        client, args.symbol, args.lower, args.upper, args.grids, args.quantity
    )
    print(f"\n  placed {len(results)} level order(s):")
    for r in results:
        req = r["request"]
        print(
            f"    {req.side:<4} {req.quantity} @ {req.price}  "
            f"-> orderId={r['orderId']} status={r['status']}"
        )
    print("\n[OK] SUCCESS: grid placed")


def _run_order(client: BinanceFuturesClient, args: argparse.Namespace) -> None:
    """Flat interface: order type chosen via --type (spec-style input set)."""
    if args.type is OrderType.LIMIT and args.price is None:
        raise InvalidInputError("LIMIT orders require --price.")
    if args.type is OrderType.MARKET and args.price is not None:
        raise InvalidInputError("MARKET orders do not accept --price.")
    _print_request(args.type.value, args.symbol, args.side, args.quantity, args.price)
    if args.type is OrderType.MARKET:
        result = place_market(client, args.symbol, args.side, args.quantity)
    else:
        result = place_limit(client, args.symbol, args.side, args.quantity, args.price)
    _print_result(result)


DISPATCH: dict[str, Callable[[BinanceFuturesClient, argparse.Namespace], None]] = {
    "market": _run_market,
    "limit": _run_limit,
    "grid": _run_grid,
    "order": _run_order,
}


# --- output helpers ---------------------------------------------------------

def _print_request(
    order_type: str,
    symbol: str,
    side: Side,
    quantity: Decimal,
    price: Decimal | None = None,
) -> None:
    print("\n=== ORDER REQUEST ===")
    print(f"  symbol   : {symbol.upper()}")
    print(f"  side     : {side}")
    print(f"  type     : {order_type}")
    print(f"  quantity : {quantity}")
    if price is not None:
        print(f"  price    : {price}")


def _print_result(result: dict[str, Any]) -> None:
    print("\n=== ORDER RESPONSE ===")
    print(f"  orderId     : {result['orderId']}")
    print(f"  status      : {result['status']}")
    print(f"  executedQty : {result['executedQty']}")
    if result.get("avgPrice") is not None:
        print(f"  avgPrice    : {result['avgPrice']}")
    print("\n[OK] SUCCESS: order placed")


# --- parser + main ----------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="trading-bot",
        description="Place orders on Binance Futures Testnet (USDT-M).",
    )
    parser.add_argument(
        "--debug", action="store_true", help="verbose DEBUG logging (raw payloads)"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    market = sub.add_parser("market", help="place a MARKET order")
    market.add_argument("symbol", help="e.g. BTCUSDT")
    market.add_argument("side", type=_side, help="BUY or SELL")
    market.add_argument("quantity", type=_positive_decimal)

    limit = sub.add_parser("limit", help="place a LIMIT order")
    limit.add_argument("symbol", help="e.g. BTCUSDT")
    limit.add_argument("side", type=_side, help="BUY or SELL")
    limit.add_argument("quantity", type=_positive_decimal)
    limit.add_argument("--price", type=_positive_decimal, required=True)

    grid = sub.add_parser("grid", help="place a ladder of LIMIT orders")
    grid.add_argument("symbol", help="e.g. BTCUSDT")
    grid.add_argument("--lower", type=_positive_decimal, required=True)
    grid.add_argument("--upper", type=_positive_decimal, required=True)
    grid.add_argument("--grids", type=_positive_int, required=True)
    grid.add_argument("--quantity", type=_positive_decimal, required=True, help="total quantity")

    # Flat alternative to the market/limit subcommands: order type as a --type flag,
    # mirroring the spec's input list (symbol, side, type, quantity, price).
    order = sub.add_parser("order", help="place an order with --type MARKET|LIMIT")
    order.add_argument("--symbol", required=True, help="e.g. BTCUSDT")
    order.add_argument("--side", type=_side, required=True, help="BUY or SELL")
    order.add_argument("--type", type=_order_type, required=True, help="MARKET or LIMIT")
    order.add_argument("--quantity", type=_positive_decimal, required=True)
    order.add_argument("--price", type=_positive_decimal, help="required for LIMIT")

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logger = configure_logging(debug=args.debug)
    try:
        client = BinanceFuturesClient()
        DISPATCH[args.command](client, args)
        return EXIT_OK
    except (InvalidInputError, ConfigError) as exc:
        print(f"\n[X] INVALID: {exc}", file=sys.stderr)
        logger.error("Invalid input/config: %s", exc)
        return EXIT_INVALID
    except (OrderError, NetworkError) as exc:
        print(f"\n[X] FAILED: {exc}", file=sys.stderr)
        logger.error("Order failed: %s", exc)
        return EXIT_FAILURE
    except TradingBotError as exc:
        print(f"\n[X] FAILED: {exc}", file=sys.stderr)
        logger.error("Unexpected bot error: %s", exc)
        return EXIT_FAILURE


if __name__ == "__main__":
    sys.exit(main())
