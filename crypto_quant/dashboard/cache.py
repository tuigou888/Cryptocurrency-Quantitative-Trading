import hashlib
import json
import time
from typing import Any, Dict, Optional, Tuple

from backtest.engine import BacktestResult


class ResultCache:
    def __init__(self, ttl: int = 300, max_size: int = 1000):
        self._cache: Dict[str, tuple] = {}
        self._ttl = ttl
        self._max_size = max_size

    def get(self, key: str) -> Any:
        if key in self._cache:
            result, timestamp, ttl = self._cache[key]
            if time.time() - timestamp < ttl:
                return result
            del self._cache[key]
        return None

    def set(self, key: str, value: Any, ttl: Optional[float] = None):
        """Store a value; an optional per-entry ``ttl`` overrides the default."""
        if key not in self._cache and len(self._cache) >= self._max_size:
            self._evict_oldest()
        self._cache[key] = (value, time.time(), self._ttl if ttl is None else ttl)

    def _evict_oldest(self):
        """Evict oldest 50% of entries when cache is full."""
        to_remove = list(self._cache.keys())[: self._max_size // 2]
        for k in to_remove:
            del self._cache[k]

    def clear(self):
        self._cache.clear()

    def cleanup_expired(self):
        now = time.time()
        expired = [k for k, (_, ts, ttl) in self._cache.items() if now - ts >= ttl]
        for k in expired:
            del self._cache[k]


class BacktestResultCache:
    """Cache for BacktestResult objects keyed by backtest parameters.

    Avoids re-running expensive backtests when the same parameters are requested.
    """

    def __init__(self, ttl: int = 300, max_size: int = 50):
        self._cache: Dict[str, Tuple[BacktestResult, float]] = {}
        self._ttl = ttl
        self._max_size = max_size

    @staticmethod
    def _make_key(
        strategy_id: str,
        days: int,
        capital: float,
        commission: Optional[float] = None,
        slippage: Optional[float] = None,
        params: Optional[Dict[str, Any]] = None,
    ) -> str:
        params_key = (
            json.dumps(params, sort_keys=True, default=str) if params else ""
        )
        raw = f"{strategy_id}:{days}:{capital}:{commission}:{slippage}:{params_key}"
        return hashlib.md5(raw.encode()).hexdigest()

    def get(self, strategy_id: str, days: int, capital: float,
            commission: Optional[float] = None, slippage: Optional[float] = None,
            params: Optional[Dict[str, Any]] = None) -> Optional[BacktestResult]:
        key = self._make_key(strategy_id, days, capital, commission, slippage, params)
        if key in self._cache:
            result, timestamp = self._cache[key]
            if time.time() - timestamp < self._ttl:
                return result
            del self._cache[key]
        return None

    def set(self, strategy_id: str, days: int, capital: float,
            result: BacktestResult,
            commission: Optional[float] = None, slippage: Optional[float] = None,
            params: Optional[Dict[str, Any]] = None):
        key = self._make_key(strategy_id, days, capital, commission, slippage, params)
        if key not in self._cache and len(self._cache) >= self._max_size:
            self._evict_oldest()
        self._cache[key] = (result, time.time())

    def _evict_oldest(self):
        oldest_key = min(self._cache, key=lambda k: self._cache[k][1])
        del self._cache[oldest_key]

    def clear(self):
        self._cache.clear()

    def cleanup_expired(self):
        now = time.time()
        expired = [k for k, (_, ts) in self._cache.items() if now - ts >= self._ttl]
        for k in expired:
            del self._cache[k]


chart_cache = ResultCache(ttl=300)  # 5 minute TTL
backtest_cache = BacktestResultCache(ttl=300)  # 5 minute TTL for backtest results
