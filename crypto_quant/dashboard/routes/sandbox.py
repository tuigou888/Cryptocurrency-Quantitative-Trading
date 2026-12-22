import logging
import math
from functools import wraps

from flask import Blueprint, jsonify, request

from config.constants import TradingConstants
from dashboard.auth import require_auth
from dashboard.validators import (
    ValidationError,
    validate_float_param,
    validate_string_param,
)
from exchange.config_manager import create_exchange_from_config, get_exchange_config
from exchange.errors import describe_exchange_error

logger = logging.getLogger(__name__)

bp = Blueprint("sandbox", __name__)


def sandbox_only(view):
    @wraps(view)
    def checked(*args, **kwargs):
        data = request.args if request.method == "GET" else request.get_json()
        config_id = data.get("config_id") if isinstance(data, dict) else None
        if not isinstance(config_id, str) or not config_id:
            return jsonify(error="缺少配置 ID"), 400
        cfg = get_exchange_config(config_id)
        if not cfg:
            return jsonify(error="交易所配置不存在"), 404
        if cfg.get("sandbox") is not True:
            return jsonify(error="虚拟盘仅允许沙箱配置"), 403
        # Use the same snapshot for validation and construction.
        return view(cfg, data, *args, **kwargs)

    return checked


def market_symbol(cfg, symbol):
    if cfg.get("market_type") in ("swap", "future") and symbol.endswith("/USDT"):
        return symbol + ":USDT"
    return symbol


@bp.errorhandler(ValidationError)
def handle_validation_error(error):
    return jsonify({"error": error.message, "field": error.field}), 400


@bp.route("/api/sandbox/balance", methods=["GET"])
@require_auth
@sandbox_only
def api_sandbox_balance(cfg, data):
    try:
        exchange = create_exchange_from_config(cfg)
        raw = exchange.fetch_balance()
        balances = []
        for currency, amounts in raw.items():
            if currency in ("free", "used", "total", "info"):
                continue
            if isinstance(amounts, dict):
                free = float(amounts.get("free", 0) or 0)
                used = float(amounts.get("used", 0) or 0)
                total = float(amounts.get("total", 0) or 0)
                if total > 0:
                    balances.append(
                        {"currency": currency, "free": free, "used": used, "total": total}
                    )
        exchange.close()
        return jsonify({"balances": balances, "sandbox": cfg.get("sandbox", False)})
    except Exception as e:
        return jsonify({"error": describe_exchange_error(e)}), 422


@bp.route("/api/sandbox/order", methods=["POST"])
@require_auth
@sandbox_only
def api_sandbox_order(cfg, data):
    symbol = market_symbol(cfg, validate_string_param(data.get("symbol"), "symbol"))
    side = validate_string_param(data.get("side"), "side", allowed_values=["buy", "sell"])
    order_type = validate_string_param(
        data.get("type"), "type", allowed_values=["market", "limit"], default="market"
    )
    if not symbol or not side:
        return jsonify(error="请填写交易对和方向"), 400
    amount = validate_float_param(data.get("amount"), "amount", min_val=0.000001, default=0)
    if not math.isfinite(amount) or amount <= 0 or isinstance(data.get("amount"), bool):
        return jsonify(error="请输入有效数量"), 400
    price = None
    if order_type == "limit":
        price = validate_float_param(data.get("price"), "price", max_val=10000000, default=0)
        if not math.isfinite(price) or price <= 0 or isinstance(data.get("price"), bool):
            return jsonify(error="限价单需要有效价格"), 400
    elif data.get("price") not in (None, ""):
        return jsonify(error="市价单不能指定价格"), 400

    exchange = None
    try:
        exchange = create_exchange_from_config(cfg)
        result = exchange.create_order(symbol, order_type, side, amount, price)
        order_id = str(result.get("id", "") or result.get("order_id", "") or "")
        # OKX returns only ordId/sCode/sMsg on placement, so status/filled/price
        # are missing. Query the order once to fill in the response.
        if order_id and (
            not result.get("status") or result.get("filled") in (None, 0)
        ):
            try:
                fetched = exchange.fetch_order(order_id, symbol)
                if isinstance(fetched, dict):
                    result = {**result, **{k: v for k, v in fetched.items() if v is not None}}
            except Exception as fetch_error:
                logger.debug(f"Could not enrich sandbox order {order_id}: {fetch_error}")
        return jsonify(
            {
                "success": True,
                "order_id": order_id,
                "status": result.get("status") or "open",
                "filled": result.get("filled", 0) or 0,
                "price": result.get("price", 0) or result.get("average", 0) or 0,
                "amount": result.get("amount", 0) or 0,
            }
        )
    except Exception as e:
        return jsonify({"success": False, "error": describe_exchange_error(e)}), 422
    finally:
        if exchange is not None:
            try:
                exchange.close()
            except Exception:
                pass


@bp.route("/api/sandbox/orders", methods=["GET"])
@require_auth
@sandbox_only
def api_sandbox_orders(cfg, data):
    symbol = market_symbol(cfg, data.get("symbol", TradingConstants.DEFAULT_SYMBOL))
    try:
        exchange = create_exchange_from_config(cfg)
        raw_orders = exchange.fetch_open_orders(symbol)
        orders = []
        for o in raw_orders:
            orders.append(
                {
                    "id": str(o.get("id", "")),
                    "timestamp": o.get("datetime"),
                    "symbol": o.get("symbol", ""),
                    "side": o.get("side", ""),
                    "type": o.get("type", ""),
                    "price": o.get("price", 0),
                    "amount": o.get("amount", 0),
                    "filled": o.get("filled", 0),
                    "status": o.get("status", ""),
                }
            )
        exchange.close()
        return jsonify({"orders": orders})
    except Exception as e:
        return jsonify({"orders": [], "error": describe_exchange_error(e)}), 422


@bp.route("/api/sandbox/orders/cancel", methods=["POST"])
@require_auth
@sandbox_only
def api_sandbox_cancel_orders(cfg, data):
    symbol = market_symbol(cfg, data.get("symbol", TradingConstants.DEFAULT_SYMBOL))
    try:
        exchange = create_exchange_from_config(cfg)
        open_orders = exchange.fetch_open_orders(symbol)
        canceled = 0
        failed = 0
        errors = []
        for o in open_orders:
            try:
                exchange.cancel_order(o["id"], symbol)
                canceled += 1
            except Exception as e:
                failed += 1
                error_msg = f"Failed to cancel order {o['id']}: {e}"
                errors.append(error_msg)
                logger.warning(error_msg)
        exchange.close()
        if failed > 0:
            return jsonify(
                {
                    "success": False,
                    "canceled": canceled,
                    "failed": failed,
                    "errors": errors,
                    "error": f"{failed} order(s) failed to cancel",
                }
            )
        return jsonify({"success": True, "canceled": canceled})
    except Exception as e:
        return jsonify({"success": False, "error": describe_exchange_error(e)}), 422


@bp.route("/api/sandbox/positions", methods=["GET"])
@require_auth
@sandbox_only
def api_sandbox_positions(cfg, data):
    if cfg.get("market_type", "spot") == "spot":
        return jsonify({"positions": []})
    try:
        exchange = create_exchange_from_config(cfg)
        raw_positions = exchange.fetch_positions()
        positions = []
        for p in raw_positions:
            size = float(p.get("contracts", 0) or 0)
            if size > 0:
                positions.append(
                    {
                        "symbol": p.get("symbol", ""),
                        "side": p.get("side", ""),
                        "size": size,
                        "entry_price": float(p.get("entryPrice", 0) or 0),
                        "mark_price": float(p.get("markPrice", 0) or 0),
                        "unrealized_pnl": float(p.get("unrealizedPnl", 0) or 0),
                        "leverage": int(p.get("leverage", 1) or 1),
                    }
                )
        exchange.close()
        return jsonify({"positions": positions})
    except Exception as e:
        return jsonify({"positions": [], "error": describe_exchange_error(e)}), 422
