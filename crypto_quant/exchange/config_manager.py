import json
import threading
import time
from pathlib import Path
from datetime import datetime
from typing import Optional

import ccxt

from exchange.base import OrderSide, OrderType, MarketType
from exchange.errors import describe_exchange_error
from exchange.factory import create_exchange_instance, normalize_symbol
from utils.crypto import decrypt_value, encrypt_value, mask_value
from config.constants import TradingConstants

CONFIG_FILE = Path(__file__).resolve().parent.parent / "data" / "exchange_configs.json"
MASKED_SECRET = "****"

LEVERAGE_MIN = 1
LEVERAGE_MAX = 125
MARGIN_MODES = ("cross", "isolated")
POSITION_MODES = ("net", "hedge")


def validate_trading_settings(data: dict) -> dict:
    """Validate and normalise leverage/margin/position fields for a config.

    Only keys present in ``data`` are validated so partial updates keep their
    existing values. Raises ``ValueError`` with a clear message on invalid
    input.
    """
    result = {}
    if "leverage" in data:
        value = data.get("leverage")
        if isinstance(value, bool) or value in (None, ""):
            raise ValueError("杠杆倍数必须是 1 到 125 之间的数字")
        try:
            leverage = int(float(value))
        except (TypeError, ValueError):
            raise ValueError("杠杆倍数必须是 1 到 125 之间的数字")
        if leverage < LEVERAGE_MIN or leverage > LEVERAGE_MAX:
            raise ValueError("杠杆倍数必须在 1 到 125 之间")
        result["leverage"] = leverage
    if "margin_mode" in data:
        mode = str(data.get("margin_mode") or "").strip().lower()
        if mode not in MARGIN_MODES:
            raise ValueError("保证金模式必须是 cross 或 isolated")
        result["margin_mode"] = mode
    if "position_mode" in data:
        mode = str(data.get("position_mode") or "").strip().lower()
        if mode not in POSITION_MODES:
            raise ValueError("持仓模式必须是 net 或 hedge")
        result["position_mode"] = mode
    if "default_order_type" in data:
        order_type = str(data.get("default_order_type") or "").strip().lower()
        if order_type not in ("market", "limit"):
            raise ValueError("默认下单类型必须是 market 或 limit")
        result["default_order_type"] = order_type
    return result

# In-memory result of the most recent connection test per config ID.
_CONNECTION_STATUS: dict = {}

# Cache of ccxt clients created from saved exchange configs. Dashboard routes
# (e.g. sandbox balance/positions/orders) reuse one client per config so the
# expensive market metadata table is loaded once instead of per request.
_CACHED_EXCHANGES: dict = {}
_CACHED_EXCHANGE_FAILURES: dict = {}
_EXCHANGE_CACHE_LOCK = threading.RLock()
_CONFIG_LOCKS: dict = {}
_EXCHANGE_CACHE_TTL = 1800.0
_EXCHANGE_FAILURE_TTL = 15.0


def _load_configs() -> dict:
    if CONFIG_FILE.exists():
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def _save_configs(configs: dict):
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(configs, f, indent=2, ensure_ascii=False)


def mask_sensitive_fields(cfg: dict) -> dict:
    """Return a copy of an exchange config with credentials masked.

    Decrypted values are always reduced to a masked placeholder before being
    returned to API clients; the raw config is only used internally.
    """
    result = dict(cfg)
    for field in ("api_key", "secret", "password"):
        value = cfg.get(field)
        result[field] = MASKED_SECRET if value else ""
    result["has_api_key"] = bool(cfg.get("api_key"))
    result["has_secret"] = bool(cfg.get("secret"))
    result["has_password"] = bool(cfg.get("password"))
    config_id = cfg.get("id")
    connection = _CONNECTION_STATUS.get(config_id, {})
    result["status"] = connection.get("status", "disconnected")
    result["last_message"] = connection.get("message", "")
    result["last_tested_at"] = connection.get("tested_at", "")
    return result


def list_exchange_configs() -> list:
    configs = _load_configs()
    result = []
    for eid, cfg in configs.items():
        api_key = decrypt_value(cfg.get("api_key", "")) if cfg.get("api_key") else ""
        secret = decrypt_value(cfg.get("secret", "")) if cfg.get("secret") else ""
        password = decrypt_value(cfg.get("password", "")) if cfg.get("password") else ""
        result.append({
            "id": eid,
            "name": cfg.get("name", eid),
            "exchange_id": cfg.get("exchange_id", eid),
            "sandbox": cfg.get("sandbox", False),
            "market_type": cfg.get("market_type", "spot"),
            "leverage": int(cfg.get("leverage") or 1),
            "margin_mode": cfg.get("margin_mode") or "cross",
            "position_mode": cfg.get("position_mode") or "net",
            "default_order_type": cfg.get("default_order_type") or "market",
            "has_api_key": bool(api_key),
            "has_secret": bool(secret),
            "has_password": bool(password),
            "api_key": MASKED_SECRET if api_key else "",
            "secret": MASKED_SECRET if secret else "",
            "password": MASKED_SECRET if password else "",
            "status": _CONNECTION_STATUS.get(eid, {}).get("status", "disconnected"),
            "last_message": _CONNECTION_STATUS.get(eid, {}).get("message", ""),
            "last_tested_at": _CONNECTION_STATUS.get(eid, {}).get("tested_at", ""),
            "created_at": cfg.get("created_at", ""),
            "updated_at": cfg.get("updated_at", ""),
        })
    return result


def get_exchange_config(config_id: str) -> Optional[dict]:
    configs = _load_configs()
    cfg = configs.get(config_id)
    if not cfg:
        return None
    # Decrypt sensitive fields
    result = dict(cfg)
    for field in ("api_key", "secret", "password"):
        if field in result and result[field]:
            result[field] = decrypt_value(result[field])
    return result


def save_exchange_config(config_id: str, data: dict) -> dict:
    validated = validate_trading_settings(data)
    configs = _load_configs()
    now = datetime.now().isoformat()
    data.update(validated)
    defaults = {
        "leverage": 1,
        "margin_mode": "cross",
        "position_mode": "net",
        "default_order_type": "market",
    }
    for key, value in defaults.items():
        data.setdefault(key, value)
    if config_id in configs:
        data["updated_at"] = now
        data["created_at"] = configs[config_id].get("created_at", now)
    else:
        data["created_at"] = now
        data["updated_at"] = now
    # Encrypt sensitive fields before saving
    for field in ("api_key", "secret", "password"):
        if field in data and data[field] and not _is_masked_secret(field, data[field]):
            data[field] = encrypt_value(data[field])
    configs[config_id] = data
    _save_configs(configs)
    _invalidate_connector_cache(config_id)
    return data


def _is_masked_secret(field: str, value) -> bool:
    """Return True when the incoming value is a masked placeholder."""
    return not isinstance(value, str) or not value or "****" in value


def update_exchange_config(config_id: str, data: dict) -> Optional[dict]:
    """Update an existing config, preserving credentials left blank.

    Sensitive fields that are omitted, empty, or masked keep their stored
    encrypted value, so the UI can edit non-secret settings without asking
    the user to re-enter API keys.
    """
    validated = validate_trading_settings(data)
    configs = _load_configs()
    existing = configs.get(config_id)
    if not existing:
        return None

    updated = dict(existing)
    for key, value in data.items():
        if key in ("id", "created_at", "updated_at"):
            continue
        if key in ("api_key", "secret", "password"):
            if _is_masked_secret(key, value):
                continue
            updated[key] = encrypt_value(value)
        else:
            updated[key] = value
    for key, value in validated.items():
        updated[key] = value
    updated.setdefault("leverage", 1)
    updated.setdefault("margin_mode", "cross")
    updated.setdefault("position_mode", "net")
    updated.setdefault("default_order_type", "market")
    updated["id"] = config_id
    updated["created_at"] = existing.get("created_at", datetime.now().isoformat())
    updated["updated_at"] = datetime.now().isoformat()
    configs[config_id] = updated
    _save_configs(configs)
    _invalidate_connector_cache(config_id)
    return updated


def delete_exchange_config(config_id: str) -> bool:
    configs = _load_configs()
    if config_id in configs:
        del configs[config_id]
        _save_configs(configs)
        _invalidate_connector_cache(config_id)
        return True
    return False


def _invalidate_connector_cache(config_id: str) -> None:
    """Drop cached ccxt connectors so config changes take effect immediately."""
    from exchange.ccxt_connector import ExchangeFactory

    ExchangeFactory.reset_config(config_id)
    with _EXCHANGE_CACHE_LOCK:
        cached = _CACHED_EXCHANGES.pop(config_id, None)
        raw_cached = _CACHED_EXCHANGES.pop(f"{config_id}:raw", None)
        _CACHED_EXCHANGE_FAILURES.pop(config_id, None)
        _CACHED_EXCHANGE_FAILURES.pop(f"{config_id}:raw", None)
        _CONFIG_LOCKS.pop(config_id, None)
        _CONFIG_LOCKS.pop(f"{config_id}:raw", None)
        if raw_cached is not None and raw_cached is not cached:
            try:
                raw_cached[0].close()
            except Exception:
                pass
    if cached is not None:
        try:
            cached[0].close()
        except Exception:
            pass


def test_exchange_connection(config_id: str) -> dict:
    cfg = get_exchange_config(config_id)
    if not cfg:
        return {"success": False, "error": f"配置 '{config_id}' 不存在"}

    exchange = None
    now = datetime.now().isoformat()
    try:
        exchange = create_exchange_from_config(cfg)
        exchange.fetch_markets()
        symbol = normalize_symbol(
            TradingConstants.DEFAULT_SYMBOL, market_type_from_config(cfg)
        )
        ticker = exchange.fetch_ticker(symbol)
        balance = exchange.fetch_balance()
        usdt_free = balance.get("free", {}).get("USDT", 0) or 0
        message = f"连接成功！{symbol} 最新价: {ticker.get('last', 'N/A')}"
        _CONNECTION_STATUS[config_id] = {
            "status": "connected", "message": message, "tested_at": now,
        }
        return {
            "success": True,
            "message": message,
            "btc_price": ticker.get("last", 0),
            "usdt_balance": usdt_free,
            "sandbox": cfg.get("sandbox", False),
        }
    except Exception as e:
        error_message = describe_exchange_error(e)
        _CONNECTION_STATUS[config_id] = {
            "status": "disconnected", "message": error_message, "tested_at": now,
        }
        return {"success": False, "error": error_message}
    finally:
        if exchange is not None:
            try:
                exchange.close()
            except Exception:
                pass


def market_type_from_config(cfg: dict) -> MarketType:
    market_type_str = cfg.get("market_type", "spot")
    return MarketType.SWAP if market_type_str in ("swap", "future") else MarketType.SPOT


def create_exchange_from_config(cfg: dict):
    market_type = market_type_from_config(cfg)
    return create_exchange_instance(
        exchange_id=cfg.get("exchange_id", TradingConstants.DEFAULT_EXCHANGE),
        api_key=cfg.get("api_key", ""),
        secret=cfg.get("secret", ""),
        password=cfg.get("password", ""),
        rate_limit=cfg.get("rate_limit", 1000),
        options=cfg.get("options", {}),
        sandbox=cfg.get("sandbox", False),
        market_type=market_type,
    )


def get_cached_exchange_from_config(cfg: dict, load_markets: bool = True):
    """Return a shared ccxt client for ``cfg``.

    With ``load_markets=True`` the first call fetches the exchange's market
    metadata once (OKX/Binance can take several seconds); later calls reuse
    the same session. Raw private REST calls (balances, positions, bills)
    can pass ``load_markets=False`` to avoid that extra round trip.
    Callers must not close the returned exchange.
    """
    config_id = cfg.get("id") or cfg.get("exchange_id") or "default"
    cache_id = config_id if load_markets else f"{config_id}:raw"
    fingerprint = (
        str(CONFIG_FILE),
        cfg.get("updated_at"),
        cfg.get("exchange_id"),
        cfg.get("market_type"),
        cfg.get("sandbox"),
        load_markets,
    )
    now = time.time()
    with _EXCHANGE_CACHE_LOCK:
        config_lock = _CONFIG_LOCKS.setdefault(cache_id, threading.Lock())
    with config_lock:
        entry = _CACHED_EXCHANGES.get(cache_id)
        if (
            entry is not None
            and entry[2] == fingerprint
            and now - entry[1] < _EXCHANGE_CACHE_TTL
        ):
            return entry[0]
        failure = _CACHED_EXCHANGE_FAILURES.get(cache_id)
        if (
            failure is not None
            and failure[1] == fingerprint
            and now - failure[0] < _EXCHANGE_FAILURE_TTL
        ):
            raise RuntimeError(failure[2])
        old = entry[0] if entry is not None else None
        exchange = None
        try:
            exchange = create_exchange_from_config(cfg)
            if load_markets:
                exchange.load_markets()
        except Exception as e:
            if exchange is not None:
                try:
                    exchange.close()
                except Exception:
                    pass
            with _EXCHANGE_CACHE_LOCK:
                _CACHED_EXCHANGE_FAILURES[cache_id] = (time.time(), fingerprint, str(e))
            raise
        with _EXCHANGE_CACHE_LOCK:
            _CACHED_EXCHANGE_FAILURES.pop(cache_id, None)
            _CACHED_EXCHANGES[cache_id] = (exchange, time.time(), fingerprint)
        if old is not None:
            try:
                old.close()
            except Exception:
                pass
        return exchange


def get_exchange_instance(config_id: str) -> Optional[ccxt.Exchange]:
    cfg = get_exchange_config(config_id)
    if not cfg:
        return None
    return create_exchange_from_config(cfg)


def get_supported_exchanges() -> list:
    exchanges = []
    for eid in ccxt.exchanges:
        try:
            ex = getattr(ccxt, eid)()
            has_sandbox = bool(ex.urls.get("test"))
            exchanges.append({
                "id": eid,
                "name": eid.replace("_", " ").title(),
                "has_sandbox": has_sandbox,
            })
        except Exception:
            continue
    return sorted(exchanges, key=lambda x: x["id"])
