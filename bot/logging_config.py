"""Logging setup: one rotating file handler plus a quiet console handler.

Design intent — *useful, not noisy*:
- The file (``logs/trading_bot.log``) captures one INFO request line and one INFO
  response line per order, and ERROR lines on failure.
- The console stays at WARNING so the user sees clean ``print`` summaries from the
  CLI, with warnings/errors surfacing inline.
- Raw payloads are logged only at DEBUG, which is off unless ``--debug`` is passed.
- Credentials are never passed to the logger.
"""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOGGER_NAME = "trading_bot"
_LOG_FORMAT = "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s"


def configure_logging(log_dir: str = "logs", *, debug: bool = False) -> logging.Logger:
    """Configure and return the application logger. Idempotent per process."""
    path = Path(log_dir)
    path.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.DEBUG if debug else logging.INFO)
    logger.handlers.clear()  # avoid duplicate handlers if called twice
    logger.propagate = False

    formatter = logging.Formatter(_LOG_FORMAT)

    file_handler = RotatingFileHandler(
        path / "trading_bot.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    file_handler.setLevel(logging.DEBUG if debug else logging.INFO)
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.DEBUG if debug else logging.WARNING)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    return logger


def get_logger() -> logging.Logger:
    return logging.getLogger(LOGGER_NAME)
