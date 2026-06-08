"""Binance Futures Testnet client wrapper.

Owns everything wire-level: constructing the ``python-binance`` client against the
testnet, fetching (and caching) exchange info, placing orders, and translating
library/network exceptions into our typed errors. Knows nothing about argparse.
"""

from __future__ import annotations

import os
from decimal import Decimal
from typing import Any

from binance.client import Client
from binance.exceptions import (
    BinanceAPIException,
    BinanceOrderException,
    BinanceRequestException,
)
from requests.exceptions import ConnectionError as RequestsConnectionError
from requests.exceptions import Timeout

from .errors import ConfigError, NetworkError, OrderError
from .logging_config import get_logger

_API_KEY_ENV = "BINANCE_TESTNET_API_KEY"
_API_SECRET_ENV = "BINANCE_TESTNET_API_SECRET"


class BinanceFuturesClient:
    """Thin wrapper around ``binance.client.Client`` pinned to the testnet."""

    def __init__(
        self,
        api_key: str | None = None,
        api_secret: str | None = None,
        *,
        testnet: bool = True,
    ) -> None:
        api_key = api_key or os.getenv(_API_KEY_ENV)
        api_secret = api_secret or os.getenv(_API_SECRET_ENV)
        if not api_key or not api_secret:
            raise ConfigError(
                "Missing Binance Testnet credentials. Set "
                f"{_API_KEY_ENV} and {_API_SECRET_ENV} (see .env.example)."
            )
        # testnet=True points the futures endpoints at testnet.binancefuture.com
        # and lets the library manage signing + timestamps (avoids -1021 drift).
        self._client = Client(api_key, api_secret, testnet=testnet)
        self._exchange_info: dict[str, Any] | None = None

    def exchange_info(self) -> dict[str, Any]:
        """Fetch futures exchangeInfo once per instance (cached without leaking self)."""
        if self._exchange_info is None:
            get_logger().debug("Fetching futures exchangeInfo")
            self._exchange_info = self._call(self._client.futures_exchange_info)
        return self._exchange_info

    def mark_price(self, symbol: str) -> Decimal:
        """Current mark price, used as the notional reference for market/grid orders."""
        data = self._call(self._client.futures_mark_price, symbol=symbol)
        return Decimal(str(data["markPrice"]))

    def new_order(self, **payload: Any) -> dict[str, Any]:
        """Place an order, logging one request line and one response line."""
        log = get_logger()
        log.info("ORDER REQUEST  | %s", _summarize_request(payload))
        try:
            response = self._client.futures_create_order(**payload)
        except (RequestsConnectionError, Timeout) as exc:
            log.error("ORDER FAILED   | %s | network: %s", payload.get("symbol"), exc)
            raise NetworkError(f"Network failure reaching testnet: {exc}") from exc
        except (BinanceAPIException, BinanceOrderException) as exc:
            message = _translate(exc)
            log.error("ORDER FAILED   | %s | %s", payload.get("symbol"), message)
            raise OrderError(message) from exc
        log.info("ORDER RESPONSE | %s", _summarize_response(response))
        log.debug("RAW RESPONSE   | %s", response)
        return response

    def _call(self, func: Any, **kwargs: Any) -> Any:
        """Invoke a library call, translating network/API failures to typed errors."""
        try:
            return func(**kwargs)
        except (RequestsConnectionError, Timeout) as exc:
            raise NetworkError(f"Network failure reaching testnet: {exc}") from exc
        except (BinanceAPIException, BinanceRequestException) as exc:
            raise OrderError(_translate(exc)) from exc


def _translate(exc: BinanceAPIException | BinanceOrderException) -> str:
    """Map a Binance error code to a plain-language message."""
    code = getattr(exc, "code", None)
    message = getattr(exc, "message", str(exc))
    _hints = {
        -1021: "Timestamp outside recvWindow (clock drift). Sync your system clock and retry.",
        -1111: "Price/quantity precision exceeds the symbol filter.",
        -2019: "Insufficient margin in your testnet futures wallet for this order's notional.",
        -4164: "Order notional is below the symbol minimum; increase quantity or price.",
    }
    hint = _hints.get(code)
    if hint is not None:
        return f"[{code}] {hint} (Binance: {message})"
    return f"Binance API error ({code}): {message}"


def _summarize_request(payload: dict[str, Any]) -> str:
    fields = ["symbol", "side", "type", "quantity", "price", "timeInForce"]
    return " ".join(f"{k}={payload[k]}" for k in fields if k in payload)


def _summarize_response(response: dict[str, Any]) -> str:
    fields = ["orderId", "status", "executedQty", "avgPrice"]
    return " ".join(f"{k}={response[k]}" for k in fields if k in response)
