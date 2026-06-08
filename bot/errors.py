"""Typed errors so the CLI never has to catch a raw Binance/library exception."""


class TradingBotError(Exception):
    """Base class for every error this application raises on purpose."""


class ConfigError(TradingBotError):
    """Missing or malformed configuration (e.g. absent API credentials)."""


class InvalidInputError(TradingBotError):
    """User input failed local validation; nothing was sent to the exchange."""


class OrderError(TradingBotError):
    """The exchange rejected the order (translated from a Binance API error)."""


class NetworkError(TradingBotError):
    """A connection or timeout failure reaching the testnet."""
