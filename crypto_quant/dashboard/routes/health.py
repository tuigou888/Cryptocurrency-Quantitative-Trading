"""Health check endpoints for monitoring and orchestration."""

from datetime import datetime, timezone

from flask import Blueprint, jsonify

from exchange.ccxt_connector import ExchangeFactory
from exchange.base import MarketType
from config.constants import TradingConstants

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

    Returns 200 if all checks pass, 503 if any check fails. A slow or
    unreachable public market data source is reported as ``degraded`` rather
    than failing readiness, because trading can continue on cached data.
    """
    checks = {}

    # Check exchange connectivity (best effort, degrade gracefully).
    try:
        exchange_id = TradingConstants.DEFAULT_EXCHANGE
        connector = ExchangeFactory.create_public(exchange_id, MarketType.SPOT)
        healthy = connector.health_check()
        checks["exchange"] = {
            "status": "ok" if healthy else "degraded",
            "detail": (
                f"{exchange_id} ping successful"
                if healthy
                else f"{exchange_id} ping failed"
            ),
        }
    except Exception as e:
        checks["exchange"] = {
            "status": "degraded",
            "detail": str(e),
        }

    # Check the configured storage backend (MySQL by default).
    try:
        from data.storage import DataStorage, StorageError

        storage = None
        try:
            storage = DataStorage()
            ok = storage.is_healthy()
            checks["database"] = {
                "status": "ok" if ok else "error",
                "detail": storage.describe() if ok else "storage health check failed",
            }
        except StorageError as e:
            checks["database"] = {"status": "error", "detail": str(e)}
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
