"""Health check endpoints for monitoring and orchestration."""

from datetime import datetime, timezone
from pathlib import Path
import sqlite3

from flask import Blueprint, jsonify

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

    Returns 200 if all checks pass, 503 if any check fails. A slow or
    unreachable public market data source is reported as ``degraded`` rather
    than failing readiness, because trading can continue on cached data.
    """
    checks = {}

    # Check exchange connectivity (best effort, degrade gracefully).
    try:
        connector = ExchangeFactory.create_public("binance")
        try:
            healthy = connector.health_check()
        finally:
            connector.exchange.close()
        checks["exchange"] = {
            "status": "ok" if healthy else "degraded",
            "detail": "binance ping successful" if healthy else "binance ping failed",
        }
    except Exception as e:
        checks["exchange"] = {
            "status": "degraded",
            "detail": str(e),
        }

    # Check database access using the configured data section.
    try:
        from config.settings import settings

        data_cfg = settings.data or {}
        storage_type = data_cfg.get("storage_type", "sqlite")
        if storage_type == "sqlite":
            db_path = Path(data_cfg.get("sqlite_path", "data/trading.db"))
            if not db_path.is_absolute():
                db_path = Path(__file__).resolve().parent.parent.parent / db_path
            if db_path.exists():
                conn = sqlite3.connect(str(db_path))
                try:
                    conn.execute("SELECT 1").fetchone()
                finally:
                    conn.close()
                checks["database"] = {
                    "status": "ok",
                    "detail": f"sqlite accessible: {db_path.name}",
                }
            else:
                checks["database"] = {
                    "status": "ok",
                    "detail": "sqlite not initialized yet",
                }
        else:
            checks["database"] = {
                "status": "ok",
                "detail": f"storage type: {storage_type}",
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
