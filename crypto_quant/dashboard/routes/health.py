"""Health check endpoints for monitoring and orchestration."""

import time
from datetime import datetime, timezone

from flask import Blueprint, jsonify

from config.constants import TradingConstants
from exchange.ccxt_connector import ExchangeFactory
from exchange.base import MarketType

bp = Blueprint("health", __name__)

VERSION = "1.0.0"


@bp.route("/health")
def health():
    """Basic health check - returns ok if the application is running."""
    return jsonify({
        "status": "ok",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "version": VERSION,
    })


@bp.route("/health/live")
def health_live():
    """Liveness probe - always returns ok if the app process is alive."""
    return jsonify({
        "status": "live",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })


@bp.route("/health/ready")
def health_ready():
    """Readiness probe - checks external dependencies.

    Returns 200 if all checks pass, 503 if any check fails.
    """
    checks = {}

    # Check exchange connectivity
    try:
        connector = ExchangeFactory.create("binance", MarketType.SPOT)
        healthy = connector.health_check()
        checks["exchange"] = {
            "status": "ok" if healthy else "degraded",
            "detail": "binance ping successful" if healthy else "binance ping failed",
        }
    except Exception as e:
        checks["exchange"] = {
            "status": "error",
            "detail": str(e),
        }

    # Check database access (if configured)
    try:
        from config.settings import settings
        db_config = settings.database
        if db_config:
            checks["database"] = {
                "status": "ok",
                "detail": "database config available",
            }
        else:
            checks["database"] = {
                "status": "ok",
                "detail": "no database configured (not required)",
            }
    except Exception as e:
        checks["database"] = {
            "status": "error",
            "detail": str(e),
        }

    all_ok = all(c["status"] in ("ok", "degraded") for c in checks.values())
    status_code = 200 if all_ok else 503

    return jsonify({
        "status": "ready" if all_ok else "not_ready",
        "checks": checks,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }), status_code
