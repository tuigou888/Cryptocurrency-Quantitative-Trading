from flask import Blueprint, jsonify, request

from dashboard.auth import require_auth
from exchange.config_manager import (
    list_exchange_configs,
    get_exchange_config,
    save_exchange_config,
    delete_exchange_config,
    test_exchange_connection,
    get_supported_exchanges,
)
from utils.structured_logging import structured_logger

bp = Blueprint("exchanges", __name__)


@bp.route("/api/exchanges", methods=["GET", "POST"])
@require_auth
def api_list_exchanges():
    if request.method == "POST":
        data = request.json or {}
        config_id = data.get("id", data.get("exchange_id", ""))
        if not config_id:
            return jsonify({"error": "缺少配置 ID"}), 400
        try:
            save_exchange_config(config_id, data)
            structured_logger.audit(
                action="exchange_config_created",
                entity="exchange_config",
                entity_id=config_id,
                details={
                    "exchange_id": data.get("exchange_id", ""),
                    "has_api_key": bool(data.get("api_key")),
                    "sandbox": data.get("sandbox", False),
                },
            )
            return jsonify({"success": True})
        except Exception as e:
            return jsonify({"success": False, "error": str(e)}), 500
    return jsonify(list_exchange_configs())


@bp.route("/api/exchanges/supported", methods=["GET"])
@require_auth
def api_supported_exchanges():
    return jsonify(get_supported_exchanges())


@bp.route("/api/exchanges/<config_id>", methods=["GET"])
@require_auth
def api_get_exchange(config_id: str):
    cfg = get_exchange_config(config_id)
    if not cfg:
        return jsonify({"error": f"配置 '{config_id}' 不存在"}), 404
    return jsonify(cfg)


@bp.route("/api/exchanges/<config_id>", methods=["PUT"])
@require_auth
def api_save_exchange(config_id):
    data = request.json or {}
    try:
        save_exchange_config(config_id, data)
        structured_logger.audit(
            action="exchange_config_updated",
            entity="exchange_config",
            entity_id=config_id,
            details={
                "has_api_key_changed": bool(data.get("api_key")),
                "sandbox": data.get("sandbox", False),
            },
        )
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})


@bp.route("/api/exchanges/<config_id>", methods=["DELETE"])
@require_auth
def api_delete_exchange(config_id):
    ok = delete_exchange_config(config_id)
    if ok:
        structured_logger.audit(
            action="exchange_config_deleted",
            entity="exchange_config",
            entity_id=config_id,
            details={},
        )
    return jsonify({"success": ok})


@bp.route("/api/exchanges/<config_id>/test", methods=["GET"])
@require_auth
def api_test_exchange(config_id: str):
    return jsonify(test_exchange_connection(config_id))
