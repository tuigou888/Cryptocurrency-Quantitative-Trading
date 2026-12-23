"""Background controller for starting/stopping automated trading from the UI.

Only saved sandbox/demo exchange configs are allowed to run automated trading
through this controller; real-money configs are rejected.
"""

import re
import threading
import time
from datetime import datetime
from typing import Any, Dict, Optional

from core.engine import TradingEngine
from data.storage import DataStorage
from exchange.config_manager import get_exchange_config
from config.constants import TradingConstants
from strategy.grid import GridStrategy  # noqa: F401 - triggers registration
from strategy.ma_cross import MACrossStrategy  # noqa: F401
from strategy.macd import MACDStrategy  # noqa: F401
from strategy.params import StrategyParamError, validate_strategy_params
from strategy.registry import StrategyRegistry
from strategy.rsi import RSIStrategy  # noqa: F401
from utils.logger import logger

ALLOWED_TIMEFRAMES = {"1m", "3m", "5m", "15m", "30m", "1h", "2h", "4h", "6h", "12h", "1d", "1w"}
MAX_RECENT_TRADES = 20
SYMBOL_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9._-]{0,19}/[A-Z0-9][A-Z0-9._-]{0,19}(:[A-Z0-9]{2,10})?$")


class TradingControlError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


_MARKET_CACHE: Dict[str, tuple[float, set]] = {}
_MARKET_CACHE_TTL = 600.0


def _verify_symbol_exists(cfg: dict, symbol: str) -> None:
    """Validate that ``symbol`` exists for the configured exchange/market.

    Uses the public (credential-free) exchange connector and caches the market
    list per exchange so repeated starts do not hammer the exchange API. If
    the market list cannot be fetched (offline, proxy down), validation is
    skipped rather than blocking a legitimate start.
    """
    from exchange.ccxt_connector import ExchangeFactory
    from exchange.config_manager import market_type_from_config
    from exchange.factory import normalize_symbol

    exchange_id = (
        cfg.get("exchange_id")
        or cfg.get("id")
        or TradingConstants.DEFAULT_EXCHANGE
    )
    market_type = market_type_from_config(cfg)
    normalized = normalize_symbol(symbol, market_type)

    now = time.time()
    cached = _MARKET_CACHE.get(exchange_id)
    if cached and now - cached[0] < _MARKET_CACHE_TTL:
        markets = cached[1]
    else:
        try:
            connector = ExchangeFactory.create_public(exchange_id, market_type)
            # Public connectors are shared; shorten the timeout only for this
            # probe and restore it so other requests keep their normal budget.
            original_timeout = connector.exchange.timeout
            connector.exchange.timeout = 3000
            try:
                markets = set(connector.exchange.load_markets().keys())
            finally:
                connector.exchange.timeout = original_timeout
            _MARKET_CACHE[exchange_id] = (now, markets)
        except Exception as e:
            logger.warning(f"Symbol pre-check skipped for {exchange_id}: {e}")
            return

    if normalized not in markets and symbol not in markets:
        raise TradingControlError(
            f"交易对 '{symbol}' 在 {exchange_id} 上不存在或不支持该市场类型", 400
        )


class TradingController:
    """Owns at most one background TradingEngine instance."""

    def __init__(self):
        self._lock = threading.RLock()
        self._engine: Optional[TradingEngine] = None
        self._thread: Optional[threading.Thread] = None
        self._config: Optional[dict] = None
        self._strategy_id: Optional[str] = None
        self._started_at: Optional[str] = None
        self._last_error: Optional[str] = None
        self._storage: Optional[DataStorage] = None

    def start(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        config_id = str(payload.get("config_id") or "").strip()
        if not config_id:
            raise TradingControlError("缺少配置 ID", 400)

        cfg = get_exchange_config(config_id)
        if not cfg:
            raise TradingControlError(f"配置 '{config_id}' 不存在", 404)
        if cfg.get("sandbox") is not True:
            raise TradingControlError("自动交易仅允许使用沙盒/模拟盘配置", 403)

        strategy_id = str(payload.get("strategy") or "ma_cross").strip()
        if strategy_id not in StrategyRegistry.list_ids():
            raise TradingControlError(f"未知策略: {strategy_id}", 400)

        symbol = str(payload.get("symbol") or "BTC/USDT").strip().upper()
        if not symbol:
            raise TradingControlError("请填写交易对", 400)
        if not SYMBOL_PATTERN.match(symbol):
            raise TradingControlError(
                "交易对格式无效，请使用类似 BTC/USDT 或 BTC/USDT:USDT 的格式", 400
            )

        timeframe = str(payload.get("timeframe") or "5m").strip()
        if timeframe not in ALLOWED_TIMEFRAMES:
            raise TradingControlError(f"不支持的 K 线周期: {timeframe}", 400)

        raw_params = payload.get("params") or {}
        if not isinstance(raw_params, dict):
            raise TradingControlError("策略参数必须是 JSON 对象", 400)
        params: Dict[str, Any] = {}
        for key, value in raw_params.items():
            if not isinstance(key, str):
                continue
            if isinstance(value, bool):
                params[key] = value
            elif isinstance(value, (int, float)):
                params[key] = value
            elif isinstance(value, str):
                # Numeric fields may arrive as strings from form inputs.
                try:
                    number = float(value)
                    params[key] = int(number) if number.is_integer() and "." not in value else number
                except ValueError:
                    params[key] = value
            elif value is not None:
                params[key] = value

        try:
            params = validate_strategy_params(strategy_id, params)
        except StrategyParamError as e:
            raise TradingControlError(str(e), 400)

        # Verify the symbol exists on the exchange before starting the engine;
        # otherwise the engine silently runs and fails on every tick.
        _verify_symbol_exists(cfg, symbol)

        dry_run = payload.get("dry_run", False)
        if not isinstance(dry_run, bool):
            raise TradingControlError("dry_run 必须是布尔值", 400)

        strategy_cls = StrategyRegistry.get(strategy_id)
        try:
            strategy = strategy_cls(**params)
        except Exception as e:
            raise TradingControlError(f"策略参数无效: {e}", 400)

        with self._lock:
            if self._engine is not None and self._engine._running:
                raise TradingControlError("已有自动交易正在运行，请先停止", 409)

            engine = TradingEngine(
                exchange_id=cfg.get("exchange_id") or config_id,
                strategy=strategy,
                symbol=symbol,
                timeframe=timeframe,
                dry_run=dry_run,
                config_id=config_id,
            )
            error_box: Dict[str, str] = {}

            def run_engine():
                try:
                    engine.start(run_immediately=True)
                except Exception as e:  # pragma: no cover - defensive logging
                    logger.exception("Background trading engine crashed")
                    error_box["error"] = str(e)
                    with self._lock:
                        self._last_error = str(e)

            thread = threading.Thread(
                target=run_engine,
                name=f"trading-{config_id}",
                daemon=True,
            )
            self._thread = thread
            self._engine = engine
            self._config = cfg
            self._strategy_id = strategy_id
            self._started_at = datetime.now().isoformat()
            self._last_error = None
            thread.start()

            deadline = time.time() + 10
            while time.time() < deadline:
                if error_box.get("error"):
                    self._reset_locked()
                    raise TradingControlError(f"引擎启动失败: {error_box['error']}", 500)
                if engine._running:
                    break
                if not thread.is_alive():
                    break
                time.sleep(0.05)
            else:
                try:
                    engine.stop()
                except Exception:
                    pass
                self._reset_locked()
                raise TradingControlError("引擎启动超时", 500)

            if error_box.get("error"):
                self._reset_locked()
                raise TradingControlError(f"引擎启动失败: {error_box['error']}", 500)

            return self._status_locked()

    def stop(self) -> Dict[str, Any]:
        with self._lock:
            engine = self._engine
            thread = self._thread
        if engine is None:
            raise TradingControlError("当前没有运行中的自动交易", 409)

        try:
            engine.stop()
        except Exception as e:
            logger.warning(f"Error stopping trading engine: {e}")

        if thread is not None and thread.is_alive():
            thread.join(timeout=15)

        with self._lock:
            self._reset_locked()
            self._started_at = None
            self._last_error = None
            return self._status_locked()

    def status(self) -> Dict[str, Any]:
        with self._lock:
            return self._status_locked()

    def history(self, limit: int = 50, offset: int = 0) -> Dict[str, Any]:
        """Return live exchange fills for the active account.

        Real accounts (sandbox/live) read fills straight from the exchange so
        the UI never shows locally simulated rows. Persisted storage remains a
        fallback when no account config exists or the exchange is unreachable.
        """
        from exchange.config_manager import list_exchange_configs
        from portfolio.account_service import fetch_account_snapshot

        cfg = self._config
        if not cfg:
            configs = list_exchange_configs()
            for candidate in configs:
                if candidate.get("sandbox") is True and candidate.get("exchange_id") == "okx":
                    cfg = candidate
                    break
            if cfg is None and configs:
                cfg = configs[0]

        engine = self._engine
        is_dry_run = bool(engine is not None and getattr(engine, "dry_run", False))
        if cfg and not is_dry_run:
            try:
                snapshot = fetch_account_snapshot(cfg)
                trades = snapshot.get("trades", [])
                limit = max(1, min(int(limit), 500))
                offset = max(0, int(offset))
                return {
                    "trades": trades[offset:offset + limit],
                    "total": len(trades),
                }
            except Exception as e:
                logger.warning(f"Failed to load exchange trade history: {e}")

        with self._lock:
            if self._storage is None:
                self._storage = DataStorage()
            storage = self._storage
        try:
            return storage.get_trade_history(limit=limit, offset=offset)
        except Exception as e:
            logger.error(f"Failed to load trade history: {e}")
            return {"trades": [], "total": 0}

    def _reset_locked(self) -> None:
        self._engine = None
        self._thread = None
        self._config = None
        self._strategy_id = None

    def _status_locked(self) -> Dict[str, Any]:
        engine = self._engine
        if engine is None:
            return {
                "running": False,
                "dry_run": None,
                "sandbox": None,
                "config_id": None,
                "config_name": None,
                "exchange": None,
                "symbol": None,
                "timeframe": None,
                "strategy_id": None,
                "strategy": None,
                "risk": None,
                "account": None,
                "position": {
                    "side": None,
                    "size": 0.0,
                    "entry_price": 0.0,
                    "mark_price": 0.0,
                    "unrealized_pnl": 0.0,
                    "position_value": 0.0,
                    "order_id": None,
                    "opened_at": None,
                },
                "last_price": None,
                "last_signal": None,
                "last_tick_at": None,
                "open_orders": 0,
                "trade_history_count": 0,
                "trades": [],
                "started_at": None,
                "error": self._last_error,
            }

        status = engine.get_status()
        history = list(engine.order_manager.get_trade_history())[-MAX_RECENT_TRADES:]
        trades = [
            {
                "id": trade.order.id,
                "time": trade.timestamp.isoformat(),
                "side": trade.order.side.value,
                "symbol": trade.order.symbol,
                "price": float(trade.order.price),
                "amount": float(getattr(trade, "base_amount", 0) or 0) or float(trade.order.amount),
                "contracts": (
                    float(trade.contracts)
                    if getattr(trade, "contracts", None) is not None
                    else None
                ),
                "cost": float(trade.order.cost or 0),
                "fee": float(getattr(trade, "fee", 0) or getattr(trade.order, "fee", 0) or 0),
                "status": (
                    "simulated"
                    if engine.dry_run and trade.order.status.value == "filled"
                    else trade.order.status.value
                ),
                "reason": trade.signal.reason,
                "mode": "dry_run" if engine.dry_run else ("sandbox" if getattr(engine, "sandbox", False) else "live"),
            }
            for trade in reversed(history)
        ]
        cfg = self._config or {}
        return {
            **status,
            "config_id": engine.config_id,
            "config_name": cfg.get("name", engine.config_id),
            "strategy_id": self._strategy_id,
            "trades": trades,
            "started_at": self._started_at,
            "error": self._last_error or status.get("error"),
        }


controller = TradingController()
