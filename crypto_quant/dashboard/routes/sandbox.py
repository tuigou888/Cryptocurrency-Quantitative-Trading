import logging

from flask import Blueprint, jsonify, request

from dashboard.auth import require_auth
from exchange.config_manager import get_exchange_config, get_exchange_instance
from config.constants import TradingConstants
from dashboard.validators import (
    ValidationError,
    validate_float_param,
    validate_string_param,
)

logger = logging.getLogger(__name__)

bp = Blueprint("sandbox", __name__)


@bp.errorhandler(ValidationError)
def handle_validation_error(error):
    return jsonify({"error": error.message, "field": error.field}), 400


@bp.route("/api/sandbox/balance", methods=["GET"])
@require_auth
def api_sandbox_balance():
    config_id = request.args.get("config_id", "")
    cfg = get_exchange_config(config_id)
    if not cfg:
        return jsonify({"error": f"配置 '{config_id}' 不存在"})

    try:
        exchange = get_exchange_instance(config_id)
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
        return jsonify({"error": str(e)})


@bp.route("/api/sandbox/order", methods=["POST"])
@require_auth
def api_sandbox_order():
    data = request.json or {}
    config_id = data.get("config_id", "")
    cfg = get_exchange_config(config_id)
    if not cfg:
        return jsonify({"success": False, "error": f"配置 '{config_id}' 不存在"})

    try:
        exchange = get_exchange_instance(config_id)
        symbol = validate_string_param(
            data.get("symbol"), "symbol", default=TradingConstants.DEFAULT_SYMBOL
        )
        side = validate_string_param(
            data.get("side"), "side", allowed_values=["buy", "sell"], default="buy"
        )
        order_type = validate_string_param(
            data.get("type"), "type", allowed_values=["market", "limit"], default="market"
        )
        amount = validate_float_param(
            data.get("amount"), "amount", min_val=0.000001, max_val=1000000.0, default=0.001
        )
        price = data.get("price")
        if price is not None:
            price = validate_float_param(price, "price", min_val=0.0, max_val=10000000.0)
        else:
            price = None

        result = exchange.create_order(symbol, order_type, side, amount, price)
        exchange.close()
        return jsonify(
            {
                "success": True,
                "order_id": str(result.get("id", "")),
                "status": result.get("status", ""),
                "filled": result.get("filled", 0),
                "price": result.get("price", 0),
            }
        )
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})


@bp.route("/api/sandbox/orders", methods=["GET"])
@require_auth
def api_sandbox_orders():
    config_id = request.args.get("config_id", "")
    symbol = request.args.get("symbol", TradingConstants.DEFAULT_SYMBOL)
    cfg = get_exchange_config(config_id)
    if not cfg:
        return jsonify({"orders": []})

    try:
        exchange = get_exchange_instance(config_id)
        raw_orders = exchange.fetch_open_orders(symbol)
        orders = []
        for o in raw_orders:
            orders.append(
                {
                    "id": str(o.get("id", "")),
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
        return jsonify({"orders": [], "error": str(e)})


@bp.route("/api/sandbox/orders/cancel", methods=["POST"])
@require_auth
def api_sandbox_cancel_orders():
    data = request.json or {}
    config_id = data.get("config_id", "")
    symbol = data.get("symbol", TradingConstants.DEFAULT_SYMBOL)
    cfg = get_exchange_config(config_id)
    if not cfg:
        return jsonify({"success": False, "error": "配置不存在"})

    try:
        exchange = get_exchange_instance(config_id)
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
        return jsonify({"success": False, "error": str(e)})


@bp.route("/api/sandbox/positions", methods=["GET"])
@require_auth
def api_sandbox_positions():
    config_id = request.args.get("config_id", "")
    cfg = get_exchange_config(config_id)
    if not cfg:
        return jsonify({"positions": []})

    if cfg.get("market_type") == "spot":
        return jsonify({"positions": []})

    try:
        exchange = get_exchange_instance(config_id)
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
        return jsonify({"positions": [], "error": str(e)})
