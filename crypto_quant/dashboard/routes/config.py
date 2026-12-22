import re
import math
from flask import Blueprint, jsonify, request

from dashboard.auth import require_auth
from config.settings import settings

bp = Blueprint("config", __name__)

# ---------------------------------------------------------------------------
# Allowed config keys (whitelist) - only top-level settings attributes
# ---------------------------------------------------------------------------

ALLOWED_CONFIG_KEYS = {
    "exchanges",
    "trading",
    "risk",
    "backtest",
    "notification",
    "data",
}

# Patterns that indicate sensitive fields
_SENSITIVE_PATTERNS = re.compile(r"(key|secret|password|token)", re.IGNORECASE)


def _is_sensitive_key(key: str) -> bool:
    """Check if a key name contains sensitive terms."""
    return bool(_SENSITIVE_PATTERNS.search(key))


def _validate_value_type(value) -> tuple[bool, str]:
    """Validate that value is a safe type (string, number, boolean, or nested dict/list of safe types)."""
    if isinstance(value, bool):
        return True, ""
    if isinstance(value, (int, float)):
        if not math.isfinite(value):
            return False, "数字必须为有限值"
        return True, ""
    if isinstance(value, str):
        return True, ""
    if isinstance(value, dict):
        for k, v in value.items():
            if _is_sensitive_key(str(k)):
                return False, f"嵌套键 '{k}' 包含敏感字段"
            valid, msg = _validate_value_type(v)
            if not valid:
                return False, msg
        return True, ""
    if isinstance(value, list):
        for i, item in enumerate(value):
            valid, msg = _validate_value_type(item)
            if not valid:
                return False, f"列表项 [{i}]: {msg}"
        return True, ""
    return False, f"不支持的类型: {type(value).__name__}，仅允许 string/number/boolean"


def redact_sensitive_fields(data: dict) -> dict:
    """Recursively mask any field containing 'key', 'secret', 'password', or 'token'."""
    if not isinstance(data, dict):
        return data
    result = {}
    for k, v in data.items():
        if _is_sensitive_key(str(k)):
            result[k] = "****"
        elif isinstance(v, dict):
            result[k] = redact_sensitive_fields(v)
        elif isinstance(v, list):
            result[k] = [
                redact_sensitive_fields(item) if isinstance(item, dict) else item
                for item in v
            ]
        else:
            result[k] = v
    return result


@bp.route("/api/config", methods=["GET", "POST"])
@require_auth
def api_config():
    if request.method == "GET":
        cfg = settings.to_dict() if hasattr(settings, "to_dict") else {}
        return jsonify(redact_sensitive_fields(cfg))

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"success": False, "errors": ["请求体必须是 JSON 对象"]}), 400

    errors = []
    updates = {}
    for k, v in data.items():
        # Check if key is in whitelist
        if k not in ALLOWED_CONFIG_KEYS:
            errors.append(f"不允许的配置键: '{k}'")
            continue

        # Reject sensitive keys
        if _is_sensitive_key(k):
            errors.append(f"拒绝敏感键: '{k}'")
            continue

        if not isinstance(v, dict):
            errors.append(f"键 '{k}' 值无效: 配置段必须是对象")
            continue

        # Validate value types
        valid, msg = _validate_value_type(v)
        if not valid:
            errors.append(f"键 '{k}' 值无效: {msg}")
            continue

        updates[k] = v

    if errors:
        return jsonify({"success": False, "errors": errors}), 400

    try:
        for k, v in updates.items():
            settings.update_section(k, v)
    except Exception as e:
        return jsonify({"success": False, "errors": [f"配置更新失败: {e}"]}), 400

    cfg = settings.to_dict() if hasattr(settings, "to_dict") else {}
    return jsonify({"success": True, "config": redact_sensitive_fields(cfg)})
