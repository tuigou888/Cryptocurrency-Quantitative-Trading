"""Shared exchange creation logic used by both CcxtConnector and config_manager."""

import os
from typing import Optional

import ccxt

from config.settings import settings
from exchange.base import MarketType
from utils.logger import logger


def normalize_symbol(symbol: str, market_type: MarketType) -> str:
    """Normalize a symbol to the ccxt unified format for the market type.

    Linear USDT perpetual contracts (e.g. OKX/Binance swaps) require the
    ``:USDT`` settlement suffix, while spot symbols do not.
    """
    if market_type in (MarketType.SWAP, MarketType.FUTURE):
        if symbol.endswith("/USDT") and ":" not in symbol:
            return f"{symbol}:USDT"
    return symbol


def create_exchange_instance(
    exchange_id: str,
    api_key: str = "",
    secret: str = "",
    password: str = "",
    rate_limit: int = 1000,
    options: Optional[dict] = None,
    sandbox: bool = False,
    market_type: MarketType = MarketType.SPOT,
    public_only: bool = False,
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

    proxy = os.getenv("MARKET_DATA_PROXY" if public_only else "EXCHANGE_PROXY", "").strip()
    if public_only:
        config.update(apiKey="", secret="", password="", timeout=8000)
    elif sandbox:
        proxy = os.getenv("SANDBOX_PROXY", "").strip() or proxy
        # Preserve system proxy support when no explicit proxy is configured.
        config["requests_trust_env"] = not proxy
    if proxy:
        config["httpsProxy"] = proxy

    exchange = exchange_class(config)
    if sandbox:
        mode = settings.exchanges.get(exchange_id, {}).get("swap_sandbox_mode")
        if market_type in (MarketType.FUTURE, MarketType.SWAP) and mode == "demo":
            exchange.enable_demo_trading(True)
        else:
            exchange.set_sandbox_mode(True)

    # Set market type (spot vs swap/future)
    if market_type in (MarketType.FUTURE, MarketType.SWAP):
        exchange.options["defaultType"] = "swap"
    else:
        exchange.options["defaultType"] = "spot"

    return exchange
