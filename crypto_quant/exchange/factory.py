"""Shared exchange creation logic used by both CcxtConnector and config_manager."""

from typing import Optional

import ccxt

from exchange.base import MarketType
from utils.logger import logger


def create_exchange_instance(
    exchange_id: str,
    api_key: str = "",
    secret: str = "",
    password: str = "",
    rate_limit: int = 1000,
    options: Optional[dict] = None,
    sandbox: bool = False,
    market_type: MarketType = MarketType.SPOT,
) -> ccxt.Exchange:
    """Create and configure a CCXT exchange instance.

    This is the single source of truth for exchange instantiation.
    Both ``CcxtConnector`` and ``config_manager`` delegate to this function.
    """
    exchange_class = getattr(ccxt, exchange_id, None)
    if not exchange_class:
        raise ValueError(f"Exchange '{exchange_id}' not supported by ccxt")

    config: dict = {
        "apiKey": api_key,
        "secret": secret,
        "enableRateLimit": True,
        "rateLimit": rate_limit,
        "options": dict(options) if options else {},
    }

    # OKX requires an extra password field
    if exchange_id == "okx" and password:
        config["password"] = password

    # Sandbox mode
    if sandbox:
        config["options"]["sandboxMode"] = True

    exchange = exchange_class(config)

    # Set market type (spot vs swap/future)
    if market_type in (MarketType.FUTURE, MarketType.SWAP):
        exchange.options["defaultType"] = "swap"
    else:
        exchange.options["defaultType"] = "spot"

    return exchange
