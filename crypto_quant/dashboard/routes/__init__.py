from flask import Blueprint

from .pages import bp as pages_bp
from .overview import bp as overview_bp
from .backtest import bp as backtest_bp
from .compare import bp as compare_bp
from .risk import bp as risk_bp
from .live import bp as live_bp
from .exchanges import bp as exchanges_bp
from .sandbox import bp as sandbox_bp
from .trading import bp as trading_bp
from .config import bp as config_bp
from .health import bp as health_bp
from .dashboard import bp as dashboard_bp

__all__ = [
    "pages_bp",
    "overview_bp",
    "backtest_bp",
    "compare_bp",
    "risk_bp",
    "live_bp",
    "exchanges_bp",
    "sandbox_bp",
    "trading_bp",
    "config_bp",
    "health_bp",
    "dashboard_bp",
]
