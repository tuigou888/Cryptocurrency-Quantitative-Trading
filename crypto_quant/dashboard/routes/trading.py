from flask import Blueprint, jsonify, request

from dashboard.auth import require_auth
from dashboard.trading_control import TradingControlError, controller
from dashboard.validators import ValidationError, validate_int_param
from strategy.registry import StrategyRegistry

bp = Blueprint("trading", __name__)


@bp.errorhandler(ValidationError)
def handle_validation_error(error):
    return jsonify({"success": False, "error": error.message, "field": error.field}), 400


@bp.route("/api/trading/status", methods=["GET"])
@require_auth
def api_trading_status():
    return jsonify(controller.status())


@bp.route("/api/trading/history", methods=["GET"])
@require_auth
def api_trading_history():
    limit = validate_int_param(
        request.args.get("limit"), "limit", min_val=1, max_val=500, default=50
    )
    offset = validate_int_param(
        request.args.get("offset"), "offset", min_val=0, max_val=100000, default=0
    )
    return jsonify(controller.history(limit=limit, offset=offset))


@bp.route("/api/trading/strategies", methods=["GET"])
@require_auth
def api_trading_strategies():
    result = []
    for strategy_id, info in StrategyRegistry.list_all().items():
        cls = info["cls"]
        try:
            defaults = cls().params
        except Exception:
            defaults = {}
        numeric_params = {
            key: value
            for key, value in defaults.items()
            if isinstance(value, (int, float)) and not isinstance(value, bool)
        }
        result.append({
            "id": strategy_id,
            "name": info["name"],
            "params": numeric_params,
        })
    return jsonify(result)


@bp.route("/api/trading/start", methods=["POST"])
@require_auth
def api_trading_start():
    data = request.get_json(silent=True)
    if data is None:
        data = {}
    if not isinstance(data, dict):
        return jsonify({"success": False, "error": "请求体必须是 JSON 对象"}), 400
    try:
        return jsonify({"success": True, **controller.start(data)})
    except TradingControlError as e:
        return jsonify({"success": False, "error": e.message}), e.status_code
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@bp.route("/api/trading/stop", methods=["POST"])
@require_auth
def api_trading_stop():
    try:
        return jsonify({"success": True, **controller.stop()})
    except TradingControlError as e:
        return jsonify({"success": False, "error": e.message}), e.status_code
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500
