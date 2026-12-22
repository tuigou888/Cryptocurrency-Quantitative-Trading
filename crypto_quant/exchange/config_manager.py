import json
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

# In-memory result of the most recent connection test per config ID.
_CONNECTION_STATUS: dict = {}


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
    configs = _load_configs()
    now = datetime.now().isoformat()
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
        exchange_id=cfg.get("exchange_id", "binance"),
        api_key=cfg.get("api_key", ""),
        secret=cfg.get("secret", ""),
        password=cfg.get("password", ""),
        rate_limit=cfg.get("rate_limit", 1000),
        options=cfg.get("options", {}),
        sandbox=cfg.get("sandbox", False),
        market_type=market_type,
    )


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
