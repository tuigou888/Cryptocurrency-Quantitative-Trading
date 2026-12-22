import os

from flask import Flask, jsonify, request

from dashboard.chart_api import chart_bp
from dashboard.auth import auth_bp
from dashboard.common import MarketDataUnavailable
from dashboard.validators import ValidationError
from dashboard.routes import (
    pages_bp,
    overview_bp,
    backtest_bp,
    compare_bp,
    risk_bp,
    live_bp,
    exchanges_bp,
    sandbox_bp,
    trading_bp,
    config_bp,
    health_bp,
    dashboard_bp,
)

app = Flask(__name__)

app.register_blueprint(auth_bp)
app.register_blueprint(chart_bp)
app.register_blueprint(pages_bp)
app.register_blueprint(overview_bp)
app.register_blueprint(backtest_bp)
app.register_blueprint(compare_bp)
app.register_blueprint(risk_bp)
app.register_blueprint(live_bp)
app.register_blueprint(exchanges_bp)
app.register_blueprint(sandbox_bp)
app.register_blueprint(trading_bp)
app.register_blueprint(config_bp)
app.register_blueprint(health_bp)
app.register_blueprint(dashboard_bp)


@app.errorhandler(ValidationError)
def validation_error(error):
    return jsonify({"success": False, "error": error.message, "field": error.field}), 400


@app.errorhandler(404)
def not_found(error):
    if request.path.startswith("/api/"):
        return jsonify({"success": False, "error": "接口不存在"}), 404
    return error


@app.errorhandler(405)
def method_not_allowed(error):
    if request.path.startswith("/api/"):
        return jsonify({"success": False, "error": "请求方法不允许"}), 405
    return error


@app.errorhandler(500)
def internal_error(error):
    if request.path.startswith("/api/"):
        return jsonify({"success": False, "error": "服务器内部错误，请查看后端日志"}), 500
    return error


@app.errorhandler(MarketDataUnavailable)
def market_data_unavailable(error):
    return jsonify(
        code=503,
        error="无法获取 Binance 行情，请检查交易对、网络和 crypto_quant/.env 中的 MARKET_DATA_PROXY。",
    ), 503


if __name__ == "__main__":
    port = int(os.environ.get("FLASK_PORT", "8501"))
    app.run(host="0.0.0.0", port=port, debug=False)
